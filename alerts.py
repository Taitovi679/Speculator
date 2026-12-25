"""Read a dedicated, locally synchronized notification folder. No network I/O."""
import hashlib
import json
import re
from email import policy
from email.errors import MessageError
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import desk

LIMIT = 2 * 1024 * 1024
DOMAINS = {'pepper': 'pepper.ru', 'avito': 'avito.ru'}
PRICE = re.compile(r'(?<![\d.,])(\d{1,3}(?:[ \xa0\u202f]\d{3})+|\d{1,9})(?:[.,](\d{2}))?\s*(?:₽|руб\b|рублей\b|р\.)', re.I)


def belongs(host, domain):
    return host == domain or host.endswith('.' + domain)


def identify(url, source):
    link = urlsplit(url)
    if link.scheme != 'https' or not belongs(link.hostname or '', DOMAINS[source]):
        return None
    pattern = r'/(?:deals|discounts)/(?:[^/]+-)?(\d{1,18})/?$' if source == 'pepper' else r'/(?:[^/]+_)?(\d{6,18})/?$'
    match = re.search(pattern, link.path)
    return match[1] if match else None


class Body(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.words = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            self.links.append(dict(attrs).get('href') or '')

    def handle_data(self, data):
        self.words.append(data)


def extract(raw, source, rules, clock):
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    sender = msg['From']
    if not sender or len(sender.addresses) != 1 or not belongs(sender.addresses[0].domain.lower(), DOMAINS[source]):
        raise ValueError
    stamp = parsedate_to_datetime(str(msg['Date']))
    if not stamp.tzinfo:
        raise ValueError
    local = stamp.astimezone(desk.TZ).replace(tzinfo=None, second=0, microsecond=0)
    if local > clock:
        raise ValueError
    part = msg.get_body(preferencelist=('html', 'plain'))
    if part is None:
        raise ValueError
    content = part.get_content()
    if part.get_content_subtype() == 'html':
        body = Body()
        body.feed(content)
        body.close()
        links, content = body.links, ' '.join(body.words)
    else:
        links = re.findall(r'https://[^\s<>"]+', content)
        content = re.sub(r'https://\S+', ' ', content)
    refs = {ref for url in links if (ref := identify(url, source))}
    text = str(msg['Subject'] or '') + ' ' + unescape(content)
    prices = {int(''.join(n.split())) * 100 + int(frac or 0) for n, frac in PRICE.findall(text)}
    matches = [r for r in rules if re.search(r'(?<!\w)' + re.escape(r['keyword']) + r'(?!\w)', text, re.I)]
    if len(refs) != 1 or len(prices) != 1 or len(matches) != 1:
        raise ValueError
    rule = matches[0]
    amount = prices.pop()
    if not 0 < amount < 10**11:
        raise ValueError
    return (source, refs.pop(), rule['sku'].upper(), rule['city'], local.strftime(desk.FMT), amount)


def messages(path):
    if path.is_symlink():
        raise OSError
    if path.is_dir():
        # Thunderbird Maildir or a folder of individual RFC 822 messages.
        for folder in (path, path/'new', path/'cur'):
            if folder.is_symlink() or not folder.is_dir():
                continue
            for file in folder.iterdir():
                if file.is_symlink() or not file.is_file():
                    continue
                if folder == path and file.suffix.lower() != '.eml':
                    continue
                with file.open('rb') as stream:
                    yield stream.read(LIMIT+1)
    else:
        # Thunderbird mbox. Never lock, edit, or mark messages as read.
        with path.open('rb') as stream:
            chunk = None
            for line in stream:
                if line.startswith(b'From '):
                    if chunk:
                        yield bytes(chunk)
                    chunk = bytearray()
                elif chunk is not None and len(chunk) <= LIMIT:
                    chunk.extend(line)
            if chunk:
                yield bytes(chunk)


def scan(root, db, clock):
    config = root/'alerts.local.json'
    if not config.exists():
        return 0
    try:
        settings = json.loads(config.read_text('utf-8-sig'))
        if not isinstance(settings, dict) or not settings or not set(settings) <= DOMAINS.keys():
            raise ValueError
    except (ValueError, OSError):
        print('Ошибка alerts.local.json')
        return 1
    db.executescript("""
        CREATE TABLE IF NOT EXISTS mail_log(source TEXT, digest TEXT, received TEXT, state TEXT,
            PRIMARY KEY(source,digest));
        CREATE TABLE IF NOT EXISTS candidates(source TEXT, ref TEXT, sku TEXT, city TEXT,
            observed TEXT, amount INTEGER, received TEXT,
            UNIQUE(source,ref,sku,city,observed,amount));
    """)
    errors = 0
    for source, cfg in settings.items():
        try:
            if cfg['enabled'] is not True:
                continue
            rules = cfg['rules']
            if not isinstance(rules, list) or not rules:
                raise ValueError
            for r in rules:
                if (r['city'] not in desk.CITIES or not re.fullmatch(r'[\w][\w .-]{0,69}', r['sku'])
                        or not isinstance(r['keyword'], str) or not r['keyword'].strip()):
                    raise ValueError
            salt = json.dumps(rules, sort_keys=True).encode()
            for raw in messages(Path(cfg['path']).expanduser()):
                digest = hashlib.sha256(salt + raw).hexdigest()
                if db.execute('SELECT 1 FROM mail_log WHERE source=? AND digest=?', (source,digest)).fetchone():
                    continue
                now = clock.strftime(desk.FMT)
                with db:
                    try:
                        if len(raw) > LIMIT:
                            raise ValueError
                        row = extract(raw, source, rules, clock)
                    except (MessageError, ValueError, TypeError, LookupError, AttributeError, IndexError, OverflowError, RecursionError):
                        state = 'Пропуск'
                    else:
                        db.execute('INSERT OR IGNORE INTO candidates VALUES(?,?,?,?,?,?,?)', (*row,now))
                        state = 'Распознано'
                    db.execute('INSERT OR IGNORE INTO mail_log VALUES(?,?,?,?)', (source,digest,now,state))
                    print(source, state)
        except (OSError, KeyError, TypeError, ValueError):
            print(source, 'Проверьте правила и доступ к почтовой папке')
            errors += 1
    return errors


def status(db):
    import push_reader
    yield from push_reader.status(db)
    import monitora
    yield from monitora.status(db)
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='mail_log'").fetchone():
        for source in DOMAINS:
            ok, total, last = db.execute("""SELECT count(*) FILTER(WHERE state='Распознано'), count(*),
                max(received) FILTER(WHERE state='Распознано') FROM mail_log WHERE source=?""", (source,)).fetchone()
            yield f'{source} · распознано {ok}/{total} · последнее UTC+5 {last or "—"}'


def panel(db, token):
    stats = list(status(db))
    if not stats:
        return ''
    out = '<section><h2>Кандидаты из уведомлений и API</h2>' + '<br>'.join(map(escape,stats))
    out += '<p>Последние 50 кандидатов. Время уведомления, письма или окончания сбора API. SKU требует проверки. Сверьте оригинал, цену и комплектацию перед добавлением.</p>'
    for source, ref, sku, city, observed, amount in db.execute(
            """SELECT source,ref,sku,city,observed,amount FROM candidates c
               WHERE NOT EXISTS (SELECT 1 FROM observations o
                   WHERE o.kind=CASE c.source WHEN 'pepper' THEN 'signal' ELSE 'ad' END
                   AND o.ref=c.ref AND o.sku=upper(c.sku) AND o.city=c.city AND o.observed=c.observed)
               ORDER BY observed DESC,c.rowid DESC LIMIT 50"""):
        price = f'{amount//100}.{amount%100:02}'
        out += '<p>' + escape(f'{source} · {ref} · {sku} · {city} · {observed} · {price} ₽') + '</p>'
        if token:
            fields = dict(token=token,kind='signal' if source=='pepper' else 'ad',
                          ref=ref,sku=sku,city=city,observed=observed,rub=price)
            out += '<form method="post">' + ''.join(
                f'<input type="hidden" name="{key}" value="{escape(value)}">' for key,value in fields.items())
            out += '<button>Сверено с оригиналом · добавить</button></form>'
    return out + '</section>'

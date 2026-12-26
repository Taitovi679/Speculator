"""Write-only loopback endpoint for the paired Edge extension."""
from datetime import datetime, timezone
from html import escape
import json
import re
import secrets
import sqlite3

import desk
import edge_import
import signal_log


def key(root):
    path = root/'private'/'edge-key'
    path.parent.mkdir(exist_ok=True)
    if not path.exists():
        with path.open('x',encoding='ascii') as f:
            f.write(secrets.token_hex(32))
    value = path.read_text('ascii').strip()
    if not re.fullmatch('[a-f0-9]{64}',value):
        raise ValueError('Повреждён ключ Edge')
    return value


def pepper(db, payload, now):
    city = payload['city']
    items = payload['items']
    observed = datetime.fromisoformat(edge_import.timestamp(payload['stamp'],now))
    if city not in desk.CITIES or not isinstance(items,list) or not 1<=len(items)<=200:
        raise ValueError
    added = 0
    local = now.astimezone(desk.TZ).replace(tzinfo=None)
    minute = observed.astimezone(desk.TZ).strftime(desk.FMT)
    with db:
        db.execute('BEGIN IMMEDIATE')
        for item in items:
            ref,price = item['id'],item['amount']
            title = edge_import.safe(item['title'],160)
            if not title or not re.fullmatch('[0-9]{3,15}',ref) or type(price)!=int or not 0<price<10**11:
                raise ValueError
            prior = db.execute('SELECT amount FROM pepper_inbox WHERE city=? AND deal=? ORDER BY stamp DESC LIMIT 1',
                               (city,ref)).fetchone()
            if prior and prior[0]==price:
                continue
            sku = signal_log.auto_code(title)
            cur = db.execute('INSERT OR IGNORE INTO pepper_inbox VALUES(?,?,?,?,?,?,?)',
                             (city,ref,observed.isoformat(),minute,title,price,sku))
            added += cur.rowcount
            if sku and not prior and cur.rowcount:
                publish(db,city,ref,minute,price,sku,local)
    return added


def publish(db,city,ref,minute,price,sku,clock):
    row = dict(kind='signal',sku=sku,city=city,ref='P-'+ref,observed=minute,
               rub=f'{price//100}.{price%100:02}')
    desk.insert_rows(db,[row],clock)


def confirm(db,data,clock):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM pepper_inbox WHERE rowid=?',(data['deal'],)).fetchone()
        if not row or known(db,row):
            raise ValueError('Сигнал недоступен или уже добавлен')
        sku=data['sku'].strip().upper()
        if db.execute('SELECT 1 FROM signal_cancellations WHERE city=? AND ref=? AND sku=? AND observed=?',
                      (row['city'],'P-'+row['deal'],sku,row['minute'])).fetchone():
            raise ValueError('Этот сигнал отменён. Для исправления укажите другой артикул.')
        if not signal_log.compatible(row['title'],sku):
            raise ValueError('Конфликт артикула или несопоставимое предложение')
        publish(db,row['city'],row['deal'],row['minute'],row['amount'],data['sku'],clock)


def known(db,r):
    return db.execute("SELECT sku FROM active_observations WHERE kind='signal' AND city=? AND ref=?",
                      (r['city'],'P-'+r['deal'])).fetchone()


def panel(db,root,token,source):
    import pepper_match
    if not token:
        return ''
    out = f"""<section><h2>Edge → SQLite · Pepper и Авито</h2>
    <details><summary>Ключ подключения Edge</summary>
    <p>Вставьте в расширение один раз. Не передавайте ключ другим людям.</p>
    <input readonly value="{key(root)}"></details>
    <p>Последние акции Pepper · город выбран в расширении. Цена магазина требует проверки.</p>"""
    for r in db.execute('''SELECT rowid,* FROM pepper_inbox p WHERE stamp=(
          SELECT max(stamp) FROM pepper_inbox WHERE city=p.city AND deal=p.deal)
          ORDER BY stamp DESC LIMIT 100'''):
        signal = known(db,r)
        out += f"<article><p>{r['minute']} · {r['city']} · P-{r['deal']} · {escape(r['title'])} · {r['amount']/100:.2f} ₽</p>"
        if not signal:
            out += escape(pepper_match.preview(r['title'],r['city'],source))
        if signal:
            out += 'Сигнал · '+escape(signal[0])
        else:
            out += f"""<details><summary>Привязать вручную · P-{r['deal']}</summary><form method="post" class="row"><input type="hidden" name="token" value="{token}">
            <input type="hidden" name="deal" value="{r['rowid']}">
            <input name="sku" placeholder="Проверьте товар и укажите точный артикул" required>
            <button>Добавить сигнал · P-{r['deal']}</button></form></details>"""
        out+='</article>'
    return out+'</section>'


def receive(handler,root,db):
    h = handler.headers
    if (not re.fullmatch(r'chrome-extension://[a-p]{32}',h.get('Origin',''))
            or not secrets.compare_digest(h.get('X-Speculator','').encode(),key(root).encode())):
        return handler.send_error(403)
    try:
        n = int(h.get('Content-Length',0))
        if not 0<n<=2_000_000 or h.get_content_type()!='application/json':
            return handler.send_error(413)
        payload = json.loads(handler.rfile.read(n))
        now = datetime.now(timezone.utc)
        if payload=={'schema':'check.local.v1'}:
            count = 0
        elif payload['schema']=='pepper.local.v1':
            count = pepper(db,payload,now)
        elif payload['schema']=='speculator.edge.v2' and len(payload['snapshots'])==1:
            cfg = json.loads((root/'config.json').read_text('utf8'))
            count,_ = edge_import.ingest(db,payload,now,max(.95,float(cfg['confidence'])))
        else:
            raise ValueError
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
        return handler.send_error(400)
    except sqlite3.Error:
        return handler.send_error(503)
    body = json.dumps(dict(added=count)).encode()
    handler.send_response(200)
    handler.send_header('Content-Type','application/json')
    handler.send_header('Content-Length',str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)

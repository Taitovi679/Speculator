"""Append-only signal cancellations and upgrade of previously collected deals."""
from html import escape
import json
from urllib.parse import quote

import edge_models as m


def compatible(title,sku):
    actual=m.cpu_code(title)
    requested=m.cpu_code(sku)
    if m.cpu_title(sku) and not requested:
        return False
    if requested and (actual!=requested or not m.identify(title,{})):
        return False
    product=m.identify(sku,{})
    if not actual and (m.cpu_title(title) or (m.bad_cpu(title) and product and m.cpu_model(product['model']))):
        return False
    if actual and not requested and product and not m.cpu_model(product['model']):
        return False
    return bool(m.identify(title,{'sku':sku},partial=True))


def auto_code(title):
    values=m.identify(title,{})
    if not values:
        return ''
    code=values['sku'].upper() or m.cpu_code(title)
    return code if code and compatible(title,code) else ''


def upgrade(db,clock):
    import desk
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='signal_cancellations'").fetchone():
        return
    with db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='signal_cancellations'").fetchone():
            return
        db.execute("""CREATE TABLE signal_cancellations(
            sku TEXT,city TEXT,ref TEXT,observed TEXT,cancelled TEXT,reason TEXT,
            PRIMARY KEY(sku,city,ref,observed))""")
        db.execute("""CREATE VIEW active_observations AS SELECT o.* FROM observations o
            WHERE o.kind!='signal' OR NOT EXISTS(SELECT 1 FROM signal_cancellations c
              WHERE (c.sku,c.city,c.ref,c.observed)=(o.sku,o.city,o.ref,o.observed))""")
        db.execute('DROP VIEW IF EXISTS source_events_utc')
        db.execute("""CREATE VIEW source_events_utc AS SELECT kind,sku,city,ref,amount,
            strftime('%Y-%m-%dT%H:%M:00Z',observed,'-5 hours') AS observed_at,
            strftime('%Y-%m-%dT%H:%M:00Z',received,'-5 hours') AS available_at
            FROM active_observations WHERE kind IN ('signal','ad')""")
        for r in db.execute("""SELECT o.*,p.title FROM observations o JOIN pepper_inbox p
            ON p.city=o.city AND 'P-'||p.deal=o.ref AND p.minute=o.observed
            WHERE o.kind='signal'"""):
            if m.cpu_code(r['sku']) and m.bad_cpu(r['title']) and not compatible(r['title'],r['sku']):
                db.execute('INSERT OR IGNORE INTO signal_cancellations VALUES(?,?,?,?,?,?)',
                           (*identity(r),clock.strftime(desk.FMT),'Несовместимый товар Pepper'))
        for row in db.execute("""SELECT * FROM pepper_inbox p WHERE stamp=(
              SELECT min(stamp) FROM pepper_inbox WHERE city=p.city AND deal=p.deal)
              AND NOT EXISTS(SELECT 1 FROM observations WHERE kind='signal'
                AND city=p.city AND ref='P-'||p.deal)""").fetchall():
            code=auto_code(row['title'])
            if code and m.cpu_code(code) and row['minute']<=clock.strftime(desk.FMT):
                desk.insert_rows(db,[dict(kind='signal',sku=code,city=row['city'],ref='P-'+row['deal'],
                    observed=row['minute'],rub=f"{row['amount']//100}.{row['amount']%100:02}")],clock)


def identity(r):
    return [r[k] for k in ('sku','city','ref','observed')]


def cancel(db,value,clock):
    from desk import FMT
    parts=json.loads(value)
    if not isinstance(parts,list) or len(parts)!=4 or not all(isinstance(s,str) for s in parts):
        raise ValueError('Некорректный сигнал')
    with db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute("""SELECT 1 FROM active_observations WHERE kind='signal'
                AND (sku,city,ref,observed)=(?,?,?,?)""",parts).fetchone():
            raise ValueError('Сигнал уже отменён или не найден')
        db.execute('INSERT INTO signal_cancellations VALUES(?,?,?,?,?,?)',
                   (*parts,clock.strftime(FMT),'Отменено пользователем'))


def panel(db,records,token):
    rows=[r for r in records if r['kind']=='signal']
    log=list(db.execute('SELECT * FROM signal_cancellations ORDER BY cancelled DESC'))
    if not rows and not log:
        return ''
    out='<section><h2>Сигналы Pepper</h2>'
    for r in reversed(rows):
        label=escape(f"{r['sku']} · {r['city']} · {r['ref']} · {r['amount']/100:.2f} ₽")
        out+=f'<article><b>{label}</b>'
        code=m.cpu_code(r['sku'])
        if code:
            city='tyumen' if r['city']=='Тюмень' else 'novyy_urengoy'
            out+=f' · <a target="_blank" rel="noreferrer" href="https://www.avito.ru/{city}?q={quote(code)}">Найти на Авито</a>'
        if token:
            value=escape(json.dumps(identity(r),ensure_ascii=False))
            out+=f"""<details><summary>Отменить сигнал</summary>
            <form method="post"><input type="hidden" name="token" value="{token}">
            <input type="hidden" name="cancel" value="{value}">
            <button>Подтвердить отмену · {escape(r['ref'])}</button></form></details>"""
        out+='</article>'
    if log:
        out+=f'<details><summary>Журнал отмен · {len(log)}</summary>'
        for r in log:
            out+='<p>'+escape(' · '.join(r[k] for k in ('cancelled','city','ref','sku','reason')))+'</p>'
        out+='</details>'
    return out+'</section>'

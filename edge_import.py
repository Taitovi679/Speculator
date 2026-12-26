"""Local Edge archives. No network. A search code is never a product SKU."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from html import escape
import json
import math
from pathlib import Path
import re
import sqlite3
import time

import catalog
import edge_models
from edge_models import norm
import desk

FIELDS = (*catalog.ATTRS, 'bus', 'form')
LIMIT = 32 * 1024 * 1024
CONTACT = re.compile(r'@|https?:|www\.|t\.me|(?:\d[ ()+.-]*){10}|телефон|ватсап|whatsapp|телеграм|позвон|контакт|адрес|улица',re.I)
LABEL = {'review':'Проверить','rejected':'Исключено','auto_ok':'Совпало'}
SCHEMA = """
CREATE TABLE IF NOT EXISTS edge_history(
 id INTEGER PRIMARY KEY, city TEXT, code TEXT, doc REAL, ref TEXT, amount INTEGER,
 observed_at TEXT, available_at TEXT, imported_at TEXT, title TEXT, attrs TEXT,
 profile TEXT, status TEXT, reason TEXT, UNIQUE(city,code,doc,ref));
CREATE TRIGGER IF NOT EXISTS edge_no_update BEFORE UPDATE ON edge_history
 BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER IF NOT EXISTS edge_no_delete BEFORE DELETE ON edge_history
 BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TABLE IF NOT EXISTS edge_reviews(
 event INTEGER PRIMARY KEY, sku TEXT, reviewed_at TEXT, FOREIGN KEY(event) REFERENCES edge_history(id));
"""


def require(ok):
    if not ok:
        raise ValueError('Некорректный архив Edge')


def safe(value, length=70):
    require(isinstance(value,str) and len(value)<=length)
    # Only remove exact catalogue codes from the contact check.
    checked=re.sub(r'\b(?:bx8071512400f|100-?000000926|100-?100000926wof)\b',' ',value,flags=re.I)
    return '' if CONTACT.search(checked) else value.strip()


def normalized(fields):
    require(isinstance(fields,dict) and set(fields)<=set(FIELDS))
    return {key:safe(value) for key,value in fields.items()}


def timestamp(value, clock):
    require(isinstance(value,str))
    stamp = datetime.fromisoformat(value)
    require(stamp.tzinfo is not None and stamp<=clock)
    return stamp.astimezone(timezone.utc).isoformat()


def assess(profile,attrs,title,conflicts,threshold):
    if edge_models.cpu_title(title) and edge_models.bad_cpu(title):
        return 'rejected','Не отдельный исправный процессор'
    if conflicts or re.search(edge_models.RULES["exclude"],title,re.I) or re.search('на запчасти|неисправ|нерабоч|не работает|только корпус|куплю|ремонт +ssd',title,re.I):
        return 'rejected','конфликт или неподходящий товар'
    left,right = ({k:norm(v) for k,v in obj.items()} for obj in (profile,attrs))
    state,reason = catalog.match(left,right,threshold)
    if state=='rejected':
        return state,reason
    inferred=edge_models.recognize(title,attrs)
    for key in FIELDS:
        want,actual = left.get(key),right.get(key)
        guesses=inferred.get(key,set())
        if want and ((actual and actual!=want) or (guesses and want not in guesses)):
            return 'rejected','конфликт '+key
        if len(guesses)>1 or (actual and guesses and actual not in guesses) or (want and not actual):
            state,reason = 'review','уточнить '+key
    if re.search(r'оптом|опт от|цена за партию|от \d+ шт|лот из|комплект из|внешний корпус',title,re.I):
        return 'review','уточнить комплект и количество'
    if not title or not re.fullmatch(r'[\w][\w .-]{0,69}',profile.get('sku','')):
        return 'review','нужны название и артикул'
    return state,reason


def publish(db,sku,city,ref,amount,observed,clock):
    minute = datetime.fromisoformat(observed).astimezone(desk.TZ).strftime(desk.FMT)
    row = dict(kind='ad',sku=sku,city=city,ref=ref,observed=minute,rub=f'{amount//100}.{amount%100:02}')
    return desk.insert_rows(db,[row],clock.astimezone(desk.TZ).replace(tzinfo=None))


def ingest(db,archive,clock,threshold=.95):
    require(isinstance(archive,dict) and archive.get('schema') in ('speculator.edge.v1','speculator.edge.v2'))
    require(archive.get('currency')=='RUB' and archive.get('unit')=='kopecks')
    require(isinstance(archive.get('snapshots'),list) and 0<len(archive['snapshots'])<=10000)
    db.executescript(SCHEMA)
    pack = lambda x: json.dumps(x,sort_keys=True,ensure_ascii=False)
    added = published = 0
    received = clock.astimezone(timezone.utc).isoformat()
    with db:
        db.execute('BEGIN IMMEDIATE')
        for s in archive['snapshots']:
            city,code,doc = s['city'],s['code'],s['documentTime']
            require(city in desk.CITIES and safe(code,48) and re.fullmatch(r'[\w][\w .-]{0,47}',code))
            require(type(doc) in (float,int) and math.isfinite(doc) and 0<doc<10**15)
            observed = timestamp(s['observed_at'],clock)
            available = timestamp(s['available_at'],clock)
            require(datetime.fromisoformat(available)>=datetime.fromisoformat(observed))
            entries = s['entries']
            require(isinstance(entries,list) and 0<len(entries)<=5000)
            products,profile = s.get('products',{}),normalized(s.get('profile',{}))
            require(isinstance(products,dict))
            if archive['schema']=='speculator.edge.v1':
                require(not products and not profile)
            previous = {row['ref']:row for row in db.execute(
                'SELECT * FROM edge_history WHERE city=? AND code=? AND doc=?',(city,code,doc))}
            seen = set()
            for ref,price in entries:
                require(isinstance(ref,str) and re.fullmatch('[0-9]{6,18}',ref) and ref not in seen)
                require(type(price) is int and 0<price<10**11)
                seen.add(ref)
                product = products.get(ref,{})
                require(isinstance(product,dict))
                title,attrs = safe(product.get('title',''),160),normalized(product.get('attrs',{}))
                conflicts = product.get('conflicts',[])
                require(isinstance(conflicts,list) and all(k in FIELDS for k in conflicts))
                params = (price,observed,available,title,pack(dict(attrs=attrs,conflicts=conflicts)),pack(profile))
                if previous:
                    prior = previous.get(ref)
                    if prior is None or tuple(prior[k] for k in ('amount','observed_at','available_at','title','attrs','profile'))!=params:
                        raise ValueError('Конфликт с сохранённым снимком')
                    continue
                status,reason = assess(profile,attrs,title,conflicts,threshold)
                if status=='auto_ok':
                    try:
                        published += publish(db,profile['sku'],city,ref,price,observed,clock)
                    except ValueError:
                        status,reason='review','конфликт на уровне минуты'
                db.execute('''INSERT INTO edge_history(city,code,doc,ref,amount,observed_at,available_at,
                            title,attrs,profile,imported_at,status,reason) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                           (city,code,doc,ref,*params,received,status,reason))
                added += 1
            require(set(products)<=seen and (not previous or set(previous)==seen))
    return added,published


def approve(db,event,sku,clock):
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute("""SELECT * FROM edge_history WHERE id=? AND status='review'
            AND NOT EXISTS(SELECT 1 FROM edge_reviews WHERE event=edge_history.id)""",(event,)).fetchone()
        if not row or not row['title']:
            raise ValueError('Недоступно для подтверждения')
        import signal_log
        if (edge_models.cpu_title(row['title']) or edge_models.cpu_code(sku)) and not signal_log.compatible(row['title'],sku):
            raise ValueError('Несовместимый процессор или комплект')
        expected = json.loads(row['profile']).get('sku')
        actual = json.loads(row['attrs'])['attrs'].get('sku')
        if any(value and norm(value)!=norm(sku) for value in (expected,actual)):
            raise ValueError('Конфликт артикула')
        publish(db,sku,row['city'],row['ref'],row['amount'],row['observed_at'],clock)
        db.execute('INSERT INTO edge_reviews VALUES(?,?,?)',(event,sku.upper(),clock.astimezone(timezone.utc).isoformat()))


def panel(db,token):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='edge_history'").fetchone():
        return ''
    out = '<section><h2>История Edge</h2>'
    for city,code,n,ids,docs in db.execute('SELECT city,code,count(*),count(DISTINCT ref),count(DISTINCT doc) FROM edge_history GROUP BY city,code'):
        out += f'<p>{escape(city)} · {escape(code)} · снимков {docs} · записей {n} · ID {ids}</p>'
    out += edge_models.overview(db,token)
    out += '<details><summary>Последние 100 наблюдений и проверка аналогов</summary>'
    for r in db.execute('''SELECT h.*,v.sku AS verified FROM edge_history h LEFT JOIN edge_reviews v ON h.id=v.event
                           ORDER BY observed_at DESC,h.id DESC LIMIT 100'''):
        stamp = datetime.fromisoformat(r['observed_at']).astimezone(desk.TZ).strftime('%d.%m.%Y %H:%M:%S')
        label = 'Подтверждено '+r['verified'] if r['verified'] else LABEL[r['status']]+' · '+r['reason']
        attrs = ' · '.join(json.loads(r['attrs'])['attrs'].values())
        out += '<p>'+escape(f"{r['city']} · {r['code']} · {stamp} · ID {r['ref']} · {r['amount']/100:.2f} ₽ · {r['title']} · {attrs} · {label}")+'</p>'
        if token and not r['verified'] and r['status']=='review' and r['title']:
            out += f"""<form method="post"><input type="hidden" name="token" value="{escape(token)}">
            <input type="hidden" name="edge_event" value="{r['id']}"><input name="sku" required placeholder="Артикул после сверки модели, варианта, состояния и комплекта">
            <button>Сверено · добавить как аналог</button></form>"""
    return out+'</details></section>'


def load_file(db,path):
    if path.is_symlink() or not path.is_file():
        raise ValueError
    with path.open('rb') as stream:
        raw = stream.read(LIMIT+1)
    require(len(raw)<=LIMIT)
    cfg = json.loads((desk.ROOT/'config.json').read_text('utf8'))
    return ingest(db,json.loads(raw.decode('utf-8-sig')),datetime.now(timezone.utc),max(.95,float(cfg['confidence'])))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('files',nargs='*',type=Path)
    parser.add_argument('--watch',type=Path)
    args = parser.parse_args()
    if not args.files and not args.watch:
        parser.error('Укажите архив или --watch ПАПКА')
    known = {}
    while True:
        errors = 0
        if args.watch and not args.watch.is_dir():
            print('Папка не найдена. Укажите путь к загрузкам.')
            return 1
        files = args.files + (list(args.watch.glob('speculator-edge-*.json')) if args.watch else [])
        with closing(desk.connect()) as db:
            for path in files:
                try:
                    stat = path.stat()
                    key = (stat.st_size,stat.st_mtime_ns)
                    if known.get(path)==key:
                        continue
                    count,added = load_file(db,path)
                    known[path]=key
                    print(f'Новых записей Edge {count}, добавлено в аналоги {added}',flush=True)
                except (ValueError,TypeError,KeyError,AttributeError,RecursionError,OverflowError,OSError,sqlite3.Error):
                    print('Архив не принят. Проверьте формат, даты, конфликты и доступ к файлу.',flush=True)
                    errors += 1
        if not args.watch:
            return int(bool(errors))
        time.sleep(15)


if __name__=='__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass

import market
import catalog
import argparse
import csv
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from finance import evaluate

ROOT = Path(__file__).resolve().parent
VERSION = '0.3.4'


def pack(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def stamp(t):
    return datetime.strptime(t,'%Y-%m-%dT%H:%M:%SZ')


def visible(row,t):
    return max(stamp(row[x]) for x in ('observed_at','available_at'))<=stamp(t)


def load(root,db):
    events,errors={},[]
    with (root/'data/lots.csv').open(encoding='utf-8-sig',newline='') as f:
        lots=list(csv.DictReader(f))
    offers=json.loads((root/'data/listings.json').read_text('utf-8-sig'))
    for kind,rows,key in [('lot',lots,'lot'),('listing',offers,'id')]:
        for i,r in enumerate(rows,1):
            try:
                fields=('lot sku city signal store checkout freight retail status detected observed_at available_at shop old'
                        if kind=='lot' else 'id sku city price observed_at available_at brand model variant kit condition')
                if set(r)!=set(fields.split()) or not all(r[x] for x in (key,'sku','city')):
                    raise ValueError
                stamp(r['observed_at'])
                stamp(r['available_at'])
                if kind=='lot':
                    stamp(r['detected'])
                for field in ('signal store checkout freight retail old'.split() if kind=='lot' else ['price']):
                    value=r[field]
                    if value in ('',None):
                        r[field]=None
                    elif not str(value).isdigit() or int(value)<int(field!='freight'):
                        raise ValueError
                    else:
                        r[field]=int(value)
                payload=pack(r)
                eid=digest(kind+payload)
                db.execute("INSERT OR IGNORE INTO facts VALUES(?,?,?,?,?,?,?, ?,NULL)",
                           (eid,'demo',r[key],kind,r['city'],r['observed_at'],r['available_at'],payload))
                events[eid]=(kind,r)
            except (ValueError,TypeError,KeyError):
                errors.append(f'{kind} №{i} — ошибка полей, суммы или времени UTC')
    (root/'quarantine.txt').write_text('\n'.join(errors),'utf-8')
    if errors:
        raise ValueError('Импорт остановлен. См. quarantine.txt')
    for kind,x in catalog.extras(root):
        payload=pack(x)
        eid=digest(kind+payload)
        db.execute("INSERT OR IGNORE INTO facts VALUES(?,?,?,?,?,?,?,?,NULL)",
                   (eid,'demo',x['sku'],kind,x.get('city'),x['observed_at'],x['available_at'],payload))
        events[eid]=(kind,x)
    return events


def decide(cfg,r,events,profile):
    reasons=[]
    dt=(stamp(r['observed_at'])-stamp(r['detected'])).total_seconds()/60
    if stamp(r['observed_at'])>stamp(r['available_at']) or abs(dt-cfg['recheck'])>cfg['tolerance']:
        reasons.append('нет своевременной проверки')
    if r['status']!='VERIFIED' or not r['checkout']:
        reasons.append('подтвердить цену оформления и наличие')
    hist=catalog.history((x for kind,x in events.values() if kind=='history'),r,cfg['coverage'])
    if hist['suspicious']:
        reasons.append('старая цена выше исторического максимума')
    if hist['level']!='A':
        reasons.append('история ниже A')
    if r['freight'] is None or not r['retail'] or any(cfg.get(k) is None for k in ('tax','commission','capital_daily')):
        reasons.append('неполные расходы или ориентир розницы')
    by_id={}
    for eid,(kind,x) in events.items():
        if kind!='listing' or x['city']!=r['city'] or not visible(x,r['available_at']):
            continue
        old=by_id.get(x['id'])
        if not old or (x['observed_at'],x['available_at'],eid)>old[:3]:
            by_id[x['id']]=(x['observed_at'],x['available_at'],eid,x)
    pairs=catalog.compare(events,r,by_id.values(),cfg['confidence'])
    matches=[(x['eid'],x['price']) for x in pairs if x['state'] in ('manual','auto_ok') and x['price']]
    if len(matches)<cfg['min_matches']:
        reasons.append('мало аналогов')
    out=dict(history=hist,pairs=pairs,n=len(matches),inputs=sorted(i for i,_ in matches))
    if r['status'] in ('EXPIRED','UNAVAILABLE'):
        return dict(out,decision='Отклонить',reason='Акция завершена или товар недоступен')
    if reasons:
        if len(reasons)==1 and hist['level']!='A' and not hist['suspicious']:
            out.update(evaluate(cfg,r,sorted(v for _,v in matches),profile))
        return dict(out,decision='Проверить',reason=', '.join(reasons))
    result=evaluate(cfg,r,sorted(v for _,v in matches),profile)
    return dict(out,**market.screen(result,r['checkout'],cfg.get('alert_gap',70),cfg.get('alert_roi',100)))


def rub(x):
    return '—' if x is None else f'{x/100:.2f}'.replace('.',',')


def report(root,rows):
    lines=['# Спекулянт · 0.3.4 · неделя 1','',
           'Синтетические данные · рубли · стандартный профиль · 14 дней. Рыночного вывода нет.',
           '','Цена входа учитывает финансовый порог. Бюджет проверяется отдельно. Все тарифы условные.']
    table=[['Лот','Город','Профиль','Решение','Цена','Предел','База','Умеренный','Тяжёлый','Причина']]
    for r,p,d in rows:
        sc=d.get('scenarios',{})
        table.append([r['lot'],r['city'],p,d['decision'],rub(r['checkout']),rub(d.get('limit')),
                      *(rub(sc.get(k,{}).get('E')) for k in ['база','умеренный','тяжёлый']),d['reason']])
        if p!='стандарт':
            continue
        lines+=['',f"## {r['lot']} · {r['sku']} · {r['city']} — {d['decision']}",'',d['reason']+'.','',
                f"Оформление {rub(r['checkout'])} ₽ · история {d['history']['level']} · аналогов {d['n']}"]
        hist=d['history']
        lines+=['','| Дней | Покрытие | Минимум | Медиана |','|---:|---:|---:|---:|']
        for days,w in hist['windows'].items():
            lines.append(f"| {days} | {w['days']}/{days} | {rub(w['low'])} | {rub(w['median'])} |")
        lines+=['',f"За 90 дней наблюдалось акций — {hist['periods']}. Средняя длительность в днях — {hist['duration'] or '—'}.",
                'На проверку — '+(', '.join(x['id'] for x in d['pairs'] if x['state']=='review') or 'нет')+'.']
        if sc:
            lines+=['',f"Медиана {rub(d['median'])} ₽ · P25 {rub(d['lower'])} ₽ · предел {rub(d['limit'])} ₽"+
                    (' (граница поиска)' if d['capped'] else ''),'',
                    '| Сценарий | Себестоимость | S | L | U | E | Порог |','|---|---:|---:|---:|---:|---:|---:|']
            for name in ('база','умеренный','тяжёлый'):
                lines.append('| '+name+' | '+' | '.join(rub(sc[name][k]) for k in ('B','S','L','U','E','target'))+' |')
    lines+=['','S — обычный исход, L — срочный, U — открытый остаток. E — взвешенный экономический результат. Порог применяется к умеренному стрессу.']
    (root/'report.md').write_text('\n'.join(lines)+'\n','utf-8')
    with (root/'report.csv').open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f,delimiter=';').writerows(table)
    with (root/'matching.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f,delimiter=';')
        writer.writerow(['Лот','Артикул','ID','Снимок UTC','Статус','Причина'])
        for r,p,d in rows:
            if p=='стандарт':
                for x in d['pairs']:
                    writer.writerow([r['lot'],r['sku'],x['id'],x['snapshot'],x['state'],x['why']])
    return table


def run(root=ROOT):
    cfg=json.loads((root/'config.json').read_text('utf-8'))
    if cfg['network'] or not cfg['demo']:
        raise ValueError('Только локальная демонстрация')
    db=sqlite3.connect(root/'demo.sqlite')
    try:
        db.executescript((root/'schema.sql').read_text('utf-8'))
        with db:
            events={i:e for i,e in load(root,db).items() if visible(e[1],cfg['as_of'])}
            h=digest(pack(cfg))
            rid=digest(VERSION+h+pack(sorted(events)))
            db.execute('INSERT OR IGNORE INTO runs VALUES(?,?,?,?,?,?,?)',
                       (rid,cfg['as_of'],datetime.now(timezone.utc).isoformat(),'demo1',VERSION,h,42))
            rows=[]
            for eid,(kind,r) in events.items():
                if kind!='lot':
                    continue
                for p in cfg['profiles']:
                    d=decide(cfg,r,events,p)
                    rows.append((r,p,d))
                    db.execute('INSERT OR IGNORE INTO decisions VALUES(?,?,?,?,?,?,?)',
                               (rid,r['lot'],r['city'],p,'S1',pack([eid]+d['inputs']),pack(d)))
        return report(root,rows)
    finally:
        db.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['rechecks','init-db','run','report','sources-status','eval-matching'])
    parser.add_argument('--week',type=int,choices=[1],default=1)
    args=parser.parse_args()
    if args.action=='rechecks':
        from contextlib import closing
        import desk, rechecks
        path = ROOT/'observations.sqlite'
        data = []
        if path.exists():
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
                data = list(rechecks.rows(db,desk.now()))
        print(rechecks.summary(data))
        print(' | '.join(rechecks.HEADERS))
        for row in data:
            print(' | '.join(map(str,row)))
    elif args.action=='sources-status':
        print((ROOT/'docs/sources.md').read_text('utf-8'))
        import collector, desk
        from contextlib import closing
        print(' | '.join(collector.HEADERS))
        if (ROOT/'observations.sqlite').exists():
            with closing(desk.connect()) as db:
                for row in collector.status(db):
                    print(' | '.join(map(str,row)))
                import alerts
                for line in alerts.status(db):
                    print(line)
        else:
            print('Pepper и Авито: локальных загрузок пока нет')
    elif args.action=='init-db':
        with sqlite3.connect(ROOT/'demo.sqlite') as db:
            db.executescript((ROOT/'schema.sql').read_text('utf-8'))
    elif args.action=='eval-matching':
        pairs=json.loads((ROOT/'data/pairs.json').read_text('utf-8'))
        cfg=json.loads((ROOT/'config.json').read_text('utf-8'))
        result=catalog.audit(pairs,cfg['confidence'])
        print('Синтетический контроль',result)
        if (result['precision'] or 0)<.95:
            raise SystemExit(1)
    else:
        for line in run():
            print(' | '.join(line))

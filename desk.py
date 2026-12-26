"""Local intake for manually verified observations. No remote adapters."""
import csv
import feeds
import json
import re
import sqlite3
import signal_log
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from html import escape
from pathlib import Path
from statistics import median

ROOT=Path(__file__).resolve().parent
TZ=timezone(timedelta(hours=5))
FIELDS=['kind','sku','city','ref','observed','rub']
CITIES=['Тюмень','Новый Уренгой']
TYPES={'signal':'Сигнал Pepper','store':'Магазин · цена подтверждена','absent':'Магазин · нет в наличии',
       'ad':'Авито · сопоставимый аналог','history':'История магазина','cost':'Расход на источник','minutes':'Время работы · целые минуты'}
SOURCES={'Pepper':'Автоматический доступ не подтверждён','Магазины':'Цена и наличие проверяются вручную',
         'Авито':'Прямой API не подключён. Monitora — по локальной настройке','Priceva':'Подписка и API не подключены'}
FEED_TYPES={'catalog':'Каталог · доступно','catalog_out':'Каталог · отсутствует'}
FMT='%Y-%m-%dT%H:%M'


def now():
    return datetime.now(TZ).replace(tzinfo=None,second=0,microsecond=0)


def connect(folder=ROOT):
    db=sqlite3.connect(folder/'observations.sqlite')
    db.row_factory=sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS pepper_inbox(city TEXT,deal TEXT,stamp TEXT,minute TEXT,
      title TEXT,amount INTEGER,sku TEXT,PRIMARY KEY(city,deal,stamp));
    CREATE TABLE IF NOT EXISTS pepper_profiles(sku TEXT,title TEXT,saved TEXT);
    CREATE TABLE IF NOT EXISTS observations(
      kind TEXT,sku TEXT,city TEXT,ref TEXT,observed TEXT,amount INTEGER,received TEXT,
      PRIMARY KEY(kind,sku,city,ref,observed));
    CREATE TRIGGER IF NOT EXISTS no_update BEFORE UPDATE ON observations
      BEGIN SELECT RAISE(ABORT,'immutable'); END;
    CREATE TRIGGER IF NOT EXISTS no_delete BEFORE DELETE ON observations
      BEGIN SELECT RAISE(ABORT,'immutable'); END;
    """)
    signal_log.upgrade(db,now())
    return db


def parse(raw):
    text=raw.lstrip('\ufeff').strip()
    if text.startswith('['):
        return json.loads(text)
    reader=csv.DictReader(text.splitlines(),delimiter=';')
    if reader.fieldnames!=FIELDS:
        raise ValueError('Нужны заголовки шаблона CSV и разделитель ;')
    return list(reader)


def ingest(db,rows,clock):
    with db:
        return insert_rows(db,rows,clock)


def parse_amount(kind,price):
    if kind=='minutes':
        if not re.fullmatch(r'[0-9]{1,4}(?:[.,]0{1,2})?',price) or not 1<=Decimal(price.replace(',','.'))<=1440:
            raise ValueError('Укажите целые минуты от 1 до 1440 без знака рубля')
        return int(Decimal(price.replace(',','.'))*100)
    if not price:
        if kind=='absent':
            return 0
        raise ValueError('Сумма не заполнена. Введите цену, например 2990 или 2 990,50 ₽')
    match=re.fullmatch(r'([0-9]{1,9}|[0-9]{1,3}(?:[ \u00a0\u202f\u2009][0-9]{3}){1,2})'
                       r'([.,][0-9]{1,2})?[ \u00a0\u202f\u2009]*(?:₽|руб\.?|р\.?|RUB)?',price,re.I)
    if not match:
        raise ValueError('Проверьте сумму. Введите 2990, 2990.50 или 2 990,50 ₽. Не более двух знаков после запятой')
    whole=''.join(match[1].split())
    cents=int(whole)*100+int((match[2] or '')[1:].ljust(2,'0'))
    if (kind=='absent')!=(cents==0):
        raise ValueError('Нулевая сумма допустима только при отсутствии товара')
    return cents


def insert_rows(db,rows,clock):
    """Caller owns the transaction."""
    if not rows or len(rows)>5000:
        raise ValueError('Нужно от 1 до 5000 строк')
    count=0
    for i,r in enumerate(rows,1):
        try:
            if not isinstance(r,dict) or set(r)!=set(FIELDS):
                raise ValueError('Проверьте набор полей')
            if any(type(v) not in (str,int) for v in r.values()):
                raise ValueError('Ожидаются строки или целые числа')
            kind,sku,city,ref,t,price=[str(r[k]).strip() for k in FIELDS]
            sku=sku.upper()
            if kind not in (TYPES | FEED_TYPES) or city not in CITIES:
                raise ValueError('Неизвестный тип или город')
            if not all(re.fullmatch(r'[\w][\w .-]{0,69}',s) for s in (sku,ref)):
                raise ValueError('Проверьте SKU и код источника')
            try:
                dt=datetime.strptime(t,FMT)
            except ValueError:
                raise ValueError('Нужна дата ГГГГ-ММ-ДДTчч:мм') from None
            if dt>clock or dt.strftime(FMT)!=t:
                raise ValueError('Проверьте время, будущие даты запрещены')
            if kind=='signal' and ref.startswith('P-'):
                deal=db.execute('SELECT title FROM pepper_inbox WHERE city=? AND deal=? ORDER BY stamp DESC LIMIT 1',
                                (city,ref[2:])).fetchone()
                if deal and not signal_log.compatible(deal[0],sku):
                    raise ValueError('Товар Pepper и код сигнала несовместимы')
            cents=parse_amount(kind,price)
            key=(kind,sku,city,ref,t)
            old=db.execute('SELECT amount FROM observations WHERE kind=? AND sku=? AND city=? AND ref=? AND observed=?',key).fetchone()
            if old:
                if old[0]!=cents:
                    raise ValueError('Конфликт сумм одного наблюдения')
                continue
            if kind in ('store','absent') and db.execute("SELECT 1 FROM observations WHERE kind IN ('store','absent') AND sku=? AND city=? AND ref=? AND observed=?",key[1:]).fetchone():
                raise ValueError('Противоречие по наличию')
            db.execute('INSERT INTO observations VALUES(?,?,?,?,?,?,?)',(*key,cents,clock.strftime(FMT)))
            count+=1
        except ValueError as exc:
            raise ValueError(f'Строка {i}. {exc}') from exc
    return count


def diagnostic(db,clock,source=None):
    import pepper_match
    source=source or pepper_match.index(db,clock,ROOT)
    records=list(db.execute("""SELECT * FROM observations o WHERE observed<=? AND received<=?
        AND (kind!='signal' OR NOT EXISTS(SELECT 1 FROM signal_cancellations c WHERE
        (c.sku,c.city,c.ref,c.observed)=(o.sku,o.city,o.ref,o.observed) AND cancelled<=?))
        ORDER BY observed,ref""",(clock.strftime(FMT),)*3))
    cards=[]
    cutoff=(clock-timedelta(hours=24)).strftime(FMT)
    for r in records:
        if r['kind']!='signal':
            continue
        start=datetime.strptime(r['observed'],FMT)
        early,late=[start+timedelta(minutes=m) for m in (110,130)]
        linked=[x for x in records if x['sku']==r['sku'] and x['city']==r['city']]
        checks=[x for x in linked if x['kind'] in ('store','absent') and x['ref']==r['ref']
                and early.strftime(FMT)<=x['observed']<=late.strftime(FMT)]
        state='Пропущено' if clock>late else ('Проверить сейчас' if clock>=early else 'Ожидание')
        if checks:
            state='Нет в наличии' if checks[-1]['kind']=='absent' else 'Подтверждено'
        ads={x['ref']:x['amount'] for x in linked if x['kind']=='ad' and x['observed']>=cutoff}
        pepper_match.compare(r,r["city"],ads,source)
        history={x['observed'][:10] for x in linked if x['kind']=='history' and x['ref']==r['ref']
                 and (start-timedelta(days=90)).date()<=datetime.strptime(x['observed'],FMT).date()<start.date()}
        cards.append([r['sku'],r['city'],r['ref'],r['observed'].replace('T',' '),f"{r['amount']/100:.2f}",
                      early.strftime('%d.%m %H:%M')+'–'+late.strftime('%d.%m %H:%M'),state,
                      f"{checks[-1]['amount']/100:.2f}" if state=='Подтверждено' else '—',
                      len(ads),f'{median(ads.values())/100:.2f}' if len(ads)>=5 else '—',f'{len(history)}/90'])
    return records,cards


def page(db,clock,note='',token=None,root=ROOT):
    import pepper_match
    import bridge
    import collector
    import rechecks
    import edge_import
    checks = list(rechecks.rows(db,clock))
    import alerts
    from dashboard import dashboard
    source=pepper_match.index(db,clock,root)
    records,cards=diagnostic(db,clock,source)
    def table(headers,rows):
        def row(values,tag):
            return '<tr>'+''.join(f'<{tag}>{escape(str(v))}</{tag}>' for v in values)+'</tr>'
        return '<div class="scroll"><table>'+row(headers,'th')+''.join(row(x,'td') for x in rows)+'</table></div>'
    sources=[]
    for name,kinds in [('Каталоги',list(FEED_TYPES)),('Pepper',['signal']),('Магазины',['store','absent']),('Авито',['ad']),('История',['history'])]:
        items=[x for x in records if x['kind'] in kinds]
        last=items[-1]['observed'] if items else None
        status='Нет данных' if not last else ('Старше суток' if clock-datetime.strptime(last,FMT)>timedelta(days=1) else 'За последние сутки')
        sources.append([name,len(items),last.replace('T',' ') if last else '—',status])
    total=sum(x['amount'] for x in records if x['kind']=='cost')
    missed=sum(c[6]=='Пропущено' for c in cards)
    def select(k,opts):
        return f'<select name="{k}">'+''.join(f'<option value="{v}">{title}</option>' for v,title in opts.items())+'</select>'
    form=''
    if token:
        form=f"""<section><h2>Новое наблюдение</h2><form method="post">
        <input type="hidden" name="token" value="{token}"><div class="grid">
        <label>Тип{select('kind',TYPES)}</label><label>Город{select('city',dict(zip(CITIES,CITIES)))}</label>
        <label>Точный артикул и вариант<input required name="sku" placeholder="Модель и комплектация"></label>
        <label>Код акции или ID объявления<input required name="ref"></label>
        <label>Время наблюдения · UTC+5<input required type="datetime-local" name="observed" value="{clock.strftime(FMT)}"></label>
        <label>Сумма в рублях или минуты<input name="rub" inputmode="decimal" placeholder="2 990,50 ₽ или 30"></label></div>
        <p>Для цены подойдут 2990 или 2 990,50 ₽. Для времени введите целые минуты. Оставляйте поле пустым только для «Магазин · нет в наличии».</p><p>Для сигнала, магазина и истории используйте один код акции. На каждый новый сигнал задайте новый код. Для Авито укажите ID объявления. Перед добавлением сверьте состояние, модель и комплект. Не вводите личные данные.</p>
        <button>Сохранить локально</button></form>
        <details><summary>Сопоставление Pepper с Авито</summary>
        <p>Один точный артикул для одного варианта. Профиль применяется ко всем сигналам этого артикула. Пустое название сбрасывает профиль.</p>
        <form method="post"><input type="hidden" name="token" value="{token}">
        <label>Артикул сохранённого сигнала<input name="sku" required></label>
        <label>Название Pepper с характеристиками<input name="pepper_title" maxlength="160" placeholder="Kingston NV3 1 ТБ новый полный комплект"></label>
        <button>Сохранить профиль</button></form></details>
        <details><summary>Импорт CSV или JSON</summary><form method="post"><input type="hidden" name="token" value="{token}">
        <p>Вставьте CSV с заголовком из template.csv или JSON-массив. Только разрешённые наблюдения.</p>
        <textarea required name="batch" rows="6"></textarea><button>Проверить и добавить</button></form></details></section>"""
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Спекулянт · Источники</title><style>body{{margin:3% auto;padding:0 3%;max-width:1250px;background:#eff4f6;color:#173446;font:16px/1.5 system-ui}}
    section,header{{background:white;border-radius:16px;padding:22px;margin-bottom:16px}}header{{background:#11354a;color:white}}h1,h2{{margin:0 0 12px}}
    .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}}input,select,textarea,button{{display:block;width:100%;padding:11px;border:1px solid #aebfc6;border-radius:7px;box-sizing:border-box;font:inherit}}
    article{{padding:14px;margin:10px 0;background:#f4f8fa;border-radius:10px}}button{{width:auto;background:#007263;color:white;cursor:pointer}}summary{{cursor:pointer;margin-top:16px}}.scroll{{overflow:auto}}table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:9px;border-bottom:1px solid #d5e0e5}}th{{background:#e8f3f1}}strong{{color:#ffdc91}}</style>
    <header>СПЕКУЛЯНТ · 0.3.4.8 &nbsp; / &nbsp; Локальный режим · {clock:%d.%m.%Y %H:%M} UTC+5
    <h1>Диспетчер источников</h1>Записей в расчётной базе {len(records)} · Сигналов {len(cards)} · Пропущено {missed} · Введённые расходы {total/100:.2f} ₽
    <br>Архив Edge учитывается отдельно. В расчёт попадают только допущенные аналоги.<br><strong>{escape(note)}</strong></header>
    {signal_log.panel(db,records,token)}{pepper_match.ryzen_report(db,clock,records,source,token)}{bridge.panel(db,root,token,source)}<section><h2>Повторная проверка и цены</h2>
    {table(['SKU','Город','Код','Сигнал','₽','Окно UTC+5','Проверка','Магазин ₽','Аналоги','Медиана ₽','История'],cards) if cards else 'Нет сигналов. Сначала добавьте наблюдение типа «Сигнал Pepper».'}
    <p>Медиана по последним ценам минимум пяти разных ID за 24 часа на момент открытия страницы. История — число дней с записями. Пропущенная проверка означает неизвестный результат. Для обновления перезагрузите страницу.</p></section>{dashboard(records,clock,root,source)}{edge_import.panel(db,token)}{alerts.panel(db,token)}{form}{feeds.preview(root,db,clock,token,select)}
    <section><h2>Покрытие ручных наблюдений</h2>{table(['Источник','Записей','Последнее наблюдение','Свежесть'],sources)}
    <h2>Авито · повторные наблюдения</h2><p>{rechecks.summary(checks)}</p>
    {table(rechecks.HEADERS,checks[:100]) if checks else ''}
    <p>До 100 строк. Полный список — python monitor.py rechecks. Изменение цены относительно предыдущего календарного дня, время UTC+5.</p>
    <h2>Автосбор из локальных выгрузок</h2>{table(collector.HEADERS,collector.status(db))}
    <h2>Прямые подключения к площадкам выключены</h2>{table(['Источник','Основание'],SOURCES.items())}
    <p>Состояние локальной базы. Доступность сайтов в реальном времени не проверяется. Расчёты только сценарные.</p></section></html>"""


def serve(folder=ROOT,port=8731):
    import secrets
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    from urllib.parse import parse_qs,quote,unquote
    token=secrets.token_hex(24)
    import bridge
    bridge.key(folder)
    class Handler(BaseHTTPRequestHandler):
        timeout=15

        def handle(self):
            try:
                super().handle()
            except (ConnectionAbortedError,ConnectionResetError,BrokenPipeError):
                print('Соединение прервано. Сервер продолжает работу.',flush=True)

        def log_message(self,*args):
            pass

        def handle_request(self,post):
            host='127.0.0.1:'+str(self.server.server_port)
            if post and self.path=='/edge' and self.headers.get('Host')==host:
                import bridge
                with closing(connect(folder)) as db:
                    return bridge.receive(self,folder,db)
            if self.headers.get('Host')!=host or self.path.split('?')[0]!='/':
                return self.send_error(403)
            with closing(connect(folder)) as db:
                if post:
                    if self.headers.get('Origin','http://'+host)!='http://'+host:
                        return self.send_error(403)
                    try:
                        length=int(self.headers.get('Content-Length',0))
                        if not 0<length<=2000000:
                            return self.send_error(413)
                        fields=parse_qs(self.rfile.read(length).decode(),keep_blank_values=True,max_num_fields=10)
                        data={k:v[0] for k,v in fields.items()}
                        if data.pop('token',None)!=token:
                            return self.send_error(403)
                        if 'cancel' in data:
                            signal_log.cancel(db,data['cancel'],now())
                            msg='Сигнал отменён. История сохранена.'
                        elif 'deal' in data:
                            import bridge
                            bridge.confirm(db,data,now())
                            msg='Сигнал Pepper добавлен.'
                        elif 'pepper_title' in data:
                            import pepper_match
                            pepper_match.save(db,data,now())
                            msg='Профиль Pepper обновлён.'
                        elif 'link_city' in data or 'unlink_city' in data:
                            import edge_models
                            edge_models.link(db,data)
                            msg='Просмотр истории обновлён. Исходные снимки сохранены.'
                        elif 'edge_event' in data:
                            import edge_import
                            edge_import.approve(db,data['edge_event'],data.get('sku','').strip(),datetime.now(TZ))
                            msg='Аналог Edge подтверждён.'
                        else:
                            if 'feed' in data:
                                if not {'city','sku','ref'}<=data.keys() or data['city'] not in CITIES:
                                    raise ValueError('Проверьте поля каталога')
                                rows,review=feeds.review(data,folder,now(),token)
                                if review:
                                    return self.html(review.encode())
                            else:
                                rows=parse(data['batch']) if 'batch' in data else [data]
                                if any(isinstance(r,dict) and str(r.get('kind','')).strip() in FEED_TYPES for r in rows):
                                    raise ValueError('Используйте форму каталога')
                            n=ingest(db,rows,now())
                            msg=f'Добавлено {n}. Повторов {len(rows)-n}.'
                    except (ValueError,csv.Error) as exc:
                        prefix='Пакет отклонён. ' if 'batch' in data else 'Запись не добавлена. '
                        msg=prefix+str(exc)[:160]
                    self.send_response(303)
                    self.send_header('Location','/?'+quote(msg,safe=''))
                    self.end_headers()
                else:
                    body=page(db,datetime.now(TZ).replace(tzinfo=None),unquote(self.path.partition('?')[2]),token,folder).encode()
                    self.html(body)

        def html(self,body):
            self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'")
            self.send_header('Content-Length',str(len(body)))
            self.end_headers()
            if self.command!='HEAD':
                self.wfile.write(body)

        def do_HEAD(self):
            self.handle_request(False)

        def do_GET(self):
            self.handle_request(False)

        def do_POST(self):
            self.handle_request(True)

    return ThreadingHTTPServer(('127.0.0.1',port),Handler)


if __name__=='__main__':
    import sys
    if '--snapshot' in sys.argv:
        with closing(connect()) as db:
            (ROOT/'sources.html').write_text(page(db,now(),'Статический отчёт. Для ввода запустите SOURCES.bat.'),'utf8')
    else:
        import webbrowser
        import threading
        from http.client import HTTPConnection,HTTPException
        def check():
            try:
                with closing(HTTPConnection('127.0.0.1',8731,timeout=12)) as c:
                    c.request('GET','/')
                    response=c.getresponse()
                    if response.status!=200 or 'Ключ подключения Edge'.encode() not in response.read():
                        print('Ошибка проверки страницы подключения Edge.',flush=True)
                        return
                print('0.3.4.8 · SQLite и Pepper · страница проверена',flush=True)
                webbrowser.open(url)
            except (OSError,HTTPException) as exc:
                print('Ошибка проверки страницы:',exc,flush=True)
        with serve() as server:
            url='http://127.0.0.1:8731/'
            print(url,'· Ctrl+C для остановки',flush=True)
            threading.Thread(target=check,daemon=True).start()
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass

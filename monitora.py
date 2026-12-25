"""Read completed Monitora searches only. Never start, repeat or change a run."""
import json
import os
import re
import time
from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode

import desk

HOST = 'app.monitora.ru'
BASE = '/api/v1/runs/'
LIMIT = 4 * 1024 * 1024


class Stop(Exception):
    pass


class Client:
    def __init__(self, key):
        self.key = key
        self.next_request = 0

    def get(self, path):
        time.sleep(max(0, self.next_request - time.monotonic()))
        self.next_request = time.monotonic() + 2.2
        conn = HTTPSConnection(HOST, timeout=15)
        try:
            conn.request('GET', BASE + path, headers={
                'Authorization': 'Bearer ' + self.key, 'Accept': 'application/json'})
            response = conn.getresponse()
            if response.status in (401, 403, 429):
                raise Stop(response.status)
            if response.status != 200:
                raise ValueError
            body = response.read(LIMIT+1)
            if len(body) > LIMIT:
                raise ValueError
            return json.loads(body)
        finally:
            conn.close()


def snapshot(meta, rule, clock):
    if meta['id'] != rule['run_id'] or meta['status'] != 'done':
        raise ValueError
    req = meta['request']
    latest = meta.get('lastSnapshot') or {}
    if (req['kind'] != 'search' or req['locationName'] != rule['city']
            or len(req['locations']) != 1 or latest.get('scope', 'search') != 'search'):
        raise ValueError
    when = datetime.fromisoformat(meta['finishedAt'])
    if when.tzinfo is None:
        raise ValueError
    local = when.astimezone(desk.TZ).replace(tzinfo=None, second=0, microsecond=0)
    if local > clock:
        raise ValueError
    return when.astimezone(timezone.utc).isoformat(), local.strftime(desk.FMT), latest.get('number', meta.get('snapshots'))


def listings(client, path, rule):
    query = {'fields':'id,title,price', 'limit':200}
    seen = set()
    rows = {}
    for _ in range(25):
        page = client.get(path + '/listings?' + urlencode(query))
        if not isinstance(page['data'], list):
            raise ValueError
        for item in page['data']:
            ref, price = item['id'], item['price']
            if not re.fullmatch(r'[0-9]{1,18}', ref):
                raise ValueError
            if type(price) is not int or not 0 < price <= 999999999:
                continue
            if not re.search(r'(?<!\w)' + re.escape(rule['keyword']) + r'(?!\w)', item['title'], re.I):
                continue
            if rows.setdefault(ref, price*100) != price*100:
                raise ValueError
        cursor = page['nextCursor']
        if cursor is None:
            return rows
        if not isinstance(cursor, str) or not cursor or cursor in seen:
            raise ValueError
        seen.add(cursor)
        query['cursor'] = cursor
    raise ValueError


def collect(db, client, rule, clock):
    path = str(rule['run_id'])
    version = snapshot(client.get(path), rule, clock)
    utc, local, number = version
    if type(number) is not int:
        raise ValueError
    key = (rule['run_id'], number, utc, rule['sku'], rule['city'], rule['keyword'])
    if db.execute('SELECT 1 FROM api_snapshots WHERE (run,num,finished,sku,city,keyword)=(?,?,?,?,?,?)', key).fetchone():
        return 'Кэш'
    rows = listings(client, path, rule)
    if snapshot(client.get(path), rule, clock) != version:
        raise ValueError
    received = desk.now() if isinstance(client, Client) else clock
    with db:
        db.execute('INSERT OR IGNORE INTO api_snapshots VALUES(?,?,?,?,?,?,?,?)',
                   (*key, received.replace(tzinfo=desk.TZ).astimezone(timezone.utc).isoformat(), len(rows)))
        db.executemany('INSERT OR IGNORE INTO candidates VALUES(?,?,?,?,?,?,?)',
                       [('avito-api', ref, rule['sku'], rule['city'], local, amount, received.strftime(desk.FMT))
                        for ref, amount in rows.items()])
    return 'OK'


def scan(root, db, clock, client=None):
    config = root/'monitora.local.json'
    if not config.exists():
        return 0
    try:
        cfg = json.loads(config.read_text('utf-8-sig'))
        if cfg['enabled'] is not True:
            return 0
        rules = cfg['searches']
        if not isinstance(rules, list) or not 1 <= len(rules) <= 10:
            raise ValueError
        for rule in rules:
            if (type(rule['run_id']) is not int or rule['run_id'] <= 0 or rule['city'] not in desk.CITIES
                    or not re.fullmatch(r'[\w][\w .-]{0,69}', rule['sku'])
                    or not re.fullmatch(r'[\w][\w .-]{0,69}', rule['keyword'])):
                raise ValueError
            rule['sku'] = rule['sku'].upper()
        if client is None:
            token = os.environ.get('MONITORA_KEY','')
            if not token.startswith('mk_live_') or not token.isascii() or not token.isprintable():
                raise ValueError
            client = Client(token)
    except (OSError, ValueError, TypeError, KeyError):
        print('Monitora: проверьте monitora.local.json и MONITORA_KEY')
        return 1
    db.executescript("""
        CREATE TABLE IF NOT EXISTS api_snapshots(run INTEGER,num INTEGER,finished TEXT,
            sku TEXT,city TEXT,keyword TEXT,received TEXT,n INTEGER,
            PRIMARY KEY(run,num,finished,sku,city,keyword));
        CREATE TABLE IF NOT EXISTS api_checks(run INTEGER, checked TEXT, state TEXT);
        CREATE TABLE IF NOT EXISTS candidates(source TEXT,ref TEXT,sku TEXT,city TEXT,
            observed TEXT,amount INTEGER,received TEXT,UNIQUE(source,ref,sku,city,observed,amount));
    """)
    last = db.execute('SELECT checked,state FROM api_checks ORDER BY rowid DESC LIMIT 1').fetchone()
    if last:
        if last[1].startswith('HTTP'):
            print('Monitora: остановлено', last[1])
            return 1
        if (clock-datetime.fromisoformat(last[0])).total_seconds() < 900:
            return 0
    errors = 0
    for rule in rules:
        try:
            state = collect(db,client,rule,clock)
        except Stop as exc:
            state = 'HTTP ' + str(exc.args[0])
        except (OSError, HTTPException, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            state = 'Нет полного снимка'
        with db:
            db.execute('INSERT INTO api_checks VALUES(?,?,?)',(rule['run_id'],clock.strftime(desk.FMT),state))
        print('Monitora',rule['run_id'],state)
        if state.startswith('HTTP'):
            return 1
        errors += state != 'OK' and state != 'Кэш'
    return errors


def status(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='api_checks'").fetchone():
        for run, total, ok, last, state in db.execute("""
            SELECT run,count(*),count(*) FILTER(WHERE state IN ('OK','Кэш')),
            max(checked) FILTER(WHERE state IN ('OK','Кэш')),
            (SELECT state FROM api_checks b WHERE b.run=a.run ORDER BY rowid DESC LIMIT 1)
            FROM api_checks a GROUP BY run"""):
            yield f'Авито · Monitora #{run} · {state} · успешных проверок {ok}/{total} · последнее UTC+5 {last or "—"}'


if __name__ == '__main__':
    import argparse
    from contextlib import closing
    parser = argparse.ArgumentParser()
    parser.add_argument('--resume', action='store_true', required=True)
    parser.parse_args()
    with closing(desk.connect()) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='api_checks'").fetchone():
            last = db.execute('SELECT run,state FROM api_checks ORDER BY rowid DESC LIMIT 1').fetchone()
            if last and last[1].startswith('HTTP'):
                with db:
                    db.execute('INSERT INTO api_checks VALUES(?,?,?)',
                               (last[0],desk.now().strftime(desk.FMT),'Ожидание запуска'))
                print('Остановка снята. Следующая проверка через 15 минут.')

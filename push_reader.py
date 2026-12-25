"""Standalone offline Windows receiver for sanitized Android signals."""
import argparse
import hashlib
import json
import re
import time
from contextlib import closing
from datetime import datetime, timezone

import desk


def validate(data, clock):
    r = json.loads(data)
    if not isinstance(r,dict) or set(r) != {'ref','amount','sku','city','observed'}:
        raise ValueError
    if r['city'] not in desk.CITIES or not re.fullmatch(r'[\w][\w .-]{0,69}',r['sku']):
        raise ValueError
    if r['ref'] is not None and not re.fullmatch(r'[0-9]{6,18}',r['ref']):
        raise ValueError
    price = r['amount']
    if price is not None and (type(price) is not int or not 0 < price < 10**11):
        raise ValueError
    stamp = datetime.fromisoformat(r['observed'])
    if stamp.tzinfo is None:
        raise ValueError
    local = stamp.astimezone(desk.TZ).replace(tzinfo=None,second=0,microsecond=0)
    if local > clock:
        raise ValueError
    return r, stamp.astimezone(timezone.utc).isoformat(), local.strftime(desk.FMT)


def scan(root, db, clock):
    folder = root/'private'/'push'
    if folder.is_symlink() or folder.parent.is_symlink():
        raise OSError
    folder.mkdir(parents=True,exist_ok=True)
    db.executescript("""
        CREATE TABLE IF NOT EXISTS push_events(
            digest TEXT PRIMARY KEY, ref TEXT, amount INTEGER, sku TEXT, city TEXT,
            observed_utc TEXT, available_utc TEXT);
        CREATE TABLE IF NOT EXISTS candidates(source TEXT,ref TEXT,sku TEXT,city TEXT,
            observed TEXT,amount INTEGER,received TEXT,UNIQUE(source,ref,sku,city,observed,amount));
    """)
    errors = 0
    for file in folder.glob('*.json'):
        if not re.fullmatch('[a-f0-9]{64}',file.stem):
            continue
        if db.execute('SELECT 1 FROM push_events WHERE digest=?',(file.stem,)).fetchone():
            continue
        try:
            if file.is_symlink() or not file.is_file():
                raise ValueError
            with file.open('rb') as stream:
                data = stream.read(4097)
            if len(data)>4096 or hashlib.sha256(data).hexdigest()!=file.stem:
                raise ValueError
            r,utc,local = validate(data,clock)
        except (OSError, ValueError, TypeError, OverflowError, RecursionError):
            errors += 1
            continue
        available = clock.replace(tzinfo=desk.TZ).astimezone(timezone.utc).isoformat()
        with db:
            db.execute('INSERT OR IGNORE INTO push_events VALUES(?,?,?,?,?,?,?)',
                       (file.stem,r['ref'],r['amount'],r['sku'],r['city'],utc,available))
            if r['ref'] and r['amount']:
                db.execute('INSERT OR IGNORE INTO candidates VALUES(?,?,?,?,?,?,?)',
                           ('avito-push',r['ref'],r['sku'],r['city'],local,r['amount'],clock.strftime(desk.FMT)))
    return errors


def status(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='push_events'").fetchone():
        total,full,last = db.execute("""SELECT count(*),count(*) FILTER(WHERE ref IS NOT NULL AND amount IS NOT NULL),
            max(available_utc) FROM push_events""").fetchone()
        yield f'Авито Android · сигналов {total} · с ID и ценой {full} · получено UTC {last or "—"}'
        for sku,city,stamp,amount in db.execute("""SELECT sku,city,observed_utc,amount FROM push_events
                WHERE ref IS NULL OR amount IS NULL ORDER BY observed_utc DESC LIMIT 5"""):
            price = 'без цены' if amount is None else f'{amount/100:.2f} ₽'
            yield f'Вне расчёта · {sku} · {city} · {price} · {stamp}'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--watch',action='store_true')
    args = parser.parse_args()
    try:
        while True:
            with closing(desk.connect()) as db:
                errors = scan(desk.ROOT,db,desk.now())
                print(next(status(db)), 'Ошибок:',errors,flush=True)
            if not args.watch:
                raise SystemExit(int(bool(errors)))
            time.sleep(30)
    except KeyboardInterrupt:
        pass

"""Offline inbox adapters. No remote requests or checkout verification."""
import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone

import desk

LIMIT = 8 * 1024 * 1024
HEADERS = ['Канал', 'Файлов OK/всего', 'Добавлено', 'Последний успех UTC+5', 'Последний результат']


@dataclass(frozen=True)
class SourceAdapter:
    name: str
    kind: str
    identity: str

    def parse(self, data, ext):
        text = data.decode('utf-8-sig')
        fields = [self.identity, 'sku', 'city', 'observed_at', 'price_rub']
        if ext == '.csv':
            reader = csv.DictReader(io.StringIO(text), delimiter=';', strict=True)
            if reader.fieldnames != fields:
                raise ValueError
            rows = list(reader)
        else:
            rows = json.loads(text)
        if not isinstance(rows, list) or not 1 <= len(rows) <= 5000:
            raise ValueError
        result = []
        for r in rows:
            if not isinstance(r, dict) or set(r) != set(fields):
                raise ValueError
            if any(type(x) not in (str, int) for x in r.values()):
                raise ValueError
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::00)?(?:Z|[+-]\d{2}:\d{2})', str(r['observed_at'])):
                raise ValueError
            stamp = datetime.fromisoformat(str(r['observed_at']))
            if stamp.tzinfo is None or stamp.second or stamp.microsecond:
                raise ValueError
            ref = str(r[self.identity])
            if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,59}', ref):
                raise ValueError
            result.append(dict(kind=self.kind, ref=ref, city=r['city'], sku=r['sku'],
                               observed=stamp.astimezone(desk.TZ).strftime(desk.FMT),
                               rub=r['price_rub']))
        return result


ADAPTERS = (SourceAdapter('pepper', 'signal', 'deal_id'),
            SourceAdapter('avito', 'ad', 'ad_id'))


def status(db):
    ready = db.execute("SELECT 1 FROM sqlite_master WHERE name='intake'").fetchone()
    for source in ADAPTERS:
        ok, total, added, last, state = 0, 0, 0, None, 'Нет файлов'
        if ready:
            ok, total, added, last = db.execute("""
                SELECT count(*) FILTER(WHERE state='OK'), count(*), coalesce(sum(added),0),
                       max(received_utc) FILTER(WHERE state='OK') FROM intake WHERE source=?
            """, (source.name,)).fetchone()
            if total:
                state = db.execute('SELECT state FROM intake WHERE source=? ORDER BY rowid DESC LIMIT 1',
                                   (source.name,)).fetchone()[0]
        local = datetime.fromisoformat(last).astimezone(desk.TZ).strftime(desk.FMT) if last else '—'
        yield [source.name, f'{ok}/{total}', added, local, state]


def scan(root=desk.ROOT, clock=None):
    clock = clock or desk.now()
    received = clock.replace(tzinfo=desk.TZ).astimezone(timezone.utc).isoformat()
    errors = 0
    with closing(desk.connect(root)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS intake(
            source TEXT, digest TEXT, received_utc TEXT, state TEXT, added INTEGER,
            PRIMARY KEY(source,digest))""")
        db.execute("""CREATE VIEW IF NOT EXISTS source_events_utc AS
            SELECT kind,sku,city,ref,amount,
            strftime('%Y-%m-%dT%H:%M:00Z',observed,'-5 hours') AS observed_at,
            strftime('%Y-%m-%dT%H:%M:00Z',received,'-5 hours') AS available_at
            FROM observations WHERE kind IN ('signal','ad')""")
        for adapter in ADAPTERS:
            folder = root / 'private' / adapter.name
            try:
                if folder.parent.is_symlink() or folder.is_symlink():
                    raise OSError
                folder.mkdir(parents=True, exist_ok=True)
                files = sorted(folder.iterdir())
            except OSError:
                print(adapter.name, 'Папка недоступна')
                errors += 1
                continue
            for path in files:
                ext = path.suffix.lower()
                if ext not in ('.csv', '.json'):
                    continue
                try:
                    if path.is_symlink() or not path.is_file():
                        raise OSError
                    with path.open('rb') as stream:
                        data = stream.read(LIMIT + 1)
                    if len(data) > LIMIT:
                        raise OSError
                except OSError:
                    print(adapter.name, 'Файл недоступен или больше 8 МиБ')
                    errors += 1
                    continue
                digest = hashlib.sha256(ext.encode() + data).hexdigest()
                key = (adapter.name, digest)
                with db:
                    db.execute('BEGIN IMMEDIATE')
                    prior = db.execute('SELECT state FROM intake WHERE source=? AND digest=?', key).fetchone()
                    if prior:
                        if prior[0] != 'OK':
                            errors += 1
                            print(adapter.name, digest[:12], prior[0])
                        continue
                    db.execute('SAVEPOINT batch')
                    try:
                        rows = adapter.parse(data, ext)
                        added = desk.insert_rows(db, rows, clock)
                        state = 'OK'
                    except (ValueError, OverflowError, csv.Error, RecursionError):
                        db.execute('ROLLBACK TO batch')
                        state, added = 'Ошибка формата или конфликт', 0
                        errors += 1
                    db.execute('RELEASE batch')
                    db.execute('INSERT INTO intake VALUES(?,?,?,?,?)', (*key, received, state, added))
                    print(adapter.name, digest[:12], state, added)
        import alerts
        errors += alerts.scan(root, db, clock)
        import monitora
        errors += monitora.scan(root, db, clock)
    return errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--watch', type=int, metavar='SECONDS')
    args = parser.parse_args()
    if args.watch is not None and args.watch < 10:
        parser.error('Минимальный интервал 10 секунд')
    while True:
        try:
            errors = scan()
        except sqlite3.Error:
            print('База недоступна. Проверьте блокировки и свободное место.')
            errors = 1
        if not args.watch:
            return int(bool(errors))
        time.sleep(args.watch)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass

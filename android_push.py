"""Optional Android side. Uses only Python stdlib and local Termux:API."""
import argparse
import hashlib
import json
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

PRICE = re.compile(r'(?<![\d.,])(\d{1,3}(?:[ \xa0\u202f]\d{3})+|\d{1,9})(?:[.,](\d{2}))?\s*(?:₽|руб\b|рублей\b|р\.)', re.I)
LINK = re.compile(r'https://(?:www\.|m\.)?avito\.ru/[^\s?#]*?_(\d{6,18})(?=[/?#\s]|$)', re.I)


def extract(n, rules):
    if n.get('packageName') != 'com.avito.android':
        return None
    text = ' '.join(str(v or '') for v in [n.get('title'), n.get('content'), *(n.get('lines') or [])])
    matches = [r for r in rules if re.search(r'(?<!\w)' + re.escape(r['keyword']) + r'(?!\w)',text,re.I)]
    if len(matches) != 1:
        return None
    rule = matches[0]
    stamp = datetime.strptime(n['when'], '%Y-%m-%d %H:%M:%S').astimezone(timezone.utc)
    ids = set(LINK.findall(text))
    prices = {int(''.join(a.split()))*100 + int(b or 0) for a,b in PRICE.findall(text)}
    if len(ids)>1 or len(prices)>1:
        return None
    return dict(observed=stamp.isoformat(), sku=rule['sku'].upper(), city=rule['city'],
                ref=next(iter(ids),None), amount=next(iter(prices),None))


def export(notifications, rules, folder):
    added = 0
    for n in notifications:
        try:
            row = extract(n, rules)
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
            continue
        if row is None:
            continue
        payload = json.dumps(row,sort_keys=True,ensure_ascii=False).encode()
        target = folder/(hashlib.sha256(payload).hexdigest()+'.json')
        if not target.exists():
            temp = target.with_suffix('.part')
            temp.write_bytes(payload)
            temp.replace(target)
            added += 1
    return added


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--watch',action='store_true')
    args = parser.parse_args()
    cfg = json.loads(Path('push.local.json').read_text('utf-8-sig'))
    if cfg['enabled'] is not True:
        raise SystemExit('Канал выключен')
    folder = Path(cfg['folder']).expanduser()
    folder.mkdir(parents=True,exist_ok=True)
    rules = cfg['rules']
    if not rules or any(not r['keyword'].strip() or r['city'] not in ('Тюмень','Новый Уренгой')
                        or not re.fullmatch(r'[\w][\w .-]{0,69}',r['sku']) for r in rules):
        raise SystemExit('Проверьте правила')
    while True:
        try:
            data = subprocess.check_output(['termux-notification-list'],timeout=15,stderr=subprocess.DEVNULL)
            notifications = json.loads(data)
            if not isinstance(notifications,list):
                raise ValueError
            print('Новых сигналов:',export(notifications,rules,folder),flush=True)
            del data, notifications
        except (OSError,ValueError,subprocess.SubprocessError):
            print('Проверьте доступ Termux:API к уведомлениям и папке')
            if not args.watch:
                return 1
        if not args.watch:
            return 0
        time.sleep(30)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass

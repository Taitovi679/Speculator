"""One bounded Edge diagnostic. No account, external scripts, redirects or retries."""
import argparse
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from browser_check import TERMS, classify, offline

ROOT = Path(__file__).resolve().parent
REPORT = ROOT/'private'/'edge-check'
CONFIG = ROOT/'edge.local.json'


def target(config):
    if config.get('enabled') is not True:
        return TERMS, 0
    if config.get('free_automated_access_confirmed') is not True or not config['permission_basis'].strip():
        raise ValueError
    url = config['search_url']
    parsed = urlsplit(url)
    if (not url.startswith('https://www.avito.ru/') or parsed.netloc != 'www.avito.ru'
            or not re.fullmatch(r'/(tyumen|novyy_urengoy)(/[a-z0-9_-]+)*/?', parsed.path)
            or parsed.fragment or not url.isascii() or re.search(r'[\s\\]',url)):
        raise ValueError
    seconds = config['interval_seconds']
    if type(seconds) is not int or seconds < 86400:
        raise ValueError
    return url, seconds


def extract(page):
    # Only public card identifiers and integer RUB prices, never names or links.
    values = page.locator('[data-marker="item"][data-item-id]').evaluate_all("""cards =>
      cards.map(c => [c.getAttribute('data-item-id'),
        c.querySelector('[itemprop="price"]')?.getAttribute('content'),
        c.querySelector('[itemprop="priceCurrency"]')?.getAttribute('content')])""")
    result = {}
    for ref,price,currency in values:
        if currency != 'RUB' or not re.fullmatch('[0-9]{6,18}',ref or ''):
            continue
        if not re.fullmatch(r'[1-9][0-9]{0,8}(?:\.00?)?',price or ''):
            continue
        amount = int(price.split('.')[0])*100
        if result.setdefault(ref, amount) != amount:
            raise ValueError
    return result


def compare(first, second):
    common = first.keys() & second.keys()
    return len(common), sum(first[k]!=second[k] for k in common)


def one_get(browser, url):
    with browser.new_context(java_script_enabled=False,service_workers='block',accept_downloads=False) as ctx:
        page = ctx.new_page()
        sent = False
        def gate(route):
            nonlocal sent
            req = route.request
            if (not sent and req.url == url and req.method == 'GET'
                    and req.is_navigation_request() and req.frame == page.main_frame):
                sent = True
                response = route.fetch(max_redirects=0,max_retries=0,timeout=20000)
                if response.status != 200:
                    route.fulfill(status=response.status,body='blocked',content_type='text/plain')
                else:
                    route.fulfill(response=response)
            else:
                route.abort()
        ctx.route('**/*',gate)
        response = page.goto(url,wait_until='domcontentloaded',timeout=25000)
        if not response:
            raise ValueError
        status = response.status
        text = page.locator('body').inner_text(timeout=3000) if status == 200 else ''
        state = classify(status,text)
        if url == TERMS or status != 200 or state.startswith('STOP'):
            return status,state,{}
        if re.search(r'войдите в профиль|подтвердите вход|необходима авторизация',text,re.I):
            return status,'STOP_LOGIN',{}
        return status,'SEARCH',extract(page)


def probe(browser, folder, config, log, fetch=one_get, sleep=time.sleep):
    url, interval = target(config)
    lock = folder/'stopped'
    try:
        with lock.open('x') as out:
            out.write('Do not retry until access has been reviewed.')
    except FileExistsError:
        log('Сетевые запросы остановлены после предыдущей проверки. См. инструкцию.')
        return 2
    for i in range(2):
        status,state,rows = fetch(browser,url)
        log(f'HTTP {status} · {state}')
        if url == TERMS:
            log('Проверены только условия. Реальных снимков 0. Разрешение на сбор не установлено.')
            return 2
        if state != 'SEARCH' or not rows:
            log('Нет пригодного снимка. Повторные запросы отключены.')
            return 2
        stamp = datetime.now(timezone.utc)
        record = {'received_utc':stamp.isoformat(),'prices_kopecks':rows}
        (folder/f"snapshot-{stamp:%Y%m%dT%H%M%S%f}-{i+1}.json").write_text(json.dumps(record),'utf8')
        log(f'Снимок {i+1} · ID с ценой {len(rows)}')
        if i == 0:
            first = rows
            log(f'Следующий запрос через {interval} с. Оставьте окно открытым.')
            sleep(interval)
        else:
            count,changes = compare(first,rows)
            log(f'Общих ID {count}, изменений цены {changes}. Отсутствие в выдаче не доказывает снятие.')
            if not count:
                return 2
    lock.unlink()
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--offline',action='store_true')
    args = parser.parse_args()
    REPORT.mkdir(parents=True,exist_ok=True)
    report = REPORT/f"report-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%f}.txt"
    print('Отчёт:',report)
    def log(message):
        print(message,flush=True)
        with report.open('a',encoding='utf8') as file:
            print(datetime.now(timezone.utc).isoformat(),message,file=file)
    stage = 'Запуск Edge'
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge')
            try:
                log('Microsoft Edge '+browser.version)
                stage = 'Локальная проверка'
                offline(browser)
                log('Локальный тест пройден. Два учебных снимка, изменение −200 ₽.')
                if args.offline:
                    log('Автономный режим. Запросов к Авито нет.')
                    return 0
                stage = 'Проверка edge.local.json'
                cfg = json.loads(CONFIG.read_text('utf-8-sig')) if CONFIG.exists() else {}
                target(cfg)
                stage = 'Проверка доступа или чтение страницы'
                return probe(browser, REPORT, cfg, log)
            finally:
                browser.close()
    except (Exception, KeyboardInterrupt) as exc:
        log(f'{stage} · остановка ({type(exc).__name__}). Результат не подтверждён.')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

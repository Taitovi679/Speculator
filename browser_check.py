"""Windows Edge readiness check. No access to listings, no persistent profile."""
import argparse
import re
from contextlib import closing
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

import desk

TERMS = 'https://www.avito.ru/legal/rules/terms-of-use'


def classify(status, text):
    if status in (403, 429):
        return 'STOP_HTTP'
    if status != 200:
        return 'NO_TERMS'
    if re.search(r'доступ ограничен|пройдите проверку|подтвердите, что вы|проверка браузера|captcha|access denied', text, re.I):
        return 'STOP_CHALLENGE'
    if not re.search(r'условия использования авито|пользовательское соглашение', text, re.I):
        return 'UNVERIFIED_PAGE'
    return 'REVIEW_REQUIRED'


def terms(browser):
    from playwright.sync_api import Error
    with browser.new_context(service_workers='block', accept_downloads=False) as ctx:
        page = ctx.new_page()
        sent = False

        def gate(route):
            nonlocal sent
            req = route.request
            if not sent and req.url == TERMS and req.method == 'GET' and req.resource_type == 'document':
                sent = True
                route.continue_()
            else:
                route.abort()

        ctx.route('**/*', gate)
        try:
            response = page.goto(TERMS, wait_until='domcontentloaded', timeout=20000)
            code = response.status if response else 0
            text = page.locator('body').inner_text(timeout=3000) if code == 200 else ''
        except Error as error:
            reason = re.search(r'net::ERR_[A-Z_]+',str(error))
            print('TERMS: STOP_NETWORK',reason[0] if reason else 'navigation failed')
            return
        state = classify(code,text)
        print('TERMS:',code,state)
        if state == 'REVIEW_REQUIRED':
            for line in text.splitlines():
                if re.search(r'автоматизир|автоматическ|парсинг|скрейпинг|программных средств',line,re.I):
                    print('Policy excerpt:',line[:500])


def offline(browser):
    with TemporaryDirectory() as tmp, browser.new_context(service_workers='block') as ctx:
        root = Path(tmp)
        with desk.serve(root,0) as server:
            url = f'http://127.0.0.1:{server.server_port}/'
            ctx.route('**/*',lambda route: route.continue_() if route.request.url == url else route.abort())
            thread = Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                page = ctx.new_page()
                now = desk.now()
                def add(days, price):
                    stamp = (now-timedelta(days=days)).strftime(desk.FMT)
                    item = dict(kind='ad',sku='DEMO',city='Тюмень',ref='12345678',observed=stamp,rub=price)
                    with closing(desk.connect(root)) as db:
                        desk.ingest(db,[item],now)
                add(1,3000)
                page.goto(url)
                assert 'Нужен новый снимок' in page.locator('body').inner_text()
                page.reload()
                assert 'Наблюдались в разные дни: 0' in page.locator('body').inner_text()
                add(0,2800)
                page.reload()
                row = page.locator('tr').filter(has_text='Два дня подряд').inner_text()
                assert '12345678' in row and '-200.00' in row
                print('OFFLINE: same ID, two dates, price delta -200 RUB; reload ignored')
            finally:
                server.shutdown()
                thread.join()


if __name__ == '__main__':
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser()
    parser.add_argument('--terms-only', action='store_true')
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge')
        try:
            print('Edge',browser.version)
            if args.terms_only:
                terms(browser)
            else:
                offline(browser)
        finally:
            browser.close()

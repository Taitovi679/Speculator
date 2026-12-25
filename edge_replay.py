"""Replay a local public Pepper HTML snapshot in Edge. No site requests or production DB."""
from pathlib import Path
from contextlib import closing
import shutil
import tempfile
import threading
import sys
import re
import desk
import bridge
from playwright.sync_api import sync_playwright, expect


def run(edge, html, archives=()):
    ext=desk.ROOT/'edge-inspect'
    with tempfile.TemporaryDirectory() as td, sync_playwright() as pw:
        root=Path(td)
        shutil.copy(desk.ROOT/'config.json',root)
        with desk.serve(root) as server, closing(desk.connect(root)) as db:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                ctx=pw.chromium.launch_persistent_context(str(root/'browser'),executable_path=edge,
                    headless=True,ignore_default_args=['--disable-extensions'],
                    args=[f'--load-extension={ext}',f'--disable-extensions-except={ext}'])
                try:
                    worker=next((w for w in ctx.service_workers if w.url.endswith('/worker.js')),None)
                    if not worker:
                        worker=ctx.wait_for_event('serviceworker',timeout=6000)
                    popup=ctx.new_page()
                    popup.set_default_timeout(7000)
                    popup.goto(worker.url.replace('worker.js','popup.html'))
                    popup.click('summary')
                    popup.fill('#pair',bridge.key(root))
                    popup.select_option('#market','Тюмень')
                    popup.click('#connect')
                    expect(popup.locator('#sync')).to_contain_text('подключена')
                    page=ctx.new_page()
                    def route(r):
                        if r.request.url=='https://www.pepper.ru/':
                            r.fulfill(body=html.read_bytes(),headers={'Content-Type':'text/html;charset=utf-8',
                                'Content-Security-Policy':"default-src 'none'; style-src https://cdnyc0.pepper.ru 'unsafe-inline'"})
                        elif re.fullmatch(r'https://cdnyc0\.pepper\.ru/[\w/-]+\.css',r.request.url):
                            css=html.with_name(r.request.url.split('/')[-1])
                            if css.is_file():
                                return r.fulfill(path=css)
                            r.abort()
                        else:
                            r.abort()
                    page.route('**/*',route)
                    page.goto('https://www.pepper.ru/')
                    print('Articles:',page.locator('article').count())
                    expect(popup.locator('#sync')).to_contain_text(re.compile('добавлено [1-9]'))
                    print('Saved:',db.execute('SELECT count(*) FROM pepper_inbox').fetchone()[0])
                    print('Signals:',db.execute('SELECT count(*) FROM observations').fetchone()[0])
                    print(popup.locator('#pepperReport').inner_text())
                    if archives:
                        import edge_import
                        import pepper_match
                        for path in archives:
                            edge_import.load_file(db,Path(path))
                        source=pepper_match.index(db,desk.datetime.now(desk.TZ).replace(tzinfo=None),root)
                        print('Avito city/ID pairs:',len(source[1]))
                        print('Accepted prices:',[r[8] for r in desk.diagnostic(db,desk.now(),source)[1]])
                    page.reload()
                    expect(popup.locator('#sync')).to_contain_text('добавлено 0')
                    print('Duplicate replay OK')
                finally:
                    ctx.close()
            finally:
                server.shutdown()


if __name__=='__main__':
    run(sys.argv[1],Path(sys.argv[2]),sys.argv[3:])

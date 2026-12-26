"""Visible Edge, intercepted synthetic documents only. No external traffic."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).parent / 'edge-inspect'


def test_window(browser):
    from bridge_browser_test import test_bridge
    test_bridge(browser)
    context = browser.new_context(service_workers='block',locale='ru-RU')
    def fixture(route):
        # Every request is fulfilled in memory or aborted, including the mock origin.
        name = route.request.url.split('/')[-1]
        if name in ('popup.html','popup.js','inspect.js','history.js','matching.js','rules.js','models.js'):
            route.fulfill(path=ROOT/name)
        else:
            route.abort()
    context.route('**/*',fixture)
    page = context.new_page()
    page.add_init_script("""(() => {
        window.chrome.tabs = {query: async () => [{url:'https://www.avito.ru/tyumen',id:1}]};
        window.chrome.scripting = {executeScript: async ({func}) => {
          const [t,pairs] = JSON.parse(decodeURIComponent(location.hash.slice(1)));
          if (!document.querySelector('article')) {
            for (const [id,p,description] of pairs) {
              const item = document.createElement('article');
              item.dataset.marker = 'item';
              item.dataset.itemId = id;
              item.innerHTML = '<meta itemprop="price" content="'+p+'"><meta itemprop="priceCurrency" content="RUB">';
              if (description) item.insertAdjacentHTML('beforeend',description);
            document.body.append(item);
            }
          }
          return [{result:{...func(),documentTime:t}}];
        }};
    })()""")
    def open_popup(t, pairs):
        from urllib.parse import quote
        import json
        page.goto('about:blank')
        page.goto('https://www.avito.ru/tyumen/popup.html#'+quote(json.dumps([t,pairs])))
        page.wait_for_function("document.querySelector('#info').textContent.includes('Карточек')")
        page.evaluate('refresh()')
    open_popup(100,[['123456',12],['123456',12],['234567',10],['234567',11],['',12]])
    assert page.evaluate('inspectCards().pairs') == 1
    assert page.evaluate("modelKey({title:'R7 5700Х',attrs:{}}).model")=='ryzen75700x'
    assert page.evaluate("modelKey({title:'ПК Ryzen 7 5700X',attrs:{}})") is None
    assert page.evaluate("modelKey({title:'Core i5-12400F LGA1700',attrs:{}}).model")=='i512400f'
    assert page.evaluate('inspectCards().conflicts') == 1
    page.fill('#code','SSD')
    page.click('#save',timeout=4000)
    page.wait_for_function("items.length===1")
    assert page.is_disabled('#save')
    open_popup(100,[['123456',12]])
    assert page.is_disabled('#save')
    open_popup(200,[['123456','10.25'],['345678',55]])
    page.click('#save',timeout=4000)
    page.wait_for_function("items.length===2")
    assert '-1,75' in page.inner_text('#rows')
    page.click('#rows tr:first-child')
    assert '123456' in page.inner_text('#details')
    open_popup(300,[['345678',60]])
    page.click('#save',timeout=4000)
    page.wait_for_function("items.length===3")
    assert 'Вне выборки' in page.inner_text('#rows')
    open_popup(400,[['123456',15]])
    page.click('#save',timeout=4000)
    page.wait_for_function("items.length===4")
    assert '↩' in page.inner_text('#rows') and '+4,75' in page.inner_text('#rows')
    assert page.evaluate("snapshots('Новый Уренгой','SSD')") == []
    page.select_option('#history','0')
    assert 'Новый' in page.inner_text('#rows')
    assert '345678' not in page.inner_text('#rows')
    with page.expect_download(timeout=4000) as export:
        page.click('#export')
    import json
    data = json.loads(export.value.path().read_text('utf8'))
    assert len(data['snapshots']) == 4 and data['snapshots'][1]['entries'][0] == ['123456',1025]
    assert 'avito.ru' not in str(data)
    spec = ('<li>Бренд: Samsung</li><li>Модель: EVO</li><li>Объём: 1 ТБ</li>'
            '<li>Состояние: Новый</li><li>Комплект: коробка</li><li>Артикул: S1</li>')
    open_popup(500,[['456780',99,'<h3>Samsung EVO 1 TB</h3>'+spec],
                    ['456781',88,'<h3>SSD 512 ГБ</h3>'],
                    ['456782',77,'<h3>SSD 1 ТБ</h3>'],
                    ['456783',66,'<h3>SSD user@example.org</h3>']])
    page.click('summary:has-text("Эталон товара")')
    for key,value in dict(brand='Samsung',sku='S1',model='EVO',variant='1 TB',
                          condition='Новый',kit='коробка').items():
        page.fill('#ref-'+key,value)
    page.click('#save',timeout=4000)
    page.wait_for_function('items.length===5')
    for key,count in [('auto_ok',1),('rejected',1),('review',2)]:
        page.select_option('#filter',key)
        assert page.locator('#rows tr').filter(has_not_text='Вне выборки').count()==count, page.inner_text('#rows')
    with page.expect_download(timeout=4000) as export:
        page.click('#export')
    raw = export.value.path().read_text('utf8')
    assert 'user@example.org' not in raw
    import tempfile
    from contextlib import closing
    from datetime import datetime,timezone
    import desk,edge_import
    with tempfile.TemporaryDirectory() as tmp, closing(desk.connect(Path(tmp))) as db:
        assert edge_import.ingest(db,json.loads(raw),datetime.now(timezone.utc)) == (9,1)
        assert edge_import.ingest(db,json.loads(raw),datetime.now(timezone.utc)) == (0,0)
        assert db.execute('SELECT sku FROM observations').fetchone()[0]=='S1'
    open_popup(600,[[str(670001+i),p,'<h3>Kingston NV3 1 TB</h3>'] for i,p in enumerate([99,101,110])])
    page.fill('#code','SSD 1 TB')
    page.wait_for_function("!document.querySelector('#save').disabled")
    page.click('summary:has-text("Эталон товара")')
    page.click('#suggest')
    assert page.input_value('#ref-variant')=='1tb'
    page.click('#save')
    page.wait_for_function("items.length===1 && !busy")
    assert 'KINGSTON NV3 1TB' in page.text_content('#models')
    assert 'P50 101' in page.text_content('#models')
    page.click('summary:has-text("Объединить")')
    page.select_option('#join','SSD')
    page.click('#merge')
    page.wait_for_function('items.length===6')
    assert page.evaluate('new Set(items.map(x=>x.code)).size')==2
    page.select_option('#join','')
    page.click('#merge')
    page.wait_for_function('items.length===1')
    assert page.evaluate("snapshots('Тюмень','SSD').then(s=>s.length)") == 5
    page.locator('h1').evaluate("el => el.textContent='Доступ ограничен'")
    assert page.evaluate('inspectCards()') == {'stop':True}
    context.close()
    print('Edge: six snapshots, models, merged view, SQLite, duplicate, conflict, return, city, history, export and stop OK')


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge',headless=False)
        try:
            print('Edge',browser.version)
            test_window(browser)
        finally:
            browser.close()

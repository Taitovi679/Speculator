"""Run inside visible Edge on Windows. Local fixtures only."""
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).parent / 'edge-inspect'


def test_window(browser):
    context = browser.new_context(service_workers='block')
    context.route('**/*',lambda route: route.abort())
    page = context.new_page()
    page.set_content('<h1>Учебная выдача</h1><pre id="result"></pre>')
    page.add_script_tag(path=str(ROOT/'inspect.js'))
    page.evaluate("""() => {
        for (const [id,p] of [['123456',12],['123456',12],['234567',10],['234567',11],['',12]]) {
          const item = document.createElement('article');
          item.dataset.marker = 'item';
          item.dataset.itemId = id;
          item.innerHTML = '<meta itemprop="price" content="'+p+'"><meta itemprop="priceCurrency" content="RUB">';
          document.body.append(item);
        }
    }""")
    assert page.evaluate('inspectCards()') == dict(cards=5,ids=4,prices=5,pairs=1,conflicts=1)
    # Stub only the extension API. No navigation to this address.
    page.evaluate("""() => {
        window.chrome.tabs = {query: async () => [{url:'https://www.avito.ru/',id:1}]};
        window.chrome.scripting = {executeScript: async ({func}) => [{result:func()}]};
    }""")
    page.add_script_tag(path=str(ROOT/'popup.js'))
    page.wait_for_function("document.querySelector('#result').textContent.includes('Уникальных ID с ценой: 1')")
    assert '123456' not in page.locator('#result').inner_text()
    page.locator('h1').evaluate("el => el.textContent='Доступ ограничен'")
    assert page.evaluate('inspectCards()') == {'stop':True}
    context.close()
    print('Visible browser: rendered fields, duplicate, conflict, privacy, access stop OK')


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge',headless=False)
        try:
            print('Edge',browser.version)
            test_window(browser)
        finally:
            browser.close()

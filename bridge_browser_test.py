"""Simulated extension APIs and rendered Pepper cards, all requests intercepted."""
from pathlib import Path


def test_bridge(browser):
    root=Path(__file__).parent/'edge-inspect'
    ctx=browser.new_context()
    page=ctx.new_page()
    page.on("pageerror",lambda e: print(e))
    received=[]
    def route(req):
        if req.request.url=='http://127.0.0.1:8731/edge':
            received.append(req.request.post_data_json)
            if len(received)==1:
                return req.abort()
            return req.fulfill(json={'added':1})
        req.fulfill(content_type='text/html; charset=utf-8',body="""
          <article><h2><a href="/deals/ssd-123456">SSD SNV3S/1000G</a></h2>
          <span class="thread-price">5 299,50 ₽</span></article>
          <article><h2><a href="/deals/a-456789">A</a></h2>
          <span class="thread-price">99 ₽ / 499 ₽</span></article>""")
    page.route('**/*',route)
    page.goto('http://127.0.0.1:8731/test')
    page.evaluate("""() => {
      window.data={key:'fixture',city:'Тюмень'};
      chrome.storage={local:{setAccessLevel:async()=>{},get:async()=>({...data}),
        set:async v=>Object.assign(data,v),remove:async k=>delete data[k]}};
      chrome.alarms={create:()=>{},onAlarm:{addListener:()=>{}}};
      window.sender={frameId:0,url:'https://www.pepper.ru/'};
      window.listen=null;
      chrome.runtime={getURL:x=>'chrome-extension://fixture/'+x,
        onMessage:{addListener:f=>window.listen=f},
        sendMessage:msg=>new Promise(reply=>listen(msg,sender,reply))};
    }""")
    page.locator('a').first.evaluate("(a)=>a.href='https://www.pepper.ru/deals/ssd-123456'")
    for name in ('worker.js','pepper.js'):
        page.add_script_tag(path=root/name)
    page.wait_for_function("data.status?.includes('Ожидание')",timeout=4000)
    page.evaluate('sync()')
    assert len(received)==2 and received[0]==received[1]
    assert received[0]['items']==[dict(id='123456',title='SSD SNV3S/1000G',amount=529950)]
    page.evaluate("""document.querySelector('article').insertAdjacentHTML('afterend',
        '<article><h2><a href="https://pepper.ru/discounts/x-987654">Disk</a></h2><span class="thread-price">500 ₽</span></article>')""")
    page.wait_for_function("seenCount => data.status && Object.keys(data).length===3 && performance.now()>seenCount",
                           arg=page.evaluate('performance.now()')+1300)
    assert received[-1]['items'][0]['id']=='987654'
    page.evaluate("""async()=>{sender.url=chrome.runtime.getURL('popup.html');
      await chrome.runtime.sendMessage({type:'avito',snapshot:{code:'test'}})}""")
    assert received[-1]['schema']=='speculator.edge.v2'
    assert not page.evaluate("Object.keys(data).some(k=>k.startsWith('queue:'))")
    ctx.close()
    print('Pepper, retry and Avito queue OK')

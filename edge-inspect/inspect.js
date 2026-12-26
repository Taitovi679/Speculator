// Self-contained: Edge serializes this function for activeTab.
function inspectCards() {
  if (location.origin !== 'https://www.avito.ru') return {stop:true};
  const region = location.pathname.split('/')[1];
  const title = document.title + ' ' + (document.querySelector('h1')?.textContent || '');
  if (/captcha|проверка браузера|доступ (?:временно )?ограничен|подтвердите, что вы|access denied|войдите в профиль/i.test(title)
      || document.querySelector('iframe[src*="captcha" i], [data-marker*="captcha" i], input[type=password], #captcha')) {
    return {stop:true};
  }
  const cards = document.querySelectorAll('[data-marker="item"]');
  const seen = new Map();
  const products = {};
  const clean = value => {
    const s = (value || '').replace(/\s+/g,' ').trim();
    if (/@|https?:|www\.|t\.me|(?:\d[ ()+.-]*){10}|телефон|ватсап|whatsapp|телеграм|позвон|контакт|адрес|улица/iu.test(s.replace(/\b(?:bx8071512400f|100-?000000926|100-?100000926wof)\b/gi,' '))) return '';
    return s.slice(0,160);
  };
  function product(card) {
    const title = clean(card.querySelector('[data-marker="item-title"],h3,[itemprop="name"]')?.textContent);
    const attrs = {};
    const labels = {'бренд':'brand','производитель':'brand','модель':'model','артикул':'sku',
      'код производителя':'sku','вариант':'variant','объём':'variant','объем':'variant',
      'объем памяти':'variant','объём памяти':'variant','ёмкость':'variant','емкость':'variant',
      'интерфейс':'bus','форм-фактор':'form','состояние':'condition','комплектация':'kit','комплект':'kit'};
    const conflicts = new Set();
    function add(key,value) {
      const v = clean(value);
      if (!v || v.length>70 || !key || conflicts.has(key)) return;
      if (attrs[key] && attrs[key].toLowerCase()!==v.toLowerCase()) {
        delete attrs[key]; conflicts.add(key);
      } else attrs[key]=v;
    }
    for (const [field,key] of [['brand','brand'],['sku','sku'],['model','model']]) {
      const node=card.querySelector('[itemprop="'+field+'"]');
      add(key,node?.getAttribute('content') || node?.textContent);
    }
    for (const node of card.querySelectorAll('[data-marker="item-specific-params"],[data-marker="item-params"],li,dt')) {
      const raw=node.tagName==='DT'?node.textContent+': '+(node.nextElementSibling?.textContent||''):node.textContent;
      for (const part of raw.split(/[;•·\n]/)) {
        const [label,value]=part.split(/:\s*/,2);
        const key=labels[label.trim().toLowerCase()];
        if (typeof key==='string') add(key,value);
      }
    }
    return {title,attrs,conflicts:[...conflicts]};
  }
  let ids = 0, prices = 0;
  for (const card of cards) {
    const id = card.getAttribute('data-item-id');
    const price = card.querySelector('[itemprop="price"]')?.getAttribute('content');
    const unit = card.querySelector('[itemprop="priceCurrency"]')?.getAttribute('content');
    const hasID = /^[0-9]{6,18}$/.test(id || '');
    const hasPrice = unit === 'RUB' && /^[1-9][0-9]{0,8}(?:\.\d{1,2})?$/.test(price || '');
    if (hasID) ids++;
    if (hasPrice) prices++;
    if (hasID && hasPrice) {
      const [rub, fraction = ''] = price.split('.');
      const amount = Number(rub)*100 + Number(fraction.padEnd(2,'0'));
      if (!seen.has(id)) {
        seen.set(id, amount);
        products[id]=product(card);
      }
      else if (seen.get(id) !== amount || JSON.stringify(products[id])!==JSON.stringify(product(card))) {
        seen.set(id,null);
        delete products[id];
      }
    }
  }
  const conflicts = [...seen.values()].filter(x => x === null).length;
  return {cards:cards.length, ids, prices, pairs:seen.size-conflicts, conflicts,
          region, products, query:clean(new URL(location.href).searchParams.get('q')), documentTime:performance.timeOrigin,
          entries:[...seen].filter(([,amount]) => amount !== null)};
}

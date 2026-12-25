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
      if (!seen.has(id)) seen.set(id, amount);
      else if (seen.get(id) !== amount) seen.set(id, null);
    }
  }
  const conflicts = [...seen.values()].filter(x => x === null).length;
  return {cards:cards.length, ids, prices, pairs:seen.size-conflicts, conflicts,
          region, documentTime:performance.timeOrigin,
          entries:[...seen].filter(([,amount]) => amount !== null)};
}

// Read only rendered deal cards. No navigation, refresh, or network API.
function pepperCards() {
  if (/captcha|проверка браузера|доступ ограничен|access denied|войдите в профиль/i.test(document.title)
      || [...document.querySelectorAll('input[type=password]')].some(x=>x.getClientRects().length) || document.querySelector('iframe[src*="captcha" i],#captcha')) return null;
  const found=new Map();
  for (const card of document.querySelectorAll('article,[data-testid="deal-card"],.thread--deal')) {
    if (!card.getClientRects().length || card.matches('.expired,.thread--expired') ||
        /истекла|акция завершена|скидка закончилась/i.test(card.innerText)) continue;
    const link=card.querySelector('.custom-card-title a[href]') || card.querySelector('a.thread-title--list,a[href*="/deals/"],a[href*="/discounts/"]');
    if (!link?.href) continue;
    const url=new URL(link.href);
    const id=url.pathname.match(/^\/(?:deals|discounts)\/(?:[^/]+-)?([0-9]{3,15})\/?$/)?.[1];
    if (!id || (card.dataset.gtmDealId && card.dataset.gtmDealId!==id) || !/^https:\/\/(www\.)?pepper\.ru$/.test(url.origin)) continue;
    const title=(card.querySelector('.custom-card-title,h2,h3,.thread-title,[itemprop=name]')?.innerText ||
      link.innerText || link.title || '').replace(/\s+/g,' ').trim();
    if (!title || title.length>160 || /@|https?:|www\.|t\.me|(?:\d[ ()+.-]*){10}|телефон|ватсап|whatsapp|телеграм|позвон|контакт|адрес|улица/iu.test(title.replace(/\b(?:bx8071512400f|100-?000000926|100-?100000926wof)\b/gi,' '))) continue;
    const prices=new Set();
    for (const node of card.querySelectorAll('.custom-card-title + div > .font-bold.text-primary,.thread-price,[data-testid="deal-price"],[itemprop=price],.deal-price')) {
      if (node.closest('s,del,.line-through') || getComputedStyle(node).textDecorationLine.includes('line-through') || !node.getClientRects().length) continue;
      const match=node.innerText.trim().match(/^(\d{1,3}(?:\s\d{3})+|\d+)(?:[.,](\d{1,2}))?\s*(?:₽|руб\.?|р\.)$/iu);
      prices.add(match?Number(match[1].replace(/\s/g,''))*100+Number((match[2]||'').padEnd(2,'0')):0);
    }
    const [amount]=prices;
    if (prices.size!==1 || !amount || amount>=1e11) continue;
    const old=found.get(id);
    found.set(id,old===null || (old && (old.amount!==amount || old.title!==title))?null:{id,title,amount});
  }
  return [...found.values()].filter(Boolean);
}
async function watchPepper() {
  if (!await chrome.runtime.sendMessage({type:'enabled'})) return;
  const seen=new Map();
  let timer, lastReport;
  const observer=new MutationObserver(()=>{
    timer??=setTimeout(()=>{timer=null;read().catch(()=>observer.disconnect());},800);
  });
  async function read() {
    const cards=pepperCards();
    const count=document.querySelectorAll('article,[data-testid="deal-card"],.thread--deal').length;
    const report=cards ? 'Карточек '+count+' · с ценой '+cards.length : 'Остановка · проверка доступа';
    if (report!==lastReport) {
      lastReport=report;
      await chrome.runtime.sendMessage({type:'report',report});
    }
    if (!cards) return observer.disconnect();
    const rows=cards.filter(x=>seen.get(x.id)!==x.amount);
    for(let i=0;i<rows.length;i+=200) {
      const items=rows.slice(i,i+200);
      items.forEach(x=>seen.set(x.id,x.amount));
      if (!await chrome.runtime.sendMessage({type:'pepper',items})) {
        items.forEach(x=>seen.delete(x.id));
        return;
      }
    }
  }
  observer.observe(document.body,{childList:true,subtree:true,characterData:true});
  await read();
}
watchPepper().catch(()=>{});

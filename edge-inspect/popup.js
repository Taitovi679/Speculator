const el = id => document.getElementById(id);
const regions = new Map([['tyumen','Тюмень'],['novyy_urengoy','Новый Уренгой']]);
const date = value => new Date(value).toLocaleString('ru-RU',{timeZone:'Asia/Yekaterinburg'});
const money = n => n === undefined ? '—' : (n/100).toLocaleString('ru-RU',{maximumFractionDigits:2});
const group = () => [el('city').value,el('code').value.trim().toUpperCase()];
let items=[], preview, busy=false, revision=0;

function reference() {
  return Object.fromEntries(Object.keys(fields).map(k=>[k,el('ref-'+k).value.trim()]));
}
for (const [k,name] of Object.entries(fields)) {
  const label=document.createElement('label');
  label.textContent=name;
  const input=document.createElement('input');
  input.id='ref-'+k;
  input.maxLength=70;
  label.append(input);
  el('profile').append(label);
}

async function readPage() {
  const [tab] = await chrome.tabs.query({active:true,currentWindow:true});
  if (!tab?.url || new URL(tab.url).origin !== 'https://www.avito.ru') return null;
  const [frame] = await chrome.scripting.executeScript({target:{tabId:tab.id},func:inspectCards});
  return frame.result;
}

function render() {
  el('rows').replaceChildren();
  el('stats').textContent = '';
  el('quality').textContent = '';
  el('details').textContent = '';
  el('export').disabled = !items.length;
  if (!items.length) return;
  const index = Number(el('history').value);
  const rated = items.map(s=>{
    const verdicts = new Map(s.entries.map(([id])=>[id,assess(s.products?.[id],s.profile||{})]));
    const entries = s.entries.filter(([id])=>el('filter').value==='all'||verdicts.get(id)[0]===el('filter').value);
    return {...s,entries,verdicts};
  });
  const result = compare(rated,index);
  const counts={auto_ok:0,review:0,rejected:0};
  for (const [status] of rated[index].verdicts.values()) counts[status]++;
  el('quality').textContent='Сопоставимы '+counts.auto_ok+' · Проверить '+counts.review+' · Исключены '+counts.rejected;
  el('stats').textContent = 'Новых '+result.fresh+' · Изменений '+result.changed+
    ' · Вернулось '+result.returned+' · Вне выборки '+result.missing;
  for (const {id,old,price,back} of result.rows) {
    const tr = el('rows').insertRow();
    const source = rated[price===undefined ? index-1 : index];
    const product = source.products?.[id];
    const [status,reason] = source.verdicts.get(id);
    const diff = price-old;
    const label = price===undefined ? 'Вне выборки' : old===undefined ? 'Новый' :
      (diff>0?'+':'')+money(diff);
    for (const text of [id+(back?' ↩':''),money(old),money(price),label]) tr.insertCell().textContent=text;
    const caption=document.createElement('small');
    caption.textContent=(product?.title||'Без названия')+' · '+({auto_ok:'Совпало',review:'Проверить',rejected:'Исключено'})[status];
    tr.firstChild.append(caption);
    tr.lastChild.className = diff>0?'up':diff<0?'down':'';
    tr.onclick = () => {
      const points = [];
      for (const s of rated.slice(0,index+1)) {
        const pair = s.entries.find(([key])=>key===id);
        if (pair) points.push(date(s.observed_at)+'   '+money(pair[1])+' ₽');
      }
      const meta=Object.entries(product?.attrs||{}).map(([k,v])=>fields[k]+' '+v);
      const inferred=Object.values(hints(product?.title||'')).flat();
      el('details').textContent = [reason,meta.join(' · '),inferred.length?'Из названия: '+inferred.join(', '):'','ID '+id,...points].filter(Boolean).join('\n');
    };
  }
  el('details').textContent = 'Нажмите ID для истории. ↩ Сравнение с последней известной ценой.';
}

async function refresh(message='') {
  const rev = ++revision;
  const [city,code] = group();
  el('message').textContent = message;
  el('save').disabled = true;
  items=[];
  for (const k of Object.keys(fields)) el('ref-'+k).value='';
  el('history').replaceChildren(new Option('Нет снимков',''));
  render();
  if (!city || !/^[\p{L}\p{N}][\p{L}\p{N} ._-]{0,47}$/u.test(code)) return;
  try {
    const data = await snapshots(city,code);
    if (rev!==revision) return;
    items=data;
    for (const k of Object.keys(fields)) el('ref-'+k).value=items.at(-1)?.profile?.[k]||'';
    if (items.length) {
      el('history').replaceChildren(...items.map((s,i)=>new Option(date(s.observed_at)+' · '+s.entries.length+' ID',String(i))).reverse());
    }
    render();
    const same = items.some(s=>s.documentTime===preview?.documentTime);
    if (same && !message) el('message').textContent='Эта загрузка страницы уже сохранена.';
    el('save').disabled = busy || same || !preview?.pairs || regions.get(preview.region)!==city;
  } catch {
    el('message').textContent='Локальное хранилище недоступно.';
  }
}

el('save').onclick = async () => {
  if (busy) return;
  busy=true;
  const [city,code]=group();
  for (const key of ['city','code','save']) el(key).disabled=true;
  let message;
  try {
    const page = await readPage();
    if (!page?.pairs || page.documentTime!==preview.documentTime || regions.get(page.region)!==city) {
      preview=null;
      message='Страница изменилась или недоступна. Снимок не записан.';
    } else {
      const profile=reference();
      if (Object.values(profile).some(v=>/@|https?:|(?:\d[ ()+.-]*){10}/i.test(v))) {
        message='Уберите контактные данные из эталона.';
        return;
      }
      for (const product of Object.values(page.products)) product.hints=hints(product.title);
      const stamp=new Date().toISOString();
      await snapshots(city,code,{city,code,observed_at:stamp,available_at:stamp,
        documentTime:page.documentTime,entries:page.entries,products:page.products,profile});
      localStorage.setItem('last:'+city,code);
      message='Сохранено ID: '+page.pairs+'.';
    }
  } catch (error) {
    message=error.name==='ConstraintError'?'Снимок уже существует.':'Запись не выполнена. Проверьте доступ и свободное место.';
  } finally {
    busy=false;
    el('city').disabled=el('code').disabled=false;
    await refresh(message);
  }
};
el('export').onclick=()=>{
  const text=JSON.stringify({schema:'speculator.edge.v2',currency:'RUB',unit:'kopecks',snapshots:items},null,2);
  const link=document.createElement('a');
  link.href=URL.createObjectURL(new Blob([text],{type:'application/json'}));
  link.download='speculator-edge-'+Date.now()+'.json';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
el('history').onchange=render;
el('filter').onchange=render;
el('code').oninput=()=>refresh();
el('city').onchange=()=>refresh();
(async()=>{
  try {preview=await readPage();} catch {preview=null;}
  const city=regions.get(preview?.region);
  if (city) {
    el('city').value=city;
    el('code').value=localStorage.getItem('last:'+city) || '';
  }
  el('info').textContent = !preview?'Откройте выдачу www.avito.ru.':preview.stop?'Остановка. Проверка доступа или вход.':
    'Карточек '+preview.cards+' · ID '+preview.ids+' · Цен '+preview.prices+' · Пар '+preview.pairs+' · Конфликтов '+preview.conflicts+
    (city?'':' · Город не распознан, запись отключена.');
  await refresh();
})();

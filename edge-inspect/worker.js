// Only the extension worker talks to the paired loopback listener.
const store=chrome.storage.local;
const ready=store.setAccessLevel({accessLevel:'TRUSTED_CONTEXTS'});
const endpoint='http://127.0.0.1:8731/edge';
let chain=Promise.resolve();
async function flush(check=false) {
  const data=await store.get(null);
  if (!data.key) return;
  const keys=Object.keys(data).filter(k=>k.startsWith('queue:')).sort();
  if (check) keys.unshift('check');
  let total=0, failed=0;
  for (const id of keys) {
    try {
      const response=await fetch(endpoint,{method:'POST',credentials:'omit',redirect:'error',
        signal:AbortSignal.timeout(6000),headers:{'Content-Type':'application/json','X-Speculator':data.key},
        body:JSON.stringify(id==='check'?{schema:'check.local.v1'}:data[id])});
      if (response.status===403) {
        await store.set({status:'Проверьте ключ подключения.'});
        return;
      }
      if ([400,413].includes(response.status)) {
        failed++;
        continue;
      }
      if (!response.ok) throw Error();
      const result=await response.json();
      if (!Number.isInteger(result.added)) throw Error();
      if (id==='check') continue;
      total+=result.added;
      await store.remove(id);
    } catch {
      await store.set({status:'Ожидание SOURCES.bat. Очередь сохранена.'});
      return;
    }
  }
  if (keys.length) await store.set({status:'SQLite подключена · добавлено '+total+
    (failed?' · отклонено пакетов '+failed:'')+' · '+new Date().toLocaleTimeString()});
}
function sync(check=false) {
  chain=chain.catch(()=>{}).then(()=>flush(check));
  return chain;
}
async function handle(msg,sender) {
  await ready;
  const popup=sender.url===chrome.runtime.getURL('popup.html');
  const pepper=sender.frameId===0 && /^https:\/\/(www\.)?pepper\.ru\//.test(sender.url||'');
  if (!popup && !pepper) return false;
  const cfg=await store.get(['key','city']);
  if (pepper && msg.type==='enabled') return Boolean(cfg.key && cfg.city);
  if (pepper && cfg.city && cfg.key && msg.type==='report') {
    await store.set({pepperReport:String(msg.report).slice(0,90)+' · '+new Date().toLocaleTimeString()});
    return true;
  }
  if (popup && msg.type==='sync') {
    await sync(true);
    return true;
  }
  if (!cfg.key) return false;
  let payload;
  if (pepper && cfg.city && msg.type==='pepper') {
    payload={schema:'pepper.local.v1',city:cfg.city,stamp:new Date().toISOString(),items:msg.items};
  } else if (popup && msg.type==='avito') {
    payload={schema:'speculator.edge.v2',currency:'RUB',unit:'kopecks',snapshots:[msg.snapshot]};
  } else return false;
  await store.set({['queue:'+Date.now()+':'+crypto.randomUUID()]:payload});
  await sync();
  return true;
}
chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
  handle(msg,sender).then(reply).catch(async()=>{
    await store.set({status:'Ошибка очереди. Проверьте свободное место.'}).catch(()=>{});
    reply(false);
  });
  return true;
});
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='retry') sync();});
chrome.alarms.create('retry',{periodInMinutes:1});

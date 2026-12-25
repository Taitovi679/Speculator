// One immutable record per page load and local search group.
const database = new Promise((resolve,reject) => {
  const request = indexedDB.open('speculator-edge',1);
  request.onupgradeneeded = () => {
    const store = request.result.createObjectStore('snapshots',{keyPath:['city','code','documentTime']});
    store.createIndex('group',['city','code']);
  };
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});

async function snapshots(city,code,entry) {
  const db = await database;
  return new Promise((resolve,reject) => {
    const tx = db.transaction('snapshots',entry ? 'readwrite' : 'readonly');
    const store = tx.objectStore('snapshots');
    if (entry) store.add(entry);
    const list = store.index('group').getAll([city,code]);
    tx.oncomplete = () => resolve(list.result.sort((a,b)=>a.observed_at.localeCompare(b.observed_at)));
    tx.onabort = () => reject(tx.error);
  });
}

function compare(history,index) {
  const seen = new Map();
  for (const snapshot of history.slice(0,index)) {
    for (const [id,amount] of snapshot.entries) seen.set(id,amount);
  }
  const before = new Map(history[index-1]?.entries || []);
  const current = new Map(history[index].entries);
  const rows = [];
  let changed=0, fresh=0, missing=0, returned=0;
  for (const [id,price] of current) {
    const old = seen.get(id);
    if (old === undefined) fresh++;
    else {
      if (!before.has(id)) returned++;
      if (old !== price) changed++;
    }
    rows.push({id,old,price,back:seen.has(id) && !before.has(id)});
  }
  rows.sort((a,b)=>Math.abs((b.old??b.price)-b.price)-Math.abs((a.old??a.price)-a.price));
  for (const [id,old] of before) {
    if (!current.has(id)) {
      rows.push({id,old});
      missing++;
    }
  }
  return {rows,changed,fresh,missing,returned};
}

async function cityCodes(city) {
  const db=await database;
  return new Promise((resolve,reject)=>{
    const tx=db.transaction('snapshots');
    const req=tx.objectStore('snapshots').index('group').openKeyCursor(
      IDBKeyRange.bound([city,''],[city,'\uffff']),'nextunique');
    const codes=[];
    req.onsuccess=()=>{
      const cursor=req.result;
      if (cursor) {codes.push(cursor.key[1]);cursor.continue();}
    };
    tx.oncomplete=()=>resolve(codes);
    tx.onabort=()=>reject(tx.error);
  });
}

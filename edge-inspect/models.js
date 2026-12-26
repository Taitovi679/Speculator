// The same dictionaries are read by edge_models.py. Hints never supply verified SKU data.
function tokens(text,pattern) {
  const re=new RegExp('(?<![а-яёa-z0-9])(?:'+pattern+')(?![а-яёa-z0-9])','giu');
  return [...new Set(text.match(re)||[])];
}
function cpuText(title) {
  return title.toLowerCase().replace(/\s+/g,' ').replace(/(?<=\d)х(?=3d|$|[^а-яa-z0-9])/gu,'x')
    .replace(/(?:ryzen|райзен)\s*5700x(?![а-яa-z0-9])/gu,'ryzen 7 5700x');
}
function cpuModels(title) {
  const re=productRules.cpu;
  const text=cpuText(title);
  return [...new Set([...tokens(text,re.amd),...tokens(text,re.intel)].map(norm))];
}
function cpuRejected(title) {
  const models=cpuModels(title);
  return models.length>1 || (models.length===1 && new RegExp(productRules.cpu.reject,'iu')
    .test(title.replace(/полный комплект|без комплекта/giu,'')));
}
function recognize(text,attrs={}) {
  text=cpuText(text.normalize('NFKC'));
  const result={};
  const brands=Object.entries(productRules.brands).filter(([,re])=>tokens(text,re).length).map(([v])=>v);
  if (!brands.length && !attrs.brand) for (const [b,re] of Object.entries(productRules.infer)) {
    if (tokens(text,re).length) brands.push(b);
  }
  if (brands.length) result.brand=brands;
  const brand=brands.length===1 ? brands[0] : Object.keys(productRules.models).find(b=>norm(b)===norm(attrs.brand));
  if (brand && productRules.models[brand]) {
    const models=tokens(text,productRules.models[brand]);
    if (models.length) result.model=models.map(m=>m.toUpperCase());
  }
  for (const [k,re] of Object.entries(productRules.attributes)) {
    const found=[...new Set(tokens(text,re).map(norm))];
    if (found.length) result[k]=found;
  }
  const cpus=cpuModels(text);
  if (cpus.length) {
    result.model=cpus;
    const codes=tokens(text,productRules.cpu.opn);
    if (codes.length) result.sku=codes;
    const variants=tokens(text,productRules.cpu.socket).map(norm);
    if (cpus.includes('ryzen75700x')) variants.push('am4');
    if (variants.length) result.variant=[...new Set([...(result.variant||[]),...variants])];
  }
  if (brand && productRules.dimensions[brand]) {
    const dims=tokens(text,productRules.dimensions[brand]).map(norm);
    if (dims.length) result.variant=[...new Set([...(result.variant||[]),...dims])];
  }
  const parts=new Set([...(text.match(/[a-z0-9]+(?:[\/-][a-z0-9]+)*/g)||[]),attrs.sku||'']);
  for (const raw of parts) {
    const part=norm(raw.replaceAll('/',''));
    if (!Object.hasOwn(productRules.parts,part)) continue;
    const [brand,model,variant]=productRules.parts[part];
    for (const [k,v] of Object.entries({sku:part,brand,model,variant})) {
      if (!(result[k]||[]).some(x=>norm(x)===norm(v))) (result[k]??=[]).push(v);
    }
  }
  return result;
}
function modelKey(product) {
  if (!product?.title || cpuRejected(product.title) || new RegExp(productRules.exclude,"iu").test(product.title) || product.conflicts?.length ||
      /опт|комплект из|лот из|\d+\s*шт|запчаст|неисправ|нерабоч|не работает|куплю|ремонт|корпус|\d[,/]\d/iu.test(product.title.replace(/2,5/g,'2.5'))) return null;
  const a=product.attrs;
  const inferred=recognize(product.title,a);
  const values={};
  for (const k of Object.keys(fields)) {
    const options=inferred[k]||[];
    if (options.length>1 || (a[k] && options.length && norm(a[k])!==norm(options[0]))) return null;
    values[k]=norm(a[k]||options[0]);
  }
  if (!values.brand || !values.model || (!values.variant && !cpuModels(product.title).length)) return null;
  return values;
}
function percentile(prices,p) {
  const sorted=[...prices].sort((a,b)=>a-b);
  const x=(sorted.length-1)*p, i=Math.floor(x/100), r=x%100;
  return Math.round((sorted[i]*(100-r)+(sorted[i+1]??sorted[i])*r)/100);
}
function modelSummary(snapshot,verdicts) {
  const groups=new Map();
  for (const [id,price] of snapshot.entries) {
    const product=snapshot.products?.[id];
    const v=modelKey(product);
    if (!v || verdicts.get(id)[0]==='rejected') continue;
    const verified=verdicts.get(id)[0]==='auto_ok';
    const name=[v.brand,v.model,v.variant].join(' ').toUpperCase();
    const parts=verified?[name,v.sku,v.condition,v.kit,v.bus,v.form]:[name];
    const key=JSON.stringify([verified,...parts]);
    if (!groups.has(key)) groups.set(key,{name:parts.filter(Boolean).join(' · '),verified,prices:new Map()});
    groups.get(key).prices.set(id,price);
  }
  return [...groups.values()].sort((a,b)=>b.prices.size-a.prices.size);
}
function showModels(s) {
  const root=el('models');
  root.replaceChildren();
  const groups=modelSummary(s,s.verdicts);
  if (!groups.length) root.textContent='Недостаточно данных о бренде, модели и варианте.';
  for (const g of groups) {
    const block=document.createElement('p'), n=g.prices.size;
    const prices=[...g.prices.values()];
    const state=!g.verified?'Предварительно · требуется сверка':n<5?'Нужно ещё '+(5-n)+' аналогов':'Сопоставимые';
    block.textContent=g.name+' · '+n+' ID · P50 '+money(percentile(prices,50))+' ₽ · '+state;
    root.append(block);
  }
}

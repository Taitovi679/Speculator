const fields = {sku:'Артикул',brand:'Бренд',model:'Модель',variant:'Вариант / объём',
  condition:'Состояние',kit:'Комплект',bus:'Интерфейс',form:'Форм-фактор'};
const required = Object.keys(fields).slice(0,6);
function norm(value) {
  const base=(value||'').normalize('NFKC').toLowerCase().replace(/[\s_-]/g,'')
    .replace(/^(\d+)(?:тб|tb)$/,'$1tb').replace(/^(\d+)(?:гб|gb)$/,'$1gb')
    .replace(/^(\d+)(mm|cm|pa)$/,(_,n,u)=>n+({mm:'мм',cm:'см',pa:'па'})[u])
    .replace(/^(?:райзен|r)(?=[3579][0-9]{4})/,'ryzen').replace(/^core(?=i[3579][0-9]{4})/,'')
    .replace(/^б\/у$/,'бу');
  if (Object.hasOwn(productRules.parts,base.replaceAll("/",""))) return base.replaceAll("/","");
  return Object.hasOwn(productRules.aliases,base)?productRules.aliases[base]:base;
}
function hints(title,attrs={}) {
  return Object.fromEntries(Object.entries(recognize(title,attrs)).map(([k,vs])=>[k,vs.map(norm)]));
}
function assess(product, profile) {
  if (!product) return ['review','Старый снимок без характеристик'];
  const {title,attrs,conflicts} = product;
  const inferred = hints(title,attrs);
  const missing = [];
  let ambiguous='';
  if (cpuRejected(title)) return ['rejected','Не отдельный исправный процессор'];
  if (conflicts.length) return ['rejected','Противоречивые поля карточки'];
  if (new RegExp(productRules.exclude,"iu").test(title) || /на запчасти|неисправ|нерабоч|не работает|только корпус|куплю|ремонт\s+ssd/iu.test(title))
    return ['rejected','Несопоставимое предложение'];
  for (const key of Object.keys(fields)) {
    const want = norm(profile[key]), actual=norm(attrs[key]);
    const guesses = inferred[key]||[];
    if (want && ((actual && actual!==want) || (guesses.length && !guesses.includes(want))))
      return ['rejected','Конфликт · '+fields[key]];
    if (guesses.length>1 || (actual && guesses.length && !guesses.includes(actual)))
      ambiguous=fields[key];
    if ((required.includes(key) || want) && (!want || !actual)) missing.push(fields[key]);
  }
  if (/оптом|опт от|цена за партию|от \d+ шт|лот из|комплект из|внешний корпус/iu.test(title))
    return ['review','Уточнить комплект и количество'];
  if (!title) return ['review','Нет безопасного названия'];
  if (ambiguous) return ['review','Уточнить · '+ambiguous];
  if (missing.length) return ['review','Проверить · '+missing.join(', ')];
  return ['auto_ok','Совпали все обязательные поля'];
}

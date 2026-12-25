const fields = {sku:'Артикул',brand:'Бренд',model:'Модель',variant:'Вариант / объём',
  condition:'Состояние',kit:'Комплект',bus:'Интерфейс',form:'Форм-фактор'};
const required = Object.keys(fields).slice(0,6);
function norm(value) {
  return (value||'').normalize('NFKC').toLowerCase().replace(/[\s_-]/g,'')
    .replace(/^(\d+)(?:тб|tb)$/,'$1tb').replace(/^(\d+)(?:гб|gb)$/,'$1gb')
    .replace(/^б\/у$/,'бу');
}
function hints(title) {
  const values = {};
  const patterns = {
    variant: /(?:^|[^\d.,])(\d{1,5}\s*(?:тб|tb|гб|gb))(?![а-яa-z])/giu,
    bus: /(?:^|[^a-z])(nvme|sata)(?![a-z])/gi,
    form: /(?:^|[^a-z0-9])(m\.2|2\.5["″]?)(?![0-9])/gi,
    brand: /(?:^|[^a-z])(samsung|kingston|crucial|adata|sandisk|transcend|patriot|western digital|seagate|lexar|huawei|xiaomi|apple|asus|lenovo)(?![a-z])/gi,
    condition: /(?:^|[^а-я])(б\/у|бу|новый|новое|новая|восстановленный)(?![а-я])/giu
  };
  for (const [key,re] of Object.entries(patterns)) {
    const options = [...new Set([...title.matchAll(re)].map(m=>norm(m[1])))];
    if (options.length) values[key]=options;
  }
  return values;
}
function assess(product, profile) {
  if (!product) return ['review','Старый снимок без характеристик'];
  const {title,attrs,conflicts} = product;
  const inferred = hints(title);
  const missing = [];
  let ambiguous='';
  if (conflicts.length) return ['rejected','Противоречивые поля карточки'];
  if (/на запчасти|неисправ|нерабоч|не работает|только корпус|куплю|ремонт\s+ssd/iu.test(title))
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

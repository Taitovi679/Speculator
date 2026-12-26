"""Model summaries for locally saved Edge observations; no changes to source rows."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from html import escape
import json
from pathlib import Path
import re
import unicodedata

import catalog

RULES = json.loads((Path(__file__).parent/'edge-inspect'/'rules.js').read_text('utf8').split('=',1)[1].strip().rstrip(';'))
KEYS = (*catalog.ATTRS,'bus','form')
ALIASES = RULES['aliases']


def norm(value):
    s = catalog.norm(value)
    s = re.sub(r'^(\d+)тб$',r'\1tb',s)
    s = re.sub(r'^(\d+)гб$',r'\1gb',s)
    s = re.sub(r'^(\d+)(mm|cm|pa)$',lambda m:m[1]+{'mm':'мм','cm':'см','pa':'па'}[m[2]],s)
    if s.replace('/','') in RULES['parts']:
        return s.replace('/','')
    return ALIASES.get(s,s)


def tokens(text,pattern):
    return set(re.findall(r'(?<![а-яёa-z0-9])(?:'+pattern+r')(?![а-яёa-z0-9])',text,re.I))


def cpu_model(value):
    s=norm(value)
    if re.fullmatch(r'(?:ryzen|райзен|r)[3579][0-9]{4}[a-z0-9]{0,3}',s):
        return re.sub('^(ryzen|райзен|r)','ryzen',s)
    if re.fullmatch(r'(?:core)?i[3579][0-9]{4,5}[a-z]{0,3}',s):
        return s.removeprefix('core')
    return ''


def cpu_text(title):
    text=re.sub(r'(?<=\d)х(?=3d|\b)','x',' '.join(title.lower().split()))
    return re.sub(r'\b(?:ryzen|райзен)\s*5700x\b','ryzen 7 5700x',text)


def cpu_title(title):
    text=cpu_text(title)
    models={cpu_model(x) for k in ('amd','intel') for x in tokens(text,RULES['cpu'][k])}
    return models


def bad_cpu(title):
    text=re.sub(r'полный комплект|без комплекта','',title,flags=re.I)
    return bool(re.search(RULES['cpu']['reject'],text,re.I) or len(cpu_title(title))>1)


def cpu_code(title):
    models=cpu_title(title)
    if len(models)!=1 or bad_cpu(title):
        return ''
    model=next(iter(models))
    if model.startswith('ryzen'):
        return 'AMD RYZEN '+model[5]+' '+model[6:].upper()
    return 'INTEL CORE '+model[:2].upper()+'-'+model[2:].upper()


def recognize(title,attrs):
    text = cpu_text(unicodedata.normalize('NFKC',title))
    brands = [b for b,p in RULES['brands'].items() if tokens(text,p)]
    if not brands and not attrs.get("brand"):
        brands = [b for b,p in RULES["infer"].items() if tokens(text,p)]
    values = {'brand':{norm(b) for b in brands}}
    brand = brands[0] if len(brands)==1 else next(
        (k for k in RULES['models'] if norm(k)==norm(attrs.get('brand'))),None)
    if brand in RULES['models']:
        values['model'] = {norm(x) for x in tokens(text,RULES['models'][brand])}
    for key,pattern in RULES['attributes'].items():
        values[key] = {norm(x) for x in tokens(text,pattern)}
    cpus=cpu_title(text)
    if cpus:
        values['model']=cpus
        values['sku']={norm(v) for v in tokens(text,RULES['cpu']['opn'])}
        values['brand'].update('amd' if m.startswith('ryzen') else 'intel' for m in cpus)
        values['variant'].update(norm(v) for v in tokens(text,RULES['cpu']['socket']))
        if 'ryzen75700x' in cpus:
            values['variant'].add('am4')
    if brand in RULES['dimensions']:
        values['variant'].update(norm(x) for x in tokens(text,RULES['dimensions'][brand]))
    parts = {norm(x.replace('/','')) for x in re.findall(r'[a-z0-9]+(?:[/-][a-z0-9]+)*',text)}
    parts.add(norm(attrs.get('sku')).replace('/',''))
    for part in parts & RULES['parts'].keys():
        for key,value in zip(('sku','brand','model','variant'),(part,*RULES['parts'][part])):
            values.setdefault(key,set()).add(norm(value))
    return {k:v for k,v in values.items() if v}


def identify(title,attrs,*,partial=False):
    if not title or re.search(RULES["exclude"],title,re.I) or re.search(r'опт|комплект из|лот из|\d+\s*шт|запчаст|неисправ|нерабоч|не работает|куплю|ремонт|корпус|\d[,/]\d',title.replace('2,5','2.5'),re.I):
        return None
    if (cpu_title(title) or cpu_model(attrs.get('model'))) and bad_cpu(title):
        return None
    guesses = recognize(title,attrs)
    values = {}
    for key in KEYS:
        options = guesses.get(key,set())
        field = norm(attrs.get(key))
        if key=='model':
            field=cpu_model(field) or field
        if len(options)>1 or (options and field and field not in options):
            return None
        values[key] = field or next(iter(options),'')
    if not partial and not cpu_model(values['model']) and not all(values[k] for k in ('brand','model','variant')):
        return None
    return values


def stats(prices):
    ordered = sorted(prices)
    def percentile(p):
        i,r = divmod((len(ordered)-1)*p,100)
        return (ordered[i]*(100-r)+ordered[min(i+1,len(ordered)-1)]*r+50)//100
    return [len(ordered),ordered[0],*(percentile(p) for p in (10,25,50,75))]


def summary(db,city,codes,as_of):
    """As-of view. Include only latest observations in 24 h ending at latest snapshot."""
    if not codes:
        return [],0,0
    marks=','.join('?' for _ in codes)
    rows=db.execute(f"""SELECT h.*,v.sku AS verified,v.reviewed_at FROM edge_history h
        LEFT JOIN edge_reviews v ON v.event=h.id
        WHERE h.city=? AND h.code IN ({marks}) ORDER BY h.observed_at DESC,h.id DESC""",(city,*codes))
    latest={}
    conflicted=set()
    cutoff=None
    for r in rows:
        stamp=datetime.fromisoformat(r['observed_at'])
        if max(stamp,datetime.fromisoformat(r['available_at']),datetime.fromisoformat(r['imported_at']))>as_of:
            continue
        if cutoff is None:
            cutoff=stamp-timedelta(hours=24)
        if stamp<cutoff:
            break
        ref=r['ref']
        if ref in latest:
            if latest[ref]['observed_at']==r['observed_at'] and latest[ref]['amount']!=r['amount']:
                conflicted.add(ref)
            continue
        latest[ref]=r
    groups=defaultdict(list)
    skipped=0
    for ref,r in latest.items():
        fields=json.loads(r['attrs'])
        attrs=fields['attrs']
        values=identify(r['title'],attrs)
        if ref in conflicted or r['status']=='rejected' or fields['conflicts'] or not values:
            skipped+=1
            continue
        verified=r['verified'] if r['reviewed_at'] and datetime.fromisoformat(r['reviewed_at'])<=as_of else None
        if verified:
            values['sku']=norm(verified)
        strict=(r['status']=='auto_ok' or bool(verified)) and all(values[k] for k in catalog.ATTRS)
        key=tuple(values[k] for k in ('brand','model','variant'))
        if strict:
            key+=tuple(values[k] for k in ('sku','condition','kit','bus','form'))
        groups[key].append(r['amount'])
    return [(key,stats(prices)) for key,prices in sorted(groups.items(),key=lambda x:-len(x[1]))],len(latest),skipped


def panel(db,city,codes,token):
    groups,n,skipped=summary(db,city,codes,datetime.now(timezone.utc))
    html='<details><summary>Модели · '+escape(city+' / '+' + '.join(codes))+'</summary>'
    html+=f'<p>За 24 ч до последнего снимка: {n} ID. Вне групп: {skipped}. Учитывается последняя цена ID. Розница не учтена.</p>'
    if groups:
        html+='<div class="scroll"><table><tr><th>Товар</th><th>ID</th><th>Мин ₽</th><th>P10</th><th>P25</th><th>Медиана ₽</th><th>P75</th><th>Статус</th></tr>'
        for key,(count,*prices) in groups:
            label=' · '.join(v for v in key if v).upper()
            state='Предварительно · сверить параметры' if len(key)==3 else (
                f'Не хватает {5-count} аналогов' if count<5 else 'Сопоставимые')
            html+=f'<tr><td>{escape(label)}</td><td>{count}</td>'
            html+=''.join(f'<td>{x/100:.2f}</td>' for x in prices)+f'<td>{state}</td></tr>'
        html+='</table></div>'
    if token and len(codes)>1:
        html+=f'<form method="post"><input type="hidden" name="token" value="{escape(token)}"><input type="hidden" name="unlink_city" value="{escape(city)}"><input type="hidden" name="first" value="{escape(codes[0])}"><input type="hidden" name="second" value="{escape(codes[1])}"><button>Разъединить просмотр</button></form>'
    return html+'</details>'


def link(db,data):
    city=data.get('link_city') or data.get('unlink_city')
    a,b=sorted([data.get('first',''),data.get('second','')])
    if a==b or db.execute('SELECT count(DISTINCT code) FROM edge_history WHERE city=? AND code IN (?,?)',(city,a,b)).fetchone()[0]!=2:
        raise ValueError('Выберите два разных кода одного города')
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS edge_links(city TEXT,a TEXT,b TEXT,PRIMARY KEY(city,a,b))')
        if 'link_city' in data:
            db.execute('INSERT OR IGNORE INTO edge_links VALUES(?,?,?)',(city,a,b))
        else:
            db.execute('DELETE FROM edge_links WHERE city=? AND a=? AND b=?',(city,a,b))


def overview(db,token):
    by_city=defaultdict(list)
    html='<h3>Сравнение моделей</h3><p>Предварительные группы могут включать разные состояния и комплекты. Требуется минимум пять подтверждённых аналогов для расчёта.</p>'
    for city,code in db.execute('SELECT DISTINCT city,code FROM edge_history ORDER BY city,code'):
        by_city[city].append(code)
        html+=panel(db,city,[code],token)
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='edge_links'").fetchone():
        for city,a,b in db.execute('SELECT city,a,b FROM edge_links'):
            html+=panel(db,city,[a,b],token)
    for city,codes in by_city.items():
        if token and len(codes)>1:
            opts=''.join(f'<option>{escape(c)}</option>' for c in codes)
            html+=f"""<details><summary>Объединить историю · {escape(city)}</summary>
            <p>Проверьте одинаковые запрос и фильтры. Исходные снимки сохранятся.</p>
            <form method="post"><input type="hidden" name="token" value="{escape(token)}">
            <input type="hidden" name="link_city" value="{escape(city)}">
            <select name="first">{opts}</select><select name="second">{opts}</select>
            <button>Подтвердить общий просмотр</button></form></details>"""
    return html

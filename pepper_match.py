"""Read-only comparison of local signals with as-of Edge snapshots."""
from datetime import datetime, timedelta, timezone
import json

import catalog
from edge_models import identify, norm, KEYS, cpu_code, cpu_model


def save(db, data, clock):
    from edge_import import safe
    sku = data.get('sku','').strip().upper()
    title = data['pepper_title'].strip()
    if not db.execute("SELECT 1 FROM observations WHERE kind='signal' AND sku=?", (sku,)).fetchone():
        raise ValueError('Укажите артикул сохранённого сигнала Pepper')
    if len(title)>160 or (title and (not safe(title,160)
            or not identify(title,{} if cpu_code(sku) else {'sku':sku})
            or (cpu_code(sku) and cpu_code(title)!=cpu_code(sku)))):
        raise ValueError('Проверьте бренд, модель и вариант. Уберите контактные данные')
    with db:
        db.execute('INSERT INTO pepper_profiles VALUES(?,?,?)',(sku,title,clock.isoformat()))


def index(db, clock, root=None):
    from desk import TZ
    threshold = .95
    if root and (root/'config.json').exists():
        threshold = max(.95,float(json.loads((root/'config.json').read_text('utf8')).get('confidence',.95)))
    profiles = dict(db.execute('SELECT sku,title FROM pepper_profiles WHERE saved<=? ORDER BY saved,rowid',
                               (clock.isoformat(),)))
    # Keep deal-specific facts separate from shared, manually checked SKU profiles.
    for city,deal,minute,title in db.execute('''SELECT city,deal,minute,title FROM pepper_inbox
            WHERE stamp<=? ORDER BY stamp''',(clock.replace(tzinfo=TZ).astimezone(timezone.utc).isoformat(),)):
        profiles.setdefault((city,'P-'+deal,minute),title)
    latest = {}
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='edge_history'").fetchone():
        return profiles,latest,threshold
    now = clock.replace(tzinfo=TZ).astimezone(timezone.utc)
    rows = db.execute("""SELECT h.*,v.sku verified,v.reviewed_at FROM edge_history h
        LEFT JOIN edge_reviews v ON v.event=h.id WHERE observed_at BETWEEN ? AND ?
        AND imported_at<=? AND available_at<=? ORDER BY observed_at DESC,id DESC""",
        ((now-timedelta(hours=24)).isoformat(),now.isoformat(),now.isoformat(),now.isoformat()))
    for r in rows:
        key = (r['city'],r['ref'])
        if key in latest and (not latest[key] or latest[key][0]!=r['observed_at']):
            continue
        data = json.loads(r['attrs'])
        verified = r['verified'] if r['reviewed_at'] and datetime.fromisoformat(r['reviewed_at'])<=now else None
        fields = identify(r['title'],data['attrs'],partial=bool(verified))
        if r['status']=='rejected' or data['conflicts'] or not fields:
            latest[key]=None
            continue
        entry=(r['observed_at'],r['amount'],fields,verified)
        latest[key]=entry if latest.get(key,entry)==entry else None
    return profiles,latest,threshold


def preview(title,city,source):
    """Model-only candidates are never added to financial observations."""
    values = identify(title,{},partial=True)
    if not values or not values['brand'] or not values['model']:
        return ''
    prices = []
    for (place,_),row in source[1].items():
        if place!=city or not row:
            continue
        _,amount,fields,_ = row
        if not fields['model'] or not fields['brand']:
            continue
        if all(not values[k] or not fields[k] or fields[k]==values[k] for k in KEYS):
            prices.append(amount)
    label = ' '.join(values[k] for k in ('brand','model','variant')).strip()
    return f'{label} · кандидатов Авито за сутки {len(prices)}' + (
        f' · от {min(prices)/100:.2f} ₽ · до проверки вне расчёта' if prices else '')


def target_for(signal,profiles):
    sku = signal['sku']
    deal = profiles.get((signal['city'],signal['ref'],signal['observed']))
    title = profiles.get(sku) or deal or sku
    if cpu_code(sku) and (cpu_code(title)!=cpu_code(sku) or (deal and cpu_code(deal)!=cpu_code(sku))):
        return 'Модель процессора не соответствует сигналу'
    # A model label is not a manufacturer's part number.
    attrs={} if cpu_code(sku) else {'sku':sku}
    target = identify(title,attrs)
    if deal and target:
        facts = identify(deal,attrs,partial=True)
        if not facts or any(facts[k] and target[k] and facts[k]!=target[k] for k in KEYS):
            return 'Конфликт профиля и акции Pepper · проверьте характеристики'
        target = {k:target[k] or facts[k] for k in KEYS}
    return target


def verdict(target,sku,fields,verified,threshold):
    if not fields:
        return 'skip','Конфликт данных, комплект или нет точной модели'
    if cpu_model(target['model']) and fields['model']!=target['model']:
        return 'skip','Другая модель процессора'
    labels=dict(brand='бренд',model='модель',sku='артикул',condition='состояние',
                kit='комплект',variant='вариант',bus='интерфейс',form='форм-фактор')
    for k in KEYS:
        if target[k] and fields[k] and target[k]!=fields[k]:
            return 'skip','Не совпадает '+labels[k]
    if verified:
        if norm(verified)!=norm(sku):
            return 'skip','Подтверждён для другого товара'
        return 'ok','Проверено вручную'
    missing=[labels[k] for k in KEYS if (k in catalog.ATTRS or target[k]) and
             (not target[k] or not fields[k])]
    if missing:
        return 'review','Сверить ' + ', '.join(missing)
    if catalog.match(target,fields,threshold)[0]!='auto_ok':
        return 'review','Порог автоприёма не достигнут'
    return 'ok','Совпали все обязательные признаки'


def compare(signal, city, ads, source):
    profiles,latest,threshold = source
    sku=signal['sku']
    target=target_for(signal,profiles)
    if isinstance(target,str):
        ads.clear()
        return target
    if not target:
        if cpu_code(sku):
            ads.clear()
            return 'Неоднозначный профиль процессора'
        return ''
    pending = []
    accepted = 0
    for (place,ref),entry in latest.items():
        if place!=city:
            continue
        # A previous automatic publication must not survive a newer conflict.
        ads.pop(ref,None)
        if not entry:
            continue
        _,amount,fields,verified = entry
        state,_=verdict(target,sku,fields,verified,threshold)
        if state=='skip':
            continue
        if state=='ok':
            ads[ref]=amount
            accepted+=1
        else:
            pending.append(amount)
    model = ' '.join(target[k] for k in ('brand','model','variant'))
    note = f'{model} · Edge принято {accepted} · проверить {len(pending)}'
    if pending:
        note += f' (от {min(pending)/100:.2f} ₽, вне расчёта)'
    return note


def ryzen_report(db,clock,records,source,token):
    """Review archived search pages separately from the 24-hour financial index."""
    from html import escape
    from desk import TZ
    from edge_models import bad_cpu, cpu_title
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='edge_history'").fetchone():
        return ''
    profiles,latest,threshold=source
    now=clock.replace(tzinfo=TZ).astimezone(timezone.utc)
    stamp=now.isoformat()
    out=[]
    for city,code,doc,when in db.execute("""SELECT city,code,doc,observed_at FROM edge_history
            WHERE imported_at<=? AND available_at<=? AND observed_at<=?
            GROUP BY city,code,doc,observed_at
            HAVING code LIKE '%5700%' OR max(title LIKE '%5700%')
            ORDER BY observed_at DESC""",(stamp,)*3):
        signals=[r for r in records if r['kind']=='signal' and r['city']==city and
                 cpu_code(r['sku'])=='AMD RYZEN 7 5700X']
        signal=signals[-1] if signals else None
        target=target_for(signal,profiles) if signal else identify('AMD Ryzen 7 5700X',{})
        if not isinstance(target,dict):
            out.append('<p>Проверьте профиль Ryzen 7 5700X и название акции.</p>')
            continue
        clock_text=datetime.fromisoformat(when).astimezone(TZ).strftime('%d.%m.%Y %H:%M:%S')
        counts=dict(ok=0,review=0,skip=0)
        rows=[]
        for r in db.execute("""SELECT h.*,v.sku verified,v.reviewed_at FROM edge_history h
              LEFT JOIN edge_reviews v ON v.event=h.id WHERE city=? AND code=? AND doc=?
              AND observed_at=? AND available_at<=? AND imported_at<=? ORDER BY amount""",
              (city,code,doc,when,stamp,stamp)):
            data=json.loads(r['attrs'])
            verified=r['verified'] if r['reviewed_at'] and datetime.fromisoformat(r['reviewed_at'])<=now else None
            fields=identify(r['title'],data['attrs'],partial=bool(verified))
            if bad_cpu(r['title']):
                state,reason='skip','Комплект, ПК, дефект или другой вид товара'
            elif r['status']=='rejected' or data['conflicts']:
                state,reason='skip',r['reason']
            elif not fields:
                state,reason='skip','Проверьте признаки' if cpu_title(r['title']) else 'Нет точной модели'
            elif not signal and fields['model']==target['model']:
                state,reason='review','Нет активного сигнала'
            else:
                state,reason=verdict(target,signal['sku'] if signal else '',fields,verified,threshold)
            if state=='review' and signal and fields and fields.get('sku') and cpu_code(signal['sku']):
                reason+=' · уточните артикул в профиле Pepper'
            current=latest.get((city,r['ref']))
            if not current or current[0]!=when:
                reason+=' · вне текущего расчёта'
            counts[state]+=1
            action=''
            if (token and signal and state=='review' and not (fields.get('sku') and cpu_code(signal['sku'])) and not verified and r['status']=='review'
                    and current and current[0]==when):
                action=f"""<details><summary>Сверить</summary>
                    <form method="post"><input type="hidden" name="token" value="{escape(token)}">
                    <input type="hidden" name="edge_event" value="{r['id']}">
                    <input type="hidden" name="sku" value="{escape(signal['sku'])}">
                    <label><input type="checkbox" required>Артикул, вариант, состояние и комплект сверены</label>
                    <button>Подтвердить ID {r['ref']}</button></form></details>"""
            label={'ok':'Совпало','review':'Проверить','skip':'Исключено'}[state]
            rows.append(f"<tr><td>{r['ref']} · {escape(r['title'])}</td><td>{r['amount']/100:.2f}</td>"
                        f"<td>{label} · {escape(reason)}{action}</td></tr>")
        out.append(f"""<details><summary>{escape(city)} · {escape(code)} · {clock_text} · всего {len(rows)}
          · совпало {counts['ok']} · проверить {counts['review']} · исключено {counts['skip']}</summary>
          <div class="scroll"><table><tr><th>ID и название</th><th>Цена ₽</th><th>Решение</th></tr>
          {''.join(rows)}</table></div></details>""")
    if not out:
        return ''
    return ('<section><h2>Ryzen 7 5700X · проверка снимков</h2>'
            '<p>По последнему активному сигналу города. В прибыль входят только последние цены за сутки. '
            'Сверяйте характеристики по первоисточнику.</p>'+''.join(out)+'</section>')

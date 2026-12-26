"""Read-only comparison of local signals with as-of Edge snapshots."""
from datetime import datetime, timedelta, timezone
import json

import catalog
from edge_models import identify, norm, KEYS, cpu_code, cpu_model


def save(db, data, clock):
    from edge_import import CONTACT
    sku = data.get('sku','').strip().upper()
    title = data['pepper_title'].strip()
    if not db.execute("SELECT 1 FROM observations WHERE kind='signal' AND sku=?", (sku,)).fetchone():
        raise ValueError('Укажите артикул сохранённого сигнала Pepper')
    if len(title)>160 or CONTACT.search(title) or (title and not identify(title,{'sku':sku})):
        raise ValueError('Нужны однозначные бренд, модель и объём без контактных данных')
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


def compare(signal, city, ads, source):
    profiles,latest,threshold = source
    sku = signal['sku']
    deal = profiles.get((signal['city'],signal['ref'],signal['observed']))
    title = profiles.get(sku) or deal or sku
    if cpu_code(sku) and (cpu_code(title)!=cpu_code(sku) or (deal and cpu_code(deal)!=cpu_code(sku))):
        ads.clear()
        return 'Модель процессора не соответствует сигналу'
    target = identify(title,{'sku':sku})
    if deal and target:
        facts = identify(deal,{'sku':sku},partial=True)
        if not facts or any(facts[k] and target[k] and facts[k]!=target[k] for k in KEYS):
            ads.clear()
            return 'Конфликт профиля и акции Pepper · проверьте характеристики'
        target = {k:target[k] or facts[k] for k in KEYS}
    if not target:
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
        model_only=bool(cpu_code(sku))
        if cpu_model(target['model']) and fields['model']!=target['model']:
            continue
        if any(target[k] and fields[k] and target[k]!=fields[k] for k in KEYS
               if not (model_only and k=='sku')):
            continue
        if verified and norm(verified)!=target['sku']:
            continue
        exact = not model_only and catalog.match(target,fields,threshold)[0]=='auto_ok'
        extra = all(not target[k] or fields[k]==target[k] for k in ('bus','form'))
        if verified or (exact and extra):
            ads[ref]=amount
            accepted+=1
        else:
            pending.append(amount)
    model = ' '.join(target[k] for k in ('brand','model','variant'))
    note = f'{model} · Edge принято {accepted} · проверить {len(pending)}'
    if pending:
        note += f' (от {min(pending)/100:.2f} ₽, вне расчёта)'
    return note

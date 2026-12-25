from datetime import datetime,timedelta
from html import escape
from decimal import Decimal
import json
from pathlib import Path
from finance import evaluate
from market import screen


def money(n):
    return '—' if n is None else f'{n/100:,.2f}'.replace(',',' ').replace('.',',')+' ₽'


def graph(points):
    values=[v for _,v in sorted(points.items())]
    if len(values)<2:
        return 'Для графика нужны две даты.'
    low,high=min(values),max(values)
    coords=' '.join(f'{5+390*i/(len(values)-1):.1f},{75-65*(v-low)/max(1,high-low):.1f}' for i,v in enumerate(values))
    return f'<svg viewBox="0 0 400 85" width="100%" role="img" aria-label="История цены"><polyline points="{coords}" fill="none" stroke="#068276" stroke-width="3"/></svg>{min(points)} — {max(points)} · {money(low)} … {money(high)}'


def calculate(root,r,prices,c,minutes):
    path=root/'rates.local.json'
    if not path.exists():
        return None,'Заполните rates.local.json'
    try:
        data=json.loads(path.read_text('utf-8-sig'))
        route=data[r['city']]
        cfg=json.loads((root/'config.json').read_text('utf-8'))
        for key in ('commission','tax','capital_daily'):
            val=Decimal(str(route[key]))
            if not 0<=val<=1:
                raise ValueError
            cfg[key]=str(val)
        if Decimal(cfg['tax'])+Decimal(cfg['commission'])>=1:
            raise ValueError
        for key in ('hourly','minutes','promotion','delivery_days','payout_days','urgent_days','freight'):
            if type(route[key])!=int or route[key]<0:
                raise ValueError
            cfg[key]=route[key]
        if not route['date'] or not route['source']:
            raise ValueError
        datetime.strptime(route['date'],'%Y-%m-%d')
        cfg['minutes']+=minutes
        cap=route['retail'][r['sku']]
        if type(cap)!=int or cap<=0:
            raise ValueError
        result=evaluate(cfg,dict(checkout=c,freight=route['freight'],retail=cap),sorted(prices),'стандарт')
        return screen(result,c),''
    except KeyError as e:
        return None,'Нет настройки или розничной цены для '+str(e)
    except (TypeError,ValueError,ArithmeticError):
        return None,'Проверьте ставки, дату, источник и расходы в rates.local.json'


def dashboard(records,clock,root,source=None):
    import pepper_match
    from edge_models import stats
    blocks=[]
    waiting=[]
    today=clock.strftime('%Y-%m-%d')
    used=sum(x['amount']//100 for x in records if x['kind']=='minutes' and x['observed'][:10]==today)
    cutoff=(clock-timedelta(hours=24)).strftime('%Y-%m-%dT%H:%M')
    for r in reversed(records):
        if r['kind']!='signal':
            continue
        name=escape(f"{r['sku']} · {r['city']} · {r['ref']}")
        same=[x for x in records if x['sku']==r['sku']]
        linked=[x for x in same if x['city']==r['city'] and x['ref']==r['ref']]
        mins=sum(x['amount']//100 for x in linked if x['kind']=='minutes')
        start=datetime.fromisoformat(r['observed'])
        points={x['observed'][:10]:x['amount'] for x in linked if x['kind']=='history'
                and (start-timedelta(days=90)).date()<=datetime.fromisoformat(x['observed']).date()<start.date()}
        feed=[x for x in linked if x['kind'] in ('catalog','catalog_out')]
        if feed:
            last=feed[-1]
            status_text='доступно' if last['kind']=='catalog' else 'отсутствует'
            info_feed=f"Каталог {last['observed']} · {money(last['amount'])} · {status_text}"
            if last['observed']<cutoff:
                info_feed+=' · старше суток'
        else:
            info_feed='Каталог не загружен'
        checks=[x for x in linked if x['kind'] in ('store','absent') and
                110<=(datetime.fromisoformat(x['observed'])-start).total_seconds()/60<=130]
        current=[x for x in linked if x['kind'] in ('store','absent') and x['observed']>=r['observed']]
        info=[]
        for city in ('Тюмень','Новый Уренгой'):
            ads={x['ref']:x['amount'] for x in same if x['kind']=='ad' and x['observed']>=cutoff and x['city']==city}
            detail=pepper_match.compare(r,city,ads,source) if source else ''
            if detail:
                info.append(escape(detail))
            elif source and city==r['city']:
                info.append('Для поиска по модели заполните профиль Pepper')
            info.append(f'{city} · {len(ads)} · '+(money(stats(ads.values())[4])+" · P25 "+money(stats(ads.values())[3]) if len(ads)>=5 else 'мало аналогов'))
            if city==r['city']:
                prices=list(ads.values())
        if not checks or checks[-1]['kind']=='absent' or current[-1]['kind']=='absent':
            status='Нет подтверждения наличия в контрольном окне или товар недоступен'
        elif current[-1]['observed']<cutoff:
            status='Обновите цену магазина'
        elif len(prices)<5:
            status='Нужно ещё аналогов в городе сигнала — '+str(5-len(prices))
        else:
            result,error=calculate(root,r,prices,current[-1]['amount'],mins)
            status=escape(error)
            if result:
                sc=result['scenarios']
                label=result['decision']
                if len(points)<81 and label=='Допустить в симуляцию':
                    label='Проверить историю'
                if label=='Ждать цены':
                    waiting.append(name+' · до '+money(result['limit']))
                status=f"<b>{label}</b> · {escape(result['reason'])}<p>Предел {money(result['limit'])} · цена {money(current[-1]['amount'])}</p>"
                status+='<p>Ожидаемая прибыль по сценариям</p>'+' · '.join(k+' '+money(v['E']) for k,v in sc.items())
        blocks.append(f'<article><h3>{name}</h3><p>{info_feed}</p><p>{"<br>".join(info)}</p>{status}<p>Работа {mins} мин · история {len(points)}/90</p>{graph(points)}</article>')
    return f"""<section><h2>Карточки · стандартный профиль</h2>
    <p>Сегодня {used} из 120 минут · оценки по текущим данным, без открытия позиций.</p>
    <details open><summary>Ждать цены · {len(waiting)}</summary>{'<br>'.join(waiting)}</details>
    <div class="grid">{''.join(blocks) or 'Добавьте сигнал для сравнения городов.'}</div></section>"""

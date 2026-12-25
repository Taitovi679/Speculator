from statistics import median


def competition(old, new):
    if old is None or not new or len(old)<5:
        return 'недостаточно наблюдений'
    if len(new)*10>=len(old)*11 and median(new)*100<=median(old)*95:
        return 'критический'
    if len(new)*10>=len(old)*13:
        return 'насыщение'
    return 'рост' if len(new)*10>=len(old)*11 else 'стабильно'


def visibility(days, horizon=14):
    # Каждый полный снимок содержит уникальные ID после склейки повторов.
    if not days or not days[0]:
        return None
    if len(days)<=horizon or any(d is None for d in days[:horizon+1]):
        return None
    cohort=set(days[0])
    return len(cohort-set(days[horizon]))/len(cohort)


def transport(trip, ready):
    if trip['kg']>trip['max_kg'] or trip['litres']>trip['max_litres']:
        return None
    return ready+(trip['first']-ready)%trip['period']+trip['travel']


def screen(result, price, gap=70, roi=100):
    m=result['scenarios']['умеренный']
    if 100*price <= (100-gap)*result['median'] or 100*m['E']>=roi*m['B']:
        result['anomaly']=True
        result['before_review']=result['decision']
        result['decision']='Проверить'
        result['reason']='Аномалия. Сверить модель, комплект, подлинность, состояние и восстановление, применимость кода и персональной скидки, ошибку магазина, наличие и медиану'
    return result


def timeline(records, as_of):
    """Complete daily snapshots only. Missing dates are unknown."""
    from datetime import date,timedelta
    seen={}
    snapshots={}
    results=[]
    for row in sorted(records,key=lambda r:r['date']):
        d=date.fromisoformat(row['date'])
        if row['date']>as_of or row['available']>as_of or not row['complete']:
            continue
        prices={}
        for ad in row['ads']:
            key=ad.get('original') or ad['id']
            prices[key]=ad['price']
            seen.setdefault(key,d)
        snapshots[d]=prices
        prev=snapshots.get(d-timedelta(days=1))
        week=snapshots.get(d-timedelta(days=7))
        def delta(old):
            return len(prices)-len(old) if old is not None else '—'
        results.append([str(d),len(prices),median(prices.values()) if prices else '—',
                        delta(prev),delta(week),competition(list(prev.values()) if prev else None,list(prices.values()))])
    stats=[]
    for horizon in (14,30):
        removed=active=gaps=young=0
        for key,d in seen.items():
            days=[snapshots.get(d+timedelta(days=i)) for i in range(horizon+1)]
            if (d+timedelta(days=horizon)).isoformat()>as_of:
                young+=1
            elif any(x is None for x in days):
                gaps+=1
            elif key in days[-1]:
                active+=1
            else:
                removed+=1
        stats.append([horizon,active,removed,gaps,young])
    return results,stats

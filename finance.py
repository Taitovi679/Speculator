"""Демо 0.3.0. Суммы в копейках. Округление при выводе и проведении."""
from decimal import Decimal as D, ROUND_HALF_UP


def rounded(n):
    return int(D(n).quantize(D(1), rounding=ROUND_HALF_UP))


def expected(s, l, u, q, residual):
    urgent = 1 - q - residual
    if min(q, urgent, residual) < 0:
        raise ValueError("Недопустимые вероятности")
    return q*s + urgent*l + residual*u


def ceiling(ok, top):
    # Только единый тариф. До округления E убывает, порог не убывает.
    lo, hi = 0, top + 1
    while lo + 1 < hi:
        mid = (lo + hi)//2
        if ok(mid):
            lo = mid
        else:
            hi = mid
    return lo or None


def model(cfg, row, median, lower, profile, scenario, c):
    horizon, floor, share, cap = cfg['profiles'][profile]
    haggle, q, residual, fall, discount, transport, delay = map(D,cfg['scenarios'][scenario])
    net = 1-D(cfg['commission'])-D(cfg['tax'])
    b = c + D(row['freight'])*transport
    fixed = cfg['promotion'] + cfg.get('packaging',0) + cfg.get('monitoring',0)
    common = b + fixed + D(cfg['hourly'])*cfg['minutes']/60
    shipping = cfg.get('shipping',0)*transport
    days = cfg['delivery_days'] + delay + horizon
    capital = b*D(cfg['capital_daily'])
    market = min(median,row['retail'])*(1-fall)*(1-haggle)*net-shipping-cfg.get('sale_loss',0)
    urgent = c*(1-discount)*net-shipping-cfg.get('urgent_loss',0)
    v = max(0,min(urgent,min(lower,row['retail'])*(1-fall)*(1-haggle)*net-shipping-cfg.get('sale_loss',0)))
    s = market-common-capital*(days+cfg['payout_days'])
    l = urgent-common-capital*(days+cfg['urgent_days']+cfg['payout_days'])
    u = v-common-capital*days
    e = expected(s,l,u,q,residual)
    return dict(B=b,S=s,L=l,U=u,V=v,E=e,target=max(floor,D(share)*b),
                budget=b+fixed<=cfg['capital']*D(cap))


def evaluate(cfg,row,prices,profile):
    n=len(prices)
    def percentile(k):
        a,b=divmod((n-1)*k,4)
        return D(prices[a])+(prices[min(a+1,n-1)]-prices[a])*D(b)/4
    median,lower=percentile(2),percentile(1)
    def calc(c,scenario='умеренный'):
        return model(cfg,row,median,lower,profile,scenario,c)
    def ok(c):
        m=calc(c)
        return m['E']>=m['target']
    top=cfg['limit']
    limit=ceiling(ok,top)
    if limit:
        assert ok(limit) and (limit==top or not ok(limit+1))
    c=row['checkout']
    m=calc(c)
    if not limit:
        decision,reason='Отклонить','Нет положительной цены входа в диапазоне'
    elif c>limit:
        decision,reason='Ждать цены',f'Снижение минимум на {(c-limit)/100:.2f} ₽ и повторная проверка'
    elif not m['budget']:
        decision,reason='Отклонить','Превышен лимит позиции с продвижением'
    else:
        decision,reason='Допустить в симуляцию','Порог и лимит позиции выполнены'
    return dict(decision=decision,reason=reason,limit=limit,capped=limit==top,
                median=rounded(median),lower=rounded(lower),
                scenarios={name:{k:rounded(v) if k!='budget' else v for k,v in calc(c,name).items()}
                           for name in cfg['scenarios']})

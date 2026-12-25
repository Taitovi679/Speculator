"""Offline scenario study. All internal amounts are kopecks."""
import csv
import json
from pathlib import Path
from statistics import median
from decimal import Decimal as D
from finance import model, rounded
from market import transport, competition, visibility

ROOT=Path(__file__).parent
CFG=json.loads((ROOT/'config.json').read_text('utf8'))
LAB=json.loads((ROOT/'lab.json').read_text('utf8'))
MID='умеренный'
BASE='стандарт'


def case(c, p, profile=BASE, scenario=MID, shipping=100, days=2, factors=None, **changes):
    sc=list(CFG['scenarios'][scenario])
    for i,value in (factors or {}).items():
        sc[i]=str(value)
    cfg=dict(CFG,delivery_days=days,scenarios={scenario:sc})
    cfg.update(changes)
    return model(cfg,{'freight':shipping*100,'retail':p},p,p,profile,scenario,c)


def threshold(c,profile,shipping=100,days=2):
    # Fixed checkout, synthetic retail ceiling follows the market.
    lo,hi=c-1,c*100
    while lo+1<hi:
        mid=(lo+hi)//2
        m=case(c,mid,profile,shipping=shipping,days=days)
        if m['E']>=m['target']:
            hi=mid
        else:
            lo=mid
    return hi


def write(name,rows):
    with (ROOT/name).open('w',encoding='utf-8-sig',newline='') as f:
        csv.writer(f,delimiter=';').writerows(rows)


def grid(save=True):
    rows=[['C ₽','Разрыв %','Медиана ₽','Профиль','База ₽','Стресс ₽','Порог ₽','Лимит соблюдён','Порог выполнен']]
    counts={}
    for profile in CFG['profiles']:
        a=b=d=e=0
        for c in range(50000,3000001,50000):
            for g in LAB['gaps']:
                p=rounded(D(c)*100/(100-g))
                m=case(c,p,profile)
                base=case(c,p,profile,'база')['E']
                good=m['E']>=m['target']
                a+=base>0
                b+=m['E']>0
                d+=good
                e+=good and m['budget']
                rows.append([c//100,g,p/100,profile,rounded(base)/100,rounded(m['E'])/100,
                             rounded(m['target'])/100,int(m['budget']),int(good)])
        counts[profile]=[a,b,d,e]
    if save:
        write("grid.csv",rows)
    return rows,counts


def sensitivity():
    c,p=300000,600000
    items=[('Обычная реализация','30–50%',dict(factors={1:'0.3'}),dict(factors={1:'0.5'})),
           ('Остаток','10–30%',dict(factors={2:'0.1'}),dict(factors={2:'0.3'})),
           ('Торг','7–17%',dict(factors={0:'0.07'}),dict(factors={0:'0.17'})),
           ('Комиссия','4–14%',dict(commission='.04'),dict(commission='.14')),
           ('Налог','1–11%',dict(tax='.01'),dict(tax='.11')),
           ('Перевозка','0–200 ₽',dict(shipping=0),dict(shipping=200)),
           ('Ставка труда','0–1000 ₽/ч',dict(hourly=0),dict(hourly=100000)),
           ('Падение рынка','5–15%',dict(factors={3:'.05'}),dict(factors={3:'.15'}))]
    result=[]
    for name,rng,x,y in items:
        l,h=[rounded(case(c,p,**z)['E'])/100 for z in (x,y)]
        result.append([name,rng,l,h,round(abs(h-l),2)])
    return sorted(result,key=lambda r:-r[-1])


def routes(trip):
    entries=[]
    for name,(cost,days,price) in LAB['routes'].items():
        if name=='Вахта':
            days=transport(trip,days+3)
            if days is None:
                continue
            days-=3
        m=case(300000,price*100,shipping=cost,days=days)
        cuts=[round(100-30000000/threshold(300000,k,cost,days),3) for k in CFG['profiles']]
        entries.append([name,price,cost,days+3,days+18,rounded(m['E'])/100,*cuts])
    return entries


def crowd():
    out=[]
    for n,drop,extra,loss,stuck in LAB['crowd']:
        p=12000*(100-drop)
        q=40-loss
        u=20+stuck
        profiles={BASE:[14+extra,*CFG['profiles'][BASE][1:]]}
        m=case(300000,p,profiles=profiles,factors={1:D(q)/100,2:D(u)/100})
        old=[12000]*10
        new=[p/100]*(10+n)
        out.append([n,10+n,p/100,14+extra,q,100-q-u,u,rounded(m['E'])/100,competition(old,new)])
    return out

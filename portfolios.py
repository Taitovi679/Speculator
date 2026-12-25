"""Experimental, independent monthly runs on pre-verified artificial lots."""
from decimal import Decimal
from random import Random
from statistics import median
from math import ceil
from lab import CFG, LAB, BASE, MID, case, rounded, write

PROFILES=[BASE,BASE,'быстрый','маржа',BASE]


def stream(pid, scenario):
    profile=PROFILES[pid-1]
    result=[]
    for day in range(30):
        batch=[]
        for i in range(6):
            idx=day*6+i
            c=[110000,180000,280000,450000,650000,950000][(i+day)%6]
            price=c*[5,6,7,8,4,3][(day*3+i)%6]
            routes=[(100,2,price)]
            if pid==5:
                routes.append((550,6,price*13//10))
            def calculate(route,s):
                cost,days,p=route
                # P1 control: original 7/12% haggle, no market shock, two outcomes
                factors={2:0,3:0,4:'.2',5:1,6:0} if pid==1 and s!='тяжёлый' else {}
                return case(c,p,profile,s,cost,days,factors)
            route=max(routes,key=lambda r:calculate(r,MID)['E'])
            m=calculate(route,MID)
            if m['E']<m['target']:
                continue
            hard=calculate(route,'тяжёлый')
            score=m['E']/m['B']
            if pid==3:
                score/=route[1]+3+7+1+2
            if pid==4:
                score=min(hard[k] for k in 'SLU')
            if pid==5:
                score=m['E']
            a=calculate(route,scenario)
            sc=CFG['scenarios'][scenario]
            control=pid==1 and scenario!='тяжёлый'
            delay=0 if control else sc[-1]
            duration=route[1]+delay+CFG['profiles'][profile][0]
            b=rounded(a['B'])
            cost=b+CFG['promotion']
            q=float(sc[1])
            u=0 if control else float(sc[2])
            payouts=[]
            for kind,days in [('S',duration+1),('L',duration+6),('U',duration)]:
                proceeds=rounded(a[kind]+cost+CFG['hourly']*CFG['minutes']//60+
                                 a['B']*days*Decimal(CFG['capital_daily']))
                payouts.append((days,proceeds))
            batch.append((-score,idx,cost,b,rounded(a['V']),q,1-u,payouts))
        result.append(sorted(batch))
    return result


def path(batches,initial,minutes,profile,draw):
    cash=peak=initial
    opened=[]
    count=spent=0
    worst=0
    rejects=[0]*4
    cap=float(CFG['profiles'][profile][3])
    for day,batch in enumerate(batches):
        remain=[]
        for pos in opened:
            due,payout,value,b,start,category,supplier,cost,_=pos
            if due==day:
                cash+=payout
                spent+=b*(day-start)
            else:
                remain.append(pos)
        opened=remain
        used=0
        cats=[0]*4
        stores=[0]*3
        value=cash
        for pos in opened:
            value+=pos[2]
            cats[pos[5]]+=pos[7]
            stores[pos[6]]+=pos[7]
        peak=max(peak,value)
        worst=max(worst,1-value/peak)
        for _,idx,cost,b,v,q,t,payouts in batch:
            cat,shop=idx%4,idx%3
            if worst>=.15:
                rejects[0]+=1
                continue
            if cost>initial*cap or cash-cost<initial*.2:
                rejects[1]+=1
                continue
            if cats[cat]+cost>initial*.35 or stores[shop]+cost>initial*.5:
                rejects[2]+=1
                continue
            if used+CFG['minutes']>minutes:
                rejects[3]+=1
                continue
            used+=CFG['minutes']
            count+=1
            cash-=cost
            cats[cat]+=cost
            stores[shop]+=cost
            z=draw[idx]
            k=0 if z<q else 1 if z<t else 2
            days,payout=payouts[k]
            opened.append((day+days if k!=2 else None,payout,v,b,day,cat,shop,cost,payouts[2][0]))
            value+=v-cost
            worst=max(worst,1-value/peak)
    # End of day 29, before any payments on day 30
    stuck=sum(x[0] is None and 30-x[4]>=x[8] for x in opened)
    spent+=sum(x[3]*(30-x[4]) for x in opened)
    money=value-initial
    hours=count*CFG['minutes']/60
    econ=money-hours*CFG['hourly']-spent*float(CFG['capital_daily'])
    closed=sum(x[7] for x in opened)+cash-initial
    return [money/100,econ/100,money/100/hours if hours else None,count,hours,cash/100,
            closed/100,worst*100,len(opened),stuck,*rejects]


def simulate():
    rng=Random(LAB['seed'])
    draws=[[rng.random() for _ in range(180)] for _ in range(LAB['paths'])]
    tables=[]
    for pid,profile in enumerate(PROFILES,1):
        for stress in CFG['scenarios']:
            batches=stream(pid,stress)
            for capital in LAB['capital']:
                for minutes in LAB['minutes']:
                    paths=[path(batches,capital*100,minutes,profile,d) for d in draws]
                    cols=list(zip(*paths))
                    vals=[round(median(v),2) if None not in v else '—' for v in cols]
                    p10=sorted(cols[1])[ceil(len(paths)*.1)-1]
                    count=vals[3]
                    tables.append(['P'+str(pid),stress,capital,minutes,*vals,round(p10,2),
                                   round(max(cols[7]),2),round(vals[1]*100/capital,3),
                                   0,round(18000/(180+count),1)])
    write('portfolios.csv',[['Портфель','Сценарий','Капитал ₽','Мин/день','С V до труда ₽','Экон ₽','До труда ₽/ч','Операции','Часы','Касса ₽','Закрытые ₽','Просадка %','Открыто','Зависло','Стоп','Бюджет','Концентрация','Время','P10 экон ₽','Макс просадка %','ROI экон %','ИИ ₽','Авто %'],*tables])
    return tables

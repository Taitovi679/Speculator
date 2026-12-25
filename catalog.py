"""Structured, local product matching and price windows."""
import json
import re
import unicodedata
from datetime import datetime, timedelta
from statistics import median

ATTRS = ('sku','brand','model','variant','condition','kit')


def norm(s):
    return re.sub(r'[\s_-]+','',unicodedata.normalize('NFKC',s or '').casefold())


def match(product, item, threshold=.95):
    missing = []
    for key in ATTRS:
        left, right = norm(product.get(key)), norm(item.get(key))
        if not left or not right:
            missing.append(key)
        elif left != right:
            return 'rejected', 'конфликт '+key
    if missing:
        return 'review', 'нет '+', '.join(missing)
    if threshold > .99:
        return 'review','ниже порога'
    return 'auto_ok','совпали все поля'


def day(t):
    return (datetime.strptime(t,'%Y-%m-%dT%H:%M:%SZ')+timedelta(hours=5)).date()


def history(rows, lot, coverage=.9):
    today = day(lot['detected'])
    daily = {}
    for x in rows:
        if (x['sku'],x['city'],x['shop']) != (lot['sku'],lot['city'],lot['shop']):
            continue
        if max(x['available_at'],x['observed_at']) > lot['available_at']:
            continue
        age = (today-day(x['observed_at'])).days
        if age<1 or x['promo']==lot['lot']:
            continue
        if age not in daily or (x['observed_at'],x['available_at']) > (
                daily[age]['observed_at'],daily[age]['available_at']):
            daily[age]=x
    out={'level':'C','windows':{}}
    for size in (7,30,90):
        prices=[v['price'] for k,v in daily.items() if k<=size and v['price']]
        out['windows'][size]=dict(days=len(prices),low=min(prices,default=None),
                                  median=median(prices) if prices else None)
        if size>=30 and max(daily,default=0)>=size and len(prices)/size>=coverage:
            out['level']='A' if size==90 else 'B'
    periods=[]
    prev=None
    for i in range(90,0,-1):
        x=daily.get(i)
        promo=x['promo'] if x and x['price'] else None
        if promo:
            if promo!=prev:
                periods.append(0)
            periods[-1]+=1
        prev=promo
    out['periods']=len(periods)
    out['duration']=round(sum(periods)/len(periods),2) if periods else None
    peak=max((x['price'] for k,x in daily.items() if k<=90 and x['price']),default=None)
    out['suspicious']=lot['old']>peak if lot['old'] and peak else None
    return out


def audit(rows, threshold):
    tp=fp=fn=0
    for p,item,label in rows:
        ok=match(p,item,threshold)[0]=='auto_ok'
        tp+=int(ok and label)
        fp+=int(ok and not label)
        fn+=int(not ok and label)
    return dict(n=len(rows),tp=tp,fp=fp,fn=fn,precision=tp/(tp+fp) if tp+fp else None,
                recall=tp/(tp+fn) if tp+fn else None)


def extras(root):
    for kind in ('products','history','labels'):
        rows=json.loads((root/'data'/f'{kind}.json').read_text('utf-8-sig'))
        for x in rows:
            day(x['observed_at'])
            day(x['available_at'])
            if kind=='products' and not all(norm(x[k]) for k in ATTRS):
                raise ValueError('Неполная карточка')
            if kind=='history' and x['price'] is not None and (type(x['price'])!=int or x['price']<=0):
                raise ValueError('Ошибка в истории цен')
            if kind=='labels' and x['label'] not in ('match','no_match','unsure'):
                raise ValueError('Ошибка разметки')
            yield kind,x


def compare(events,lot,offers,threshold):
    products=[x for kind,x in events.values() if kind=='products' and x['sku']==lot['sku']
              and max(x['available_at'],x['observed_at'])<=lot['available_at']]
    product=max(products,key=lambda x:x['available_at'],default={})
    result=[]
    for _,_,eid,x in offers:
        state,why=match(product,x,threshold)
        labels=[v for kind,v in events.values() if kind=='labels' and v['sku']==lot['sku']
                and v['id']==x['id'] and v['snapshot']==x['observed_at']
                and max(v['available_at'],v['observed_at'])<=lot['available_at']]
        if product and labels and state!='rejected':
            label=max(labels,key=lambda v:v['available_at'])['label']
            state={'match':'manual','no_match':'rejected','unsure':'review'}[label]
            why='ручная проверка'
        result.append(dict(id=x['id'],snapshot=x['observed_at'],state=state,why=why,eid=eid,price=x['price']))
    return result

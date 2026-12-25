"""Read-only evidence of repeated observations, never a network probe."""
from datetime import datetime, timedelta

import desk

HEADERS = ['Город', 'SKU', 'ID', 'Первый снимок', 'Последний снимок',
           'Дней с данными', 'Последняя цена ₽', 'Изменение за сутки ₽', 'Состояние']


def rows(db, clock):
    cutoff = clock.strftime(desk.FMT)
    groups = {}
    for sku,city,ref,stamp,amount in db.execute("""
        SELECT sku,city,ref,observed,amount FROM observations
        WHERE kind='ad' AND observed<=? AND received<=?
        ORDER BY city,sku,ref,observed""", (cutoff,cutoff)):
        days = groups.setdefault((city,sku,ref), {})
        days[stamp[:10]] = (stamp,amount)
    for (city,sku,ref), days in groups.items():
        first = next(iter(days))
        last = next(reversed(days))
        stamp,price = days[last]
        previous = (datetime.fromisoformat(last).date()-timedelta(days=1)).isoformat()
        change = f'{(price-days[previous][1])/100:+.2f}' if previous in days else '—'
        if datetime.fromisoformat(stamp)+timedelta(days=1) <= clock:
            state = 'Нужен новый снимок'
        elif len(days)==1:
            state = 'Один день'
        elif previous not in days:
            state = 'Повтор после пропуска'
        else:
            state = 'Два дня подряд'
        yield [city,sku,ref,first,stamp,len(days),f'{price/100:.2f}',change,state]


def summary(data):
    repeated = sum(row[5]>1 for row in data)
    overdue = sum(row[-1]=='Нужен новый снимок' for row in data)
    return (f'Групп город / SKU / ID: {len(data)}. Наблюдались в разные дни: {repeated}. '
            f'Без обновления 24 ч и более: {overdue}. Пропуск не означает исчезновение. '
            'Источник и автоматический способ получения по этим записям не установлены.')

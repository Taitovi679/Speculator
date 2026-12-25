"""Read a local, authorized YML price list. No network or order operations."""
import hashlib
import re
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET

LIMIT=8_000_000


def files(root):
    folder=root/'private'
    if not folder.is_dir() or folder.is_symlink():
        return []
    return sorted(p.name for p in folder.iterdir()
                  if p.suffix.lower() in ('.xml','.yml') and p.is_file() and not p.is_symlink())


def inspect(root,name,sku,clock):
    if name not in files(root):
        raise ValueError('Выберите файл из private')
    with (root/'private'/name).open('rb') as f:
        raw=f.read(LIMIT+1)
    if len(raw)>LIMIT:
        raise ValueError('Размер каталога превышает 8 МБ')
    try:
        text=raw.decode('utf-8-sig')
    except UnicodeError:
        raise ValueError('Сохраните каталог в UTF-8') from None
    if re.search(r'<!\s*(DOCTYPE|ENTITY)',text,re.I) or '\x00' in text:
        raise ValueError('DTD и объявления сущностей не поддерживаются')
    try:
        doc=ET.fromstring(text)
    except ET.ParseError:
        raise ValueError('Некорректный XML') from None
    if doc.tag!='yml_catalog' or len(doc.findall('shop'))!=1:
        raise ValueError('Ожидается один магазин в yml_catalog')
    try:
        dt=datetime.fromisoformat(doc.get('date',''))
        if dt.tzinfo is None:
            raise ValueError
        dt=dt.astimezone(timezone(timedelta(hours=5))).replace(tzinfo=None,second=0,microsecond=0)
    except ValueError:
        raise ValueError('Требуется дата каталога с часовым поясом') from None
    if dt>clock:
        raise ValueError('Дата каталога в будущем')
    code=sku.strip().upper()
    if not re.fullmatch(r'[\w][\w .-]{0,69}',code):
        raise ValueError('Проверьте артикул')
    offers=doc.findall('shop/offers/offer')
    matches=[o for o in offers if o.findtext('vendorCode','').strip().upper()==code]
    if len(matches)!=1:
        raise ValueError(f'По артикулу найдено {len(matches)} из {len(offers)}. Нужна одна позиция.')
    offer=matches[0]
    if offer.get('available') not in ('true','false'):
        raise ValueError('Наличие не указано явно')
    if offer.findtext('currencyId','').strip() not in ('RUR','RUB'):
        raise ValueError('Требуется рублёвая цена')
    price=offer.findtext('price','').strip()
    if len(offer.findall('price'))!=1 or not re.fullmatch(r'[0-9]{1,9}([.][0-9]{1,2})?',price) or Decimal(price)<=0:
        raise ValueError('Проверьте цену в каталоге')
    return dict(sku=code,observed=dt.strftime('%Y-%m-%dT%H:%M'),rub=price,
                kind='catalog' if offer.get('available')=='true' else 'catalog_out',
                digest=hashlib.sha256(raw).hexdigest(),total=len(offers))


def preview(root,db,clock,token,select):
    from html import escape
    from desk import CITIES
    names=files(root)
    records=db.execute("""SELECT sku,city,ref,observed,kind,amount FROM observations
      WHERE kind IN ('catalog','catalog_out') ORDER BY observed DESC LIMIT 10""").fetchall()
    history=''.join(f"<li>{escape(r[0])} · {escape(r[1])} · {escape(r[2])} · {r[3]} · {r[5]/100:.2f} ₽ · "+
                    ('в наличии' if r[4]=='catalog' else 'нет в наличии')+'</li>' for r in records)
    form=''
    if names and token:
        form=f"""<form method="post"><input type="hidden" name="token" value="{token}">
        <div class="grid"><label>Каталог<select name="feed">"""+''.join(
            f'<option>{escape(n)}</option>' for n in names)+f"""</select></label>
        <label>Город выгрузки{select('city',dict(zip(CITIES,CITIES)))}</label>
        <label>Артикул vendorCode<input required name="sku"></label>
        <label>Код акции<input required name="ref"></label></div>
        <button>Проверить файл</button></form>"""
    return f"""<section><h2>Каталоги магазинов · YML</h2>
    <p>Поместите разрешённые XML или YML в папку private рядом с desk.py и обновите страницу.
    Цена каталога не подтверждает условия оформления. Файлов найдено — {len(names)}.</p>
    {form}<ul>{history}</ul></section>"""


def review(data,root,clock,token):
    from html import escape
    info=inspect(root,data['feed'],data['sku'],clock)
    if 'digest' in data:
        if data['digest']!=info['digest']:
            raise ValueError('Файл изменился. Повторите проверку')
        return [dict(kind=info['kind'],sku=info['sku'],observed=info['observed'],
                     city=data['city'],ref=data['ref'],rub=info['rub'])],None
    status='В наличии' if info['kind']=='catalog' else 'Нет в наличии'
    fields=dict(data,token=token,digest=info['digest'])
    hidden=''.join(f'<input type="hidden" name="{escape(k)}" value="{escape(v)}">' for k,v in fields.items())
    age=clock-datetime.fromisoformat(info['observed'])
    stale=' · Старше суток' if age>timedelta(days=1) else ''
    return None,f"""<!doctype html><meta charset="utf-8"><title>Проверка каталога</title>
    <main style="font:18px system-ui;max-width:640px;margin:6% auto;color:#123047">
    <h1>Проверка каталога</h1>{escape(data['feed'])} · {info['total']} предложений
    <h2>{escape(info['sku'])} · {info['rub']} ₽</h2>
    <p>{escape(data['city'])} · {escape(data['ref'])} · {status}</p>
    <p>{info['observed']} UTC+5{stale}</p>Сверьте город, точную модификацию и условия выгрузки.
    <form method="post">{hidden}<button style="margin:20px 0;padding:12px">Сохранить цену каталога</button></form>
    <a href="/">Отмена</a></main>"""

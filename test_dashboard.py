import json
import shutil
import tempfile
import unittest
from pathlib import Path
from desk import ROOT,datetime,ingest,connect,page


class Dashboard(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=connect(self.root)
        self.addCleanup(self.db.close)
        shutil.copy(ROOT/'config.json',self.root)
        self.t=datetime(2026,1,1,12)
        self.r=dict(kind='signal',sku='SKU',city='Тюмень',ref='A',observed='2026-01-01T09:00',rub='5200')
        ingest(self.db,[self.r,dict(self.r,kind='store',observed='2026-01-01T11:00'),
                        *[dict(self.r,kind='ad',ref=str(i),rub='15000') for i in range(5)]],self.t)

    def render(self):
        return page(self.db,self.t,root=self.root)

    def test_no_default(self):
        self.assertIn('Заполните rates.local.json',self.render())

    def test_finance(self):
        cfg=json.loads((ROOT/'config.json').read_text('utf8'))
        cfg.update(packaging=0,monitoring=0,shipping=0,sale_loss=0,urgent_loss=0,buyer_delivery=0)
        cfg.update(date='2026-01-01',source='test',retail={'SKU':1550000},freight=30000)
        (self.root/'rates.local.json').write_text(json.dumps({'Тюмень':cfg}),'utf8')
        self.assertIn('3 736,25',self.render())
        self.assertIn('Ждать цены · 1',self.render())
        ingest(self.db,[dict(self.r,kind='minutes',rub=15)],self.t)
        self.assertIn('Сегодня 15 из 120',self.render())
        self.assertNotIn('3 736,25',self.render())

    def test_cities(self):
        ingest(self.db,[dict(self.r,kind='ad',city='Новый Уренгой',ref=str(i),rub=9000) for i in range(5)],self.t)
        self.assertIn('Новый Уренгой · 5 · 9 000,00',self.render())
        self.assertIn('Тюмень · 5 · 15 000,00',self.render())

    def test_absence(self):
        ingest(self.db,[dict(self.r,kind='absent',rub='',observed='2026-01-01T11:48')],self.t)
        self.assertIn('товар недоступен',self.render())

class Pepper(unittest.TestCase):
    def setUp(self):
        import edge_import
        import pepper_match
        from desk import TZ
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=connect(self.root)
        self.addCleanup(self.db.close)
        self.t=datetime(2026,1,1,12)
        signal=dict(kind='signal',sku='SNV3S1000G',city='Тюмень',ref='promo',observed='2026-01-01T09:00',rub='5200')
        ingest(self.db,[signal,dict(signal,kind='store',observed='2026-01-01T11:00')],self.t)
        self.profile=dict(sku=signal['sku'],pepper_title='Kingston NV3 1 ТБ новый полный комплект')
        pepper_match.save(self.db,self.profile,self.t)
        cfg=json.loads((ROOT/'config.json').read_text('utf8'))
        shutil.copy(ROOT/'config.json',self.root)
        cfg.update(packaging=0,monitoring=0,shipping=0,sale_loss=0,urgent_loss=0,buyer_delivery=0)
        cfg.update(date='2026-01-01',source='test',retail={signal['sku']:1550000},freight=30000)
        (self.root/'rates.local.json').write_text(json.dumps({'Тюмень':cfg}),'utf8')
        stamp=self.t.replace(tzinfo=TZ).isoformat()
        titles=['SNV3S/1000G новый полный комплект']*5+[
            'Kingston NV3 1TB','SNV3S/2000G новый полный комплект',
            'SNV3S/1000G б/у полный комплект','SNV3S/1000G новый только диск']
        products={str(100000+i):dict(title=t,attrs={}) for i,t in enumerate(titles)}
        self.snap=dict(city='Тюмень',code='search',documentTime=1,observed_at=stamp,available_at=stamp,
                       entries=[[k,1500000] for k in products],products=products)
        self.archive=dict(schema='speculator.edge.v2',currency='RUB',unit='kopecks',snapshots=[self.snap])
        edge_import.ingest(self.db,self.archive,self.t.replace(tzinfo=TZ))

    def test_auto(self):
        body=page(self.db,self.t,root=self.root)
        self.assertIn('Edge принято 5 · проверить 1',body)
        self.assertIn('3 736,25',body)
        self.assertNotIn('3 736,25',page(self.db,datetime(2026,1,2,13),root=self.root))

    def test_price_conflict(self):
        import edge_import
        from desk import TZ
        self.snap['documentTime']=2
        self.snap['entries'][0][1]=100
        edge_import.ingest(self.db,self.archive,self.t.replace(tzinfo=TZ))
        self.assertIn('Edge принято 4',page(self.db,self.t,root=self.root))

    def test_parts(self):
        from edge_models import identify
        for title in ('чехол для iPhone 15 Pro 128GB','SNV3S/1000G 2TB','SA400S37/240G Kingston NV3'):
            self.assertIsNone(identify(title,{}))
        for title,model in [('iPhone15 Pro Max 128ГБ','iphone15promax'),('Lexar NM790 2TB','nm790'),
                            ('CT1000MX500SSD1','mx500'),('RTX4070Ti Super 16gb','rtx4070tisuper')]:
            self.assertEqual(identify(title,{})['model'],model)

    def test_stricter_config(self):
        (self.root/'config.json').write_text('{"confidence":1}',encoding='utf8')
        self.assertIn('Edge принято 0',page(self.db,self.t,root=self.root))

    def test_conflicting_profile(self):
        import pepper_match
        with self.assertRaises(ValueError):
            pepper_match.save(self.db,dict(self.profile,pepper_title='Kingston NV2 1TB'),self.t)

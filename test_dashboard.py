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

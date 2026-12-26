"""Synthetic 50-ID sample. Never use as real market evidence."""
from datetime import datetime,timedelta
from pathlib import Path
import tempfile
import json
import shutil
import unittest

import bridge
import desk
import dashboard
import edge_import
import pepper_match


class Ryzen50(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=desk.connect(self.root)
        self.addCleanup(self.db.close)
        self.clock=datetime(2026,12,26,7,10,tzinfo=desk.TZ)
        self.local=self.clock.replace(tzinfo=None)
        self.city='Тюмень'
        self.sku='AMD RYZEN 7 5700X'
        self.stamp=self.clock.replace(hour=5,minute=8).isoformat()
        bridge.pepper(self.db,dict(city=self.city,stamp=self.clock.replace(hour=5,minute=5).isoformat(),
            items=[dict(id='111111',title='Процессор AMD Ryzen 7 5700X CPU Socket AM4',amount=943300)]),self.clock)
        self.full='AMD Ryzen 7 5700X 100-100000926WOF AM4 новый BOX'
        titles=[self.full]*5+['R7 5700Х']*10+['Ryzen 7 5700X3D','ПК AMD Ryzen 7 5700X',
            'Комплект Ryzen 7 5700X + B550','Материнская плата Ryzen 7 5700X',
            'Ryzen 7 5700X не работает','Intel Core i5-12400F','Ryzen 5 5600X']*5
        products={str(900000+i):dict(title=t,attrs={}) for i,t in enumerate(titles)}
        self.snap=dict(city=self.city,code='МЕНИRYZEN 5700X',documentTime=1,observed_at=self.stamp,available_at=self.stamp,
            entries=[[k,1300000+i*10000] for i,k in enumerate(products)],products=products)
        self.payload=dict(schema='speculator.edge.v2',currency='RUB',unit='kopecks',snapshots=[self.snap])
        edge_import.ingest(self.db,self.payload,self.clock)
        shutil.copy(desk.ROOT/'config.json',self.root)
        self.rates=json.loads((self.root/'config.json').read_text('utf8'))
        self.rates.update(date='2026-12-26',source='test',retail={self.sku:1500000},freight=10000,
            packaging=1000,monitoring=500,shipping=2000,buyer_delivery=20000,sale_loss=500,urgent_loss=700)

    def render(self):
        return desk.page(self.db,self.local,token='test',root=self.root)

    def save_rates(self):
        (self.root/'rates.local.json').write_text(json.dumps({self.city:self.rates}),'utf8')

    def test_all_ids_and_financial_gate(self):
        self.assertIn('совпало 0 · проверить 15 · исключено 35',self.render())
        pepper_match.save(self.db,dict(sku=self.sku,pepper_title=self.full),self.local)
        self.assertIn('совпало 5 · проверить 10 · исключено 35',self.render())
        self.save_rates()
        self.assertNotIn('ROI/день',self.render())
        desk.ingest(self.db,[dict(kind='store',city=self.city,ref='P-111111',observed='2026-12-26T07:05',
                                  rub=9600,sku=self.sku)],self.local)
        body=self.render()
        for text in ['ROI/день','Предел','13 200,00','13 100,00','14 800,00','9 600,00','30 дн.','7 дн.']:
            self.assertIn(text,body)
        self.local+=timedelta(days=2)
        body=self.render()
        self.assertIn('вне текущего расчёта',body)
        self.assertNotIn('ROI/день',body)

    def test_costs(self):
        def calc():
            self.save_rates()
            return dashboard.calculate(self.root,dict(city=self.city,sku=self.sku),[1300000]*5,943300,0,self.local)
        self.rates.update(minutes=0)
        first,_=calc()
        self.assertIn('не определено',first['detail'])
        self.rates['monitoring']+=1000
        second,_=calc()
        for name,v in first['scenarios'].items():
            self.assertEqual(second['scenarios'][name]['E'],v['E']-1000)
        self.rates['shipping']=None
        self.assertIsNone(calc()[0])

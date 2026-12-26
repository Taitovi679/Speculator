import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import bridge
import desk
import edge_import
import edge_models
import signal_log


class Signals(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.now=desk.now()
        self.minute=(self.now-timedelta(minutes=10)).strftime(desk.FMT)
        self.stamp=(self.now-timedelta(minutes=10)).replace(tzinfo=desk.TZ).isoformat()
        self.city='Тюмень'
        self.sku='AMD RYZEN 7 5700X'
        self.cpu='Процессор AMD Ryzen 7 5700X CPU processor Socket AM4 (с ВБ кошельком)'
        self.other='Ватрушка тюбинг 100 см'

    def test_existing_database(self):
        with closing(sqlite3.connect(self.root/'observations.sqlite')) as db:
            db.executescript("""CREATE TABLE observations(kind,sku,city,ref,observed,amount,received);
                CREATE TABLE pepper_inbox(city,deal,stamp,minute,title,amount,sku);""")
            for ref,title,price in [('123450',self.other,167900),('123451',self.cpu,943300)]:
                db.execute('INSERT INTO pepper_inbox VALUES(?,?,?,?,?,?,?)',
                           (self.city,ref,self.stamp,self.minute,title,price,''))
            db.execute("INSERT INTO observations VALUES('signal',?,?,?,?,?,?)",
                       (self.sku,self.city,'P-123450',self.minute,167900,self.minute))
            db.commit()
        for _ in range(2):
            with closing(desk.connect(self.root)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM observations').fetchone()[0],2)
                self.assertEqual(db.execute('SELECT count(*) FROM signal_cancellations').fetchone()[0],1)
                self.assertEqual(db.execute('SELECT amount FROM source_events_utc').fetchone()[0],943300)
                records,cards=desk.diagnostic(db,self.now)
                self.assertEqual(len(cards),1)
                self.assertEqual(cards[0][2:5],['P-123451',self.minute.replace('T',' '),'9433.00'])
                self.assertIn('Найти на Авито',desk.page(db,self.now,token='test',root=self.root))
                with self.assertRaises(ValueError):
                    bridge.confirm(db,dict(deal='1',sku=self.sku),self.now)

    def test_auto_and_cancel(self):
        with closing(desk.connect(self.root)) as db:
            now=self.now.replace(tzinfo=desk.TZ)
            payload=dict(city=self.city,stamp=self.stamp,items=[dict(id='123451',amount=943300,title=self.cpu)])
            bridge.pepper(db,payload,now)
            row=db.execute('SELECT * FROM active_observations').fetchone()
            self.assertEqual(row['sku'],self.sku)
            titles=['R7 5700X','Райзен 7 5700Х','Ryzen 7 5700X3D',
                    'ПК Ryzen 7 5700X', 'Комплект Ryzen 7 5700X + B550','AMD Ryzen 7 5700X не рабочий']
            products={str(900000+i):dict(title=t,attrs={}) for i,t in enumerate(titles)}
            snap=dict(city=self.city,code='other',documentTime=1,observed_at=self.stamp,available_at=self.stamp,
                      entries=[[k,850000] for k in products],products=products)
            edge_import.ingest(db,dict(schema='speculator.edge.v2',currency='RUB',unit='kopecks',snapshots=[snap]),now)
            body=desk.page(db,self.now,token='test',root=self.root)
            self.assertIn('Edge принято 0 · проверить 2',body)
            self.assertNotIn('Ожидаемая прибыль по сценариям',body)
            with self.assertRaises(ValueError):
                edge_import.approve(db,3,self.sku,now)
            edge_import.approve(db,1,self.sku,now)
            self.assertEqual(desk.diagnostic(db,self.now)[1][0][8],1)
            key=json.dumps(signal_log.identity(row))
            signal_log.cancel(db,key,self.now)
            with self.assertRaises(ValueError):
                signal_log.cancel(db,key,self.now)
            self.assertEqual(bridge.pepper(db,payload,now),0)
            self.assertFalse(desk.diagnostic(db,self.now)[1])
            self.assertEqual(db.execute('SELECT count(*) FROM edge_history').fetchone()[0],6)

    def test_categories(self):
        for title in [self.other,'Материнская плата Ryzen 7 5700X','ПК R7 5700X',
                      'Ryzen 7 5700X3D','Ryzen 7 5700X + 16 GB','Шампунь','Ryzen 7 5700X RTX3060']:
            self.assertFalse(signal_log.compatible(title,self.sku),title)
        self.assertEqual(signal_log.auto_code('Процессор Core i5-12400F LGA1700'),'INTEL CORE I5-12400F')
        self.assertEqual(edge_models.identify('R7 5700X',{})['variant'],'am4')

    def test_strict_cpu_match(self):
        now=self.now.replace(tzinfo=desk.TZ)
        title='Intel Core i5-12400F BX8071512400F LGA1700 новый BOX'
        with closing(desk.connect(self.root)) as db:
            bridge.pepper(db,dict(city=self.city,stamp=self.stamp,items=[
                dict(id='123456',amount=930000,title=title)]),now)
            titles=[title]*5+[title.replace('BOX','OEM'),title.replace('новый','б/у'),
                              title.replace('12400F','12400'),title.replace('BX8071512400F','')]
            products={str(900000+i):dict(title=t,attrs={}) for i,t in enumerate(titles)}
            snap=dict(city=self.city,code='all',documentTime=1,observed_at=self.stamp,available_at=self.stamp,
                      entries=[[k,1200000] for k in products],products=products)
            edge_import.ingest(db,dict(schema='speculator.edge.v2',currency='RUB',unit='kopecks',snapshots=[snap]),now)
            self.assertEqual(desk.diagnostic(db,self.now)[1][0][8],5)
            self.assertIn('Edge принято 5 · проверить 1',desk.page(db,self.now,root=self.root))

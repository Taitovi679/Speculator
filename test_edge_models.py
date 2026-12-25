import tempfile
from pathlib import Path
import desk
import unittest
from datetime import datetime,timezone,timedelta

import edge_import
import edge_models as m


class Models(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db=desk.connect(Path(temp.name))
        self.addCleanup(self.db.close)
        self.now=datetime(2026,1,3,12,tzinfo=timezone.utc)

    def save(self,code,doc,prices,attrs=None,city='Тюмень',title='Kingston NV3 1 ТБ',hours=0):
        stamp=(self.now-timedelta(hours=hours)).isoformat()
        s=dict(city=city,code=code,documentTime=doc,observed_at=stamp,available_at=stamp,
               entries=list(prices.items()),profile=attrs or {},
               products={key:dict(attrs=attrs or {},title=title) for key in prices})
        edge_import.ingest(self.db,dict(schema='speculator.edge.v2',currency='RUB',unit='kopecks',snapshots=[s]),self.now)

    def test_normalize(self):
        x=m.identify('SSD M2 Kingston NV-3 1 ТБ NEW',{})
        self.assertEqual((x['model'],x['condition'],x['variant'],x['form']),('nv3','новый','1tb','m.2'))
        self.assertEqual(m.identify('Samsung 970 EVO Plus 500GB',{})['model'],'970evoplus')
        self.assertEqual(m.identify('Apple iPhone 15 Pro Max 256 ГБ',{})['model'],'iphone15promax')
        self.assertIsNone(m.identify('Kingston NV3 240GB 512GB',{}))
        self.assertIsNone(m.identify('Kingston NV3 1TB',{'model':'NV2'}))
        self.assertIsNone(m.identify('SSD 1TB',{}))

    def test_percentiles(self):
        self.assertEqual(m.stats([101,100]),[2,100,100,100,101,101])
        self.assertEqual(m.stats([100,200,300,400,500]),[5,100,140,200,300,400])

    def test_merge_and_asof(self):
        self.save('A',1,{'100001':100,'100002':200},hours=2)
        self.save('B',2,{'100001':150,'100003':300})
        self.save('C',3,{'100001':700},city='Новый Уренгой')
        self.assertEqual(m.summary(self.db,'Тюмень',['A','B'],self.now-timedelta(seconds=1))[1],0)
        data=dict(first='A',second='B',link_city='Тюмень')
        m.link(self.db,data)
        m.link(self.db,data)
        groups,n,_=m.summary(self.db,'Тюмень',['B','A'],self.now)
        self.assertEqual((n,groups[0][1][4]),(3,200))
        self.assertIn('A + B',m.overview(self.db,None))
        with self.assertRaises(ValueError):
            m.link(self.db,dict(data,second='C'))
        m.link(self.db,dict(first='A',second='B',unlink_city='Тюмень'))
        self.assertNotIn('A + B',m.overview(self.db,None))
        self.assertEqual(self.db.execute('SELECT count(*) FROM edge_history').fetchone()[0],5)

    def test_condition_kit_and_minimum(self):
        attrs=dict(sku='SKU',brand='Kingston',model='NV3',variant='1 TB',condition='новый',kit='коробка')
        self.save('A',1,{str(100000+i):100+i for i in range(5)},attrs)
        self.save('A',2,{'900001':300},dict(attrs,condition='бу'))
        self.save('A',3,{'900002':300},dict(attrs,kit='диск'))
        groups,n,_=m.summary(self.db,'Тюмень',['A'],self.now)
        self.assertEqual((len(groups),n),(3,7))
        self.assertIn('Сопоставимые',m.overview(self.db,None))

    def test_same_time_price_conflict_and_stale(self):
        self.save('A',1,{'100001':100})
        self.save('B',2,{'100001':200})
        self.save('B',3,{'100002':200},hours=25)
        self.assertEqual(m.summary(self.db,'Тюмень',['A','B'],self.now),([],1,1))

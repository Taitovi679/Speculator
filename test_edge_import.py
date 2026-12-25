import copy
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
import tempfile
import unittest

import desk
import edge_import


class ImportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = desk.connect(Path(tmp.name))
        self.addCleanup(self.db.close)
        self.clock = datetime(2026,1,1,10,tzinfo=timezone.utc)
        self.profile = dict(brand='Samsung',sku='S1',model='EVO',variant='1 TB',
                            condition='Новый',kit='Коробка',bus='NVMe')
        self.product = dict(attrs=self.profile.copy(),title='Samsung EVO 1 ТБ NVMe')
        self.snap = dict(city='Тюмень',code='SSD',documentTime=123,entries=[['123456',10001]],
                         observed_at='2026-01-01T09:00:10Z',available_at='2026-01-01T09:00:10Z',
                         products={'123456':self.product},profile=self.profile)
        self.data = dict(schema='speculator.edge.v2',currency='RUB',unit='kopecks',snapshots=[self.snap])

    def ingest(self):
        return edge_import.ingest(self.db,self.data,self.clock)

    def test_exact(self):
        self.assertEqual(self.ingest(),(1,1))
        self.assertEqual(self.ingest(),(0,0))
        ad = self.db.execute('SELECT * FROM observations').fetchone()
        self.assertEqual((ad['amount'],ad['observed'],ad['received']),(10001,'2026-01-01T14:00','2026-01-01T15:00'))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute('DELETE FROM edge_history')

    def test_old(self):
        self.snap.pop('products')
        self.snap.pop('profile')
        self.data['schema']='speculator.edge.v1'
        self.assertEqual(self.ingest(),(1,0))
        self.assertEqual(self.ingest(),(0,0))
        with self.assertRaises(ValueError):
            edge_import.approve(self.db,1,'S1',self.clock)

    def test_conflict(self):
        self.product['title']='Samsung 512 ГБ SATA'
        self.assertEqual(self.ingest(),(1,0))
        self.assertEqual(self.db.execute('SELECT status FROM edge_history').fetchone()[0],'rejected')
        with self.assertRaises(ValueError):
            edge_import.approve(self.db,1,'S1',self.clock)

    def test_unknown_requires_review(self):
        self.product['attrs'].pop('kit')
        self.assertEqual(self.ingest(),(1,0))
        with self.assertRaises(ValueError):
            edge_import.approve(self.db,1,'OTHER',self.clock)
        edge_import.approve(self.db,1,'S1',self.clock+timedelta(hours=1))
        self.assertEqual(self.db.execute('SELECT received FROM observations').fetchone()[0],'2026-01-01T16:00')
        self.assertIn('Подтверждено S1',desk.page(self.db,desk.now()))

    def test_rollback(self):
        self.data['snapshots'].append(dict(self.snap,documentTime=456,entries=[['555555',-1]]))
        with self.assertRaises(ValueError):
            self.ingest()
        for table in ('observations','edge_history'):
            self.assertEqual(self.db.execute('SELECT count(*) FROM '+table).fetchone()[0],0)

    def test_same_minute(self):
        second=copy.deepcopy(self.snap)
        second.update(documentTime=456,entries=[['123456',9999]],observed_at='2026-01-01T09:00:12Z',
                      available_at='2026-01-01T09:00:12Z')
        self.data['snapshots'].append(second)
        self.assertEqual(self.ingest(),(2,1))
        self.assertEqual(self.ingest(),(0,0))

    def test_redact(self):
        self.product['title']='Contact test@example.com'
        self.assertEqual(self.ingest(),(1,0))
        self.assertNotIn('example.com',str(list(self.db.iterdump())))

    def test_change_archived(self):
        self.ingest()
        self.snap['entries'][0][1]=100
        with self.assertRaises(ValueError):
            self.ingest()

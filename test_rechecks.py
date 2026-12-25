from datetime import datetime
import tempfile
from pathlib import Path
import unittest

import desk
import rechecks


class Repeat(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = desk.connect(Path(folder.name))
        self.addCleanup(self.db.close)
        self.clock = datetime(2026,1,3,12)

    def add(self, day, price, hour=10, **changes):
        item = dict(kind='ad', sku='SSD', city='Тюмень', ref='123456',
                    observed=f'2026-01-0{day}T{hour:02}:00', rub=price)
        desk.ingest(self.db,[item | changes],self.clock)

    def data(self):
        return list(rechecks.rows(self.db,self.clock))

    def test_replay_and_same_day(self):
        self.add(3,200)
        self.add(3,200)
        self.add(3,190,11)
        self.assertEqual(self.data()[0][5:],[1,'190.00','—','Один день'])

    def test_recheck_uses_last_price(self):
        self.add(2,200)
        self.add(2,180,11)
        self.add(3,160)
        self.assertEqual(self.data()[0][5:],[2,'160.00','-20.00','Два дня подряд'])
        self.assertIn('Два дня подряд',desk.page(self.db,self.clock))

    def test_missing_and_late(self):
        self.add(1,150)
        self.assertEqual(self.data()[0][-1],'Нужен новый снимок')
        self.assertFalse(list(rechecks.rows(self.db,datetime(2026,1,2,14))))
        self.add(3,110)
        self.assertEqual(self.data()[0][-2:],['—','Повтор после пропуска'])

    def test_grouping(self):
        self.add(1,150)
        self.add(2,150,city='Новый Уренгой')
        self.add(2,150,sku='SSD2')
        self.add(2,150,ref='987654')
        self.add(3,150,kind='signal')
        self.assertEqual([r[5] for r in self.data()],[1]*4)

import json
import shutil
import sqlite3
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from monitor import ROOT, run
from finance import expected,ceiling,model


class Demo(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        shutil.copytree(ROOT/'data',self.root/'data')
        for f in ('schema.sql','config.json'):
            shutil.copy(ROOT/f,self.root/f)
        self.rows=run(self.root)
        self.db=sqlite3.connect(self.root/'demo.sqlite')
        self.addCleanup(self.db.close)

    def test_cards(self):
        self.assertEqual(len(self.rows),13)
        self.assertEqual([x[3] for x in self.rows if x[2]=='стандарт'],
                         ['Проверить','Ждать цены','Проверить','Отклонить'])

    def test_import(self):
        self.assertEqual(run(self.root),self.rows)
        for t,n in [('facts',340),('runs',1),('decisions',12)]:
            self.assertEqual(self.db.execute('SELECT count(*) FROM '+t).fetchone()[0],n)

    def test_immutable(self):
        for sql in ["UPDATE facts SET payload='x'","DELETE FROM facts"]:
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(sql)

    def test_late(self):
        f=self.root/'data/listings.json'
        a=json.loads(f.read_text('utf-8'))
        a.append(dict(a[0],price=1,available_at='2026-12-26T06:59:00Z'))
        f.write_text(json.dumps(a),'utf-8')
        self.assertEqual(run(self.root),self.rows)

    def test_missed(self):
        f=self.root/'data/lots.csv'
        f.write_text(f.read_text('utf-8').replace('04:00:00','03:00:00'),'utf-8')
        self.assertEqual(run(self.root)[2][3],'Проверить')

    def test_control(self):
        self.assertEqual(expected(80250,-75000,0,D('.6'),0),18150)
        self.assertEqual(expected(80250,-75000,-115000,D('.6'),D('.1')),14150)
        self.assertEqual(ceiling(lambda c:500000-c>=max(100000,D('.2')*c),1000000),400000)
        for q in (0,1):
            self.assertEqual(expected(-5,-5,0,q,0),-5)
        for a,b in [(1,1),(-1,0),(0,-1)]:
            with self.assertRaises(ValueError):
                expected(1,2,3,a,b)

    def test_boundary(self):
        cfg=json.loads((self.root/'config.json').read_text('utf-8'))
        for c in (373625,373626):
            out=model(cfg,dict(freight=30000,retail=1550000),1500000,1490000,'стандарт','умеренный',c)
            self.assertEqual(out['E']>=out['target'],c==373625)

    def test_missing_tax(self):
        f=self.root/'config.json'
        f.write_text(json.dumps(dict(json.loads(f.read_text('utf-8')),tax=None)),'utf-8')
        self.assertEqual(run(self.root)[2][3],'Проверить')

    def test_invalid(self):
        f=self.root/'data/lots.csv'
        f.write_text(f.read_text('utf-8').replace('180000','-1'),'utf-8')
        with self.assertRaises(ValueError):
            run(self.root)
        self.assertIn('№1',(self.root/'quarantine.txt').read_text('utf-8'))

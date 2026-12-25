import json
import unittest
from catalog import match, audit, history, compare
from monitor import ROOT, pack, digest, decide


def read(name):
    return json.loads((ROOT/'data'/f'{name}.json').read_text('utf-8'))


class Catalog(unittest.TestCase):
    def setUp(self):
        self.p=read('products')[0]
        self.x=read('listings')[-1]
        self.rows=read('history')[:90]
        self.r=dict(self.rows[0],lot='A',old=1100000,detected='2026-12-26T04:00:00Z',
                    available_at='2026-12-26T06:01:00Z',checkout=180000,retail=1400000,
                    status='VERIFIED',freight=10000,observed_at='2026-12-26T06:00:00Z')

    def test_conflict(self):
        self.assertEqual(match(self.p,read('listings')[5])[0],'rejected')
        self.assertEqual(match(self.p,self.x)[0],'review')
        self.assertEqual(match(self.p,read('listings')[1])[0],'auto_ok')

    def test_window(self):
        for rows,level in [(self.rows,'A'),(self.rows[1:],'B'),(self.rows[-29:],'C'),
                           (self.rows[:81]+[self.rows[0]],'A'),(self.rows[:80],'C')]:
            self.assertEqual(history(rows,self.r)['level'],level)

    def test_no_future_or_current(self):
        extra=[dict(self.rows[-1],price=1,available_at='2026-12-26T06:02:00Z'),
               dict(self.rows[-2],price=1,promo='A')]
        self.assertEqual(history(extra,self.r)['windows'][7]['days'],0)

    def test_old(self):
        self.assertTrue(history(self.rows,dict(self.r,old=9999999))['suspicious'])
        self.assertIsNone(history([],self.r)['suspicious'])

    def test_gap(self):
        rows=[dict(x,promo='past') for x in self.rows[-3::2]]
        self.assertEqual(history(rows,self.r)['periods'],2)

    def test_manual(self):
        for t,expected in [('06:00:00','manual'),('06:02:00','review')]:
            label=dict(sku=self.p['sku'],id=self.x['id'],snapshot=self.x['observed_at'],
                       observed_at=self.x['observed_at'],available_at='2026-12-26T'+t+'Z',label='match')
            events={'p':('products',self.p),'l':('labels',label)}
            self.assertEqual(compare(events,self.r,[(0,0,'x',self.x)],.95)[0]['state'],expected)

    def test_insufficient_history(self):
        cfg=json.loads((ROOT/'config.json').read_text('utf-8'))
        events={digest(pack(x)):(k,x) for k,rows in [('products',[self.p]),('listing',read('listings')),
                 ('history',self.rows[1:])] for x in rows}
        d=decide(cfg,self.r,events,'стандарт')
        self.assertEqual(d['decision'],'Проверить')
        self.assertEqual(d['history']['level'],'B')
        self.assertIn('scenarios',d)

    def test_audit(self):
        self.assertEqual(audit(read('pairs'),.95),dict(n=300,tp=100,fp=0,fn=25,precision=1,recall=.8))

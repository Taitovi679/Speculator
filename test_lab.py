import unittest
from lab import LAB, BASE, case, grid, threshold, routes, crowd, sensitivity
from market import transport, competition, visibility, timeline, screen
from portfolios import stream, path


class Research(unittest.TestCase):
    def test_grid(self):
        rows,counts=grid(False)
        self.assertEqual(len(rows),1621)
        self.assertEqual(counts[BASE],[165,58,44,0])
        self.assertEqual(min(x[0] for x in rows[1:] if x[-1]),8500)

    def test_minimum(self):
        p=threshold(300000,BASE)
        for k in (p-1,p):
            m=case(300000,k)
            self.assertEqual(m['E']>=m['target'],k==p)

    def test_sensitivity(self):
        self.assertEqual(len(sensitivity()),8)
        self.assertEqual(sensitivity()[0][0],'Обычная реализация')

    def test_voyage(self):
        t=LAB['trip']
        self.assertEqual(transport(t,6),8)
        self.assertEqual(transport(t,7),22)
        for field in ('kg','litres'):
            self.assertEqual(len(routes(dict(t,**{field:100}))),2)

    def test_sale(self):
        self.assertEqual([x[0] for x in crowd()],[0,5,10,25,50])
        self.assertTrue(all(sum(x[4:7])==100 for x in crowd()))
        self.assertLess(crowd()[-1][-2],0)
        self.assertEqual(competition([100]*10,[95]*11),'критический')

    def test_gap(self):
        self.assertIsNone(visibility([['1'],None,[]],2))
        self.assertEqual(visibility([['1'],[],['1']],2),0)

    def test_repeat(self):
        days=[dict(date=f'2026-01-{i:02}',available=f'2026-01-{i:02}',complete=True,
                   ads=[dict(id=str(i),original='a',price=100)]) for i in range(1,16)]
        self.assertEqual(timeline(days,'2026-01-15')[1][0],[14,1,0,0,0])
        days[1]['complete']=False
        self.assertEqual(timeline(days,'2026-01-15')[1][0][3],1)

    def test_alert(self):
        def flag(p,e):
            return screen(dict(median=100,decision='ok',scenarios={'умеренный':dict(E=e,B=100)}),p)['decision']
        self.assertEqual(flag(30,0),'Проверить')
        self.assertEqual(flag(80,100),'Проверить')
        self.assertEqual(flag(31,99),'ok')

    def test_capital(self):
        batches=stream(2,'умеренный')
        for z in (0,.5,.99):
            v=path(batches,5000000,30,BASE,[z]*180)
            self.assertGreaterEqual(v[5],10000)
            self.assertGreaterEqual(v[7],15)
            self.assertGreater(v[10],0)
            self.assertEqual(v,path(batches,5000000,30,BASE,[z]*180))
        self.assertEqual(path(batches,5000000,0,BASE,[0]*180)[3],0)

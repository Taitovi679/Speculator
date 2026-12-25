import tempfile
import unittest
from datetime import datetime
from pathlib import Path
import desk
import feeds


class FeedTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        (self.root/'private').mkdir()
        self.file=self.root/'private'/'test.xml'
        self.xml=(desk.ROOT/'docs/example.xml').read_text('utf8')
        self.file.write_text(self.xml,'utf8')
        self.t=datetime(2026,1,1)
        self.data=dict(feed='test.xml',sku='demo-512',ref='lot',city='Тюмень')
        self.db=desk.connect(self.root)
        self.addCleanup(self.db.close)

    def inspect(self):
        return feeds.inspect(self.root,self.file.name,'DEMO-512',self.t)

    def test_preview(self):
        rows,html=feeds.review(self.data,self.root,self.t,'token')
        self.assertIsNone(rows)
        self.assertIn('12:00',html)
        self.assertIn('Старше суток',html)
        self.assertEqual(desk.diagnostic(self.db,self.t)[0],[])

    def test_changed(self):
        self.data['digest']=self.inspect()['digest']
        self.file.write_text(self.xml.replace('2499','2999'),'utf8')
        with self.assertRaises(ValueError):
            feeds.review(self.data,self.root,self.t,'token')

    def test_separate_price(self):
        self.data['digest']=self.inspect()['digest']
        rows,_=feeds.review(self.data,self.root,self.t,'token')
        self.assertEqual(desk.ingest(self.db,rows,self.t),1)
        self.assertEqual(desk.ingest(self.db,rows,self.t),0)
        desk.ingest(self.db,[dict(rows[0],kind='signal',observed='2025-01-01T10:00')],self.t)
        self.assertEqual(desk.diagnostic(self.db,self.t)[1][0][6],'Пропущено')
        self.assertIn('2 499,50',desk.page(self.db,self.t,root=self.root))

    def test_invalid(self):
        for text in [self.xml.replace('RUB','USD'),self.xml.replace('2025','2035'),
                     self.xml.replace('true','unknown'),self.xml.replace('2499.50','-1'),
                     self.xml.replace('DEMO-512','OTHER'),self.xml.replace('</offers>','<offer><vendorCode>DEMO-512</vendorCode></offer></offers>'),
                     '<!DOCTYPE test>'+self.xml]:
            self.file.write_text(text,'utf8')
            with self.assertRaises(ValueError):
                self.inspect()

    def test_path(self):
        with self.assertRaises(ValueError):
            feeds.inspect(self.root,'../test.xml','DEMO-512',self.t)

    def test_no_stock(self):
        self.file.write_text(self.xml.replace('true','false'),'utf8')
        self.assertEqual(self.inspect()['kind'],'catalog_out')

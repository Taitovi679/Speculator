import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from http.client import HTTPConnection
from urllib.parse import urlencode
from desk import connect,diagnostic,ingest,parse,serve,datetime,timedelta,FIELDS


class Desk(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=connect(self.root)
        self.addCleanup(self.db.close)
        self.t=datetime(2026,1,1,12)
        self.row=dict(kind='signal',sku='SKU',city='Тюмень',ref='A',observed='2026-01-01T09:00',rub='100,11')

    def test_pasted_rubles(self):
        for price in ['2990,50','2 990.5 ₽','2\u00a0990,50 руб.','2\u202f990,5₽','2990.50 RUB']:
            ingest(self.db,[dict(self.row,rub=price)],self.t)
        self.assertEqual(self.db.execute('SELECT amount FROM observations').fetchall()[0][0],299050)
        self.assertEqual(len(diagnostic(self.db,self.t)[0]),1)

    def test_amount_validation(self):
        for price in ['2 99','1 2 3','2990.999','-1','1,000.00','1 000–2 000 ₽','₽','']:
            with self.assertRaises(ValueError):
                ingest(self.db,[dict(self.row,rub=price)],self.t)
        self.assertEqual(ingest(self.db,[dict(self.row,kind='absent',rub='')],self.t),1)
        for price in ['30 ₽','0','30.1','1441','']:
            with self.assertRaisesRegex(ValueError,'минуты'):
                ingest(self.db,[dict(self.row,kind='minutes',rub=price)],self.t)

    def test_isolation(self):
        (self.root/'demo.sqlite').write_bytes(b'demo')
        self.assertEqual(diagnostic(self.db,self.t),([],[]))
        self.assertRaises(ValueError,ingest,self.db,[dict(self.row,observed='2026-01-01T12:01')],self.t)

    def test_batch(self):
        csv=';'.join(FIELDS)+'\n'+';'.join(self.row.values())
        self.assertEqual(ingest(self.db,parse(csv),self.t),1)
        self.assertEqual(ingest(self.db,parse(json.dumps([self.row])),self.t),0)
        self.assertRaises(ValueError,ingest,self.db,[dict(self.row,ref='B'),dict(self.row,rub='44')],self.t)
        self.assertEqual(len(diagnostic(self.db,self.t)[0]),1)

    def test_window(self):
        ingest(self.db,[self.row],self.t)
        def state():
            return diagnostic(self.db,self.t)[1][0][6]
        self.assertEqual(state(),'Пропущено')
        ingest(self.db,[dict(self.row,kind='store',observed='2026-01-01T11:11')],self.t)
        self.assertEqual(state(),'Пропущено')
        ingest(self.db,[dict(self.row,kind='absent',rub='',observed='2026-01-01T11:10')],self.t)
        self.assertEqual(state(),'Нет в наличии')

    def test_city(self):
        ads=[dict(self.row,kind='ad',ref=str(i),rub=i+1) for i in range(5)]
        ingest(self.db,[self.row,*ads,dict(ads[0],city='Новый Уренгой',ref='extra')],self.t)
        self.assertEqual(diagnostic(self.db,self.t)[1][0][8:10],[5,'3.00'])
        self.assertEqual(diagnostic(self.db,self.t+timedelta(days=1))[1][0][8],0)

    def test_http(self):
        with serve(self.root,0) as server:
            th=threading.Thread(target=server.serve_forever,daemon=True)
            th.start()
            try:
                c=HTTPConnection(*server.server_address,timeout=3)
                c.request('GET','/')
                token=re.search('name="token" value="(.*?)"',c.getresponse().read().decode())[1]
                for value,status in [('bad',403),(token,303)]:
                    c.request('POST','/',urlencode(dict(self.row,token=value)))
                    resp=c.getresponse()
                    self.assertEqual(resp.status,status)
                    resp.read()
                c.close()
                self.assertEqual(len(diagnostic(self.db,self.t.replace(year=2035))[0]),1)
            finally:
                server.shutdown()
                th.join()

    def test_idle_socket(self):
        import socket
        with serve(self.root,0) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                with socket.create_connection(server.server_address,timeout=3) as idle:
                    idle.sendall(b'GET / HTTP/1.1\r\n')
                    c=HTTPConnection(*server.server_address,timeout=3)
                    c.request('HEAD','/')
                    r=c.getresponse()
                    self.assertEqual((r.status,r.read()),(200,b''))
                    c.request('GET','/')
                    self.assertIn('Ключ подключения Edge',c.getresponse().read().decode())
                    c.close()
            finally:
                server.shutdown()

from datetime import datetime, timezone, timedelta
from http.client import HTTPConnection
from pathlib import Path
import json
import shutil
import tempfile
import threading
import unittest

import bridge
import desk


class Bridge(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        shutil.copy(desk.ROOT/'config.json',self.root)
        self.db=desk.connect(self.root)
        self.addCleanup(self.db.close)
        self.server=desk.serve(self.root,0)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever,args=(.01,),daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.stamp=(datetime.now(timezone.utc)-timedelta(minutes=3)).isoformat()
        self.item=dict(title='SSD SNV3S/1000G',amount=123456,id='123456')
        self.payload=dict(schema='pepper.local.v1',items=[self.item],city='Тюмень',stamp=self.stamp)

    def send(self,payload,status=200,origin='chrome-extension://'+'a'*32,key=None):
        c=HTTPConnection(*self.server.server_address,timeout=3)
        self.addCleanup(c.close)
        c.request('POST','/edge',json.dumps(payload),
                  {'Origin':origin,'Content-Type':'application/json','X-Speculator':key or bridge.key(self.root)})
        reply=c.getresponse()
        self.assertEqual(reply.status,status)
        if status==200:
            return json.loads(reply.read())['added']

    def test_auth(self):
        self.send(self.payload,403,key='invalid')
        self.send(self.payload,403,origin='https://pepper.ru')
        self.assertEqual(self.db.execute('select count(*) from observations').fetchone()[0],0)

    def test_pepper(self):
        self.assertEqual(self.send(self.payload),1)
        self.assertEqual(self.send(self.payload),0)
        self.item['amount']=99999
        self.payload['stamp']=datetime.now(timezone.utc).isoformat()
        self.assertEqual(self.send(self.payload),1)
        self.assertEqual([tuple(r) for r in self.db.execute('select sku,kind,amount from observations')],
                         [('SNV3S1000G','signal',123456)])
        self.assertEqual(self.db.execute('select count(*) from pepper_inbox').fetchone()[0],2)

    def test_review(self):
        self.item['title']='SSD Kingston NV3 1TB'
        self.send(self.payload)
        self.assertEqual(self.db.execute('select count(*) from observations').fetchone()[0],0)
        bridge.confirm(self.db,dict(deal='1',sku='SNV3S1000G'),desk.now())
        self.assertEqual(self.db.execute('select count(*) from observations').fetchone()[0],1)

    def test_invalid(self):
        self.payload['items'].append(dict(self.item,title='user@example.org',id='555555'))
        self.send(self.payload,400)
        self.assertEqual(self.db.execute('select count(*) from pepper_inbox').fetchone()[0],0)

    def test_avito(self):
        snapshot=dict(city='Тюмень',code='SSD',observed_at=self.stamp,available_at=self.stamp,
                      documentTime=1,entries=[['123456',525000]])
        payload=dict(schema='speculator.edge.v2',currency='RUB',unit='kopecks',snapshots=[snapshot])
        self.assertEqual(self.send(payload),1)
        self.assertEqual(self.send(payload),0)
        self.assertEqual(self.db.execute('select amount from edge_history').fetchone()[0],525000)

import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import Mock, patch

import desk
import monitora


class API(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = desk.connect(self.root)
        self.addCleanup(self.db.close)
        self.clock = datetime(2026,1,1,12)
        self.client = Mock()
        self.cfg = self.root/'monitora.local.json'
        self.cfg.write_text(json.dumps(dict(enabled=True,searches=[
            dict(run_id=42,city='Тюмень',keyword='SSD-512',sku='SSD-512')])))
        self.meta = dict(id=42,status='done',finishedAt='2026-01-01T06:00:00Z',
                         request=dict(kind='search',locations=[1],locationName='Тюмень'),
                         lastSnapshot=dict(number=1,scope='search'))
        self.row = dict(id='123456',title='SSD-512 demo',price=3499,seller='PRIVATE')
        self.page = dict(data=[self.row],nextCursor=None)

    def scan(self,*responses):
        self.client.get.side_effect = responses
        with redirect_stdout(StringIO()):
            return monitora.scan(self.root,self.db,self.clock,self.client)

    def test_pages_cache_and_privacy(self):
        self.assertEqual(self.scan(self.meta,dict(data=[self.row],nextCursor='a&b'),
                                   self.page,self.meta),0)
        self.assertIn('cursor=a%26b',self.client.get.call_args_list[2].args[0])
        self.assertNotIn('PRIVATE',str(list(self.db.iterdump())))
        page = desk.page(self.db,self.clock,token='demo',root=self.root)
        self.assertIn('3499.00',page)
        self.assertEqual(self.db.execute('SELECT count(*) FROM candidates').fetchone()[0],1)
        self.assertFalse(desk.diagnostic(self.db,self.clock)[0])
        self.assertEqual(self.scan(),0)
        self.clock += timedelta(minutes=16)
        self.assertEqual(self.scan(self.meta),0)
        self.assertEqual(self.client.get.call_count,5)

    def test_changed_snapshot(self):
        self.assertEqual(self.scan(self.meta,self.page,dict(self.meta,finishedAt='2026-01-01T06:20Z')),1)
        self.assertFalse(self.db.execute('SELECT * FROM candidates').fetchall())

    def test_partial_or_wrong_location(self):
        self.assertEqual(self.scan(dict(self.meta,status='partial')),1)
        self.clock += timedelta(minutes=16)
        self.meta['request']['locationName']='Москва'
        self.assertEqual(self.scan(self.meta),1)
        self.assertEqual(self.client.get.call_count,2)

    def test_persistent_stop(self):
        self.assertEqual(self.scan(monitora.Stop(429)),1)
        self.clock += timedelta(days=2)
        self.assertEqual(self.scan(),1)
        self.assertEqual(self.client.get.call_count,1)

    def test_get_only(self):
        with patch('monitora.HTTPSConnection') as conn:
            for status in (401,403,429):
                conn.return_value.getresponse.return_value.status = status
                with self.assertRaises(monitora.Stop):
                    monitora.Client('test').get('42')
                self.assertEqual(conn.return_value.request.call_args.args,('GET','/api/v1/runs/42'))
                self.assertEqual(conn.call_args.args,('app.monitora.ru',))

    def test_disabled(self):
        self.cfg.write_text('{"enabled":false}')
        self.assertEqual(self.scan(),0)
        self.client.get.assert_not_called()

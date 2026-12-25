import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import android_push
import desk
import push_reader


class Push(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = desk.connect(self.root)
        self.addCleanup(self.db.close)
        self.folder = self.root/'private'/'push'
        self.folder.mkdir(parents=True)
        self.rules = json.loads((desk.ROOT/'push.example.json').read_text('utf8'))['rules']
        self.n = dict(packageName='com.avito.android',when='2026-01-03 12:00:15',
                      title='SSD-512',content='3 599 ₽ https://www.avito.ru/city/cat/ssd_123456789?secret=private',
                      id=999999,tag='private',lines=[])
        self.clock = datetime(2026,1,5)

    def transfer(self,*notes):
        android_push.export(notes,self.rules,self.folder)
        return push_reader.scan(self.root,self.db,self.clock)

    def test_roundtrip(self):
        for _ in range(2):
            self.assertEqual(self.transfer(self.n),0)
        rows = self.db.execute('SELECT * FROM candidates').fetchall()
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]['ref'],rows[0]['amount']),('123456789',359900))
        self.assertFalse(desk.diagnostic(self.db,self.clock)[0])
        self.assertIn('avito-push',desk.page(self.db,self.clock,token='demo',root=self.root))
        self.assertNotIn('private',next(self.folder.iterdir()).read_text('utf8'))
        self.assertNotIn('private',str(list(self.db.iterdump())))

    def test_missing_fields_never_use_notification_id(self):
        self.transfer(dict(self.n,content='3000 руб.'),dict(self.n,content='https://avito.ru/x_1234567'))
        self.assertEqual(self.db.execute('SELECT count(*) FROM push_events').fetchone()[0],2)
        self.assertFalse(self.db.execute('SELECT * FROM candidates').fetchall())
        self.assertIn('Вне расчёта',desk.page(self.db,self.clock,root=self.root))

    def test_wrong_package_multiple_prices_and_links(self):
        self.transfer(dict(self.n,packageName='fake'),dict(self.n,lines=['500 ₽']),
                      dict(self.n,lines=['https://avito.ru/x_4567890']))
        self.assertFalse(list(self.folder.iterdir()))

    def test_corruption(self):
        (self.folder/('a'*64+'.json')).write_bytes(b'{}')
        self.assertEqual(self.transfer(),1)

    def test_future(self):
        self.assertEqual(self.transfer(dict(self.n,when='2030-01-01 10:00:00')),1)
        self.assertFalse(self.db.execute('SELECT * FROM push_events').fetchall())

    def test_disabled_default(self):
        with patch('android_push.subprocess.check_output') as call, patch('sys.argv',['android_push.py']), \
             patch.object(Path,'read_text',return_value='{"enabled":false}'):
            with self.assertRaises(SystemExit):
                android_push.main()
            call.assert_not_called()

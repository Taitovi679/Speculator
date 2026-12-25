import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path

import collector
import desk


class Collection(unittest.TestCase):
    clock = datetime(2025, 1, 1, 17)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = desk.connect(self.root)
        self.addCleanup(self.db.close)
        self.log = StringIO()
        self.run_scan()
        self.pepper = self.root/'private/pepper/input.csv'
        self.avito = self.root/'private/avito/input.json'
        self.example = (desk.ROOT/'docs/pepper.example.csv').read_bytes()
        self.ad = json.loads((desk.ROOT/'docs/avito.example.json').read_text('utf8'))[0]

    def run_scan(self):
        with redirect_stdout(self.log):
            return collector.scan(self.root, self.clock)

    def test_examples_and_replay(self):
        self.pepper.write_bytes(self.example)
        self.avito.write_text(json.dumps([self.ad]))
        for _ in range(2):
            self.assertEqual(self.run_scan(), 0)
        records, cards = desk.diagnostic(self.db, self.clock)
        self.assertEqual(len(records), 2)
        self.assertEqual(cards[0][6], 'Проверить сейчас')
        self.assertEqual(cards[0][8], 1)
        self.assertEqual([r[1] for r in collector.status(self.db)], ['1/1','1/1'])
        self.assertIn('1/1', desk.page(self.db, self.clock, root=self.root))
        event = self.db.execute("SELECT * FROM source_events_utc WHERE kind='signal'").fetchone()
        self.assertEqual(event['amount'], 300050)
        self.assertEqual(event['observed_at'], '2025-01-01T10:00:00Z')
        self.assertEqual(event['available_at'], '2025-01-01T12:00:00Z')
        self.assertFalse(desk.diagnostic(self.db, self.clock.replace(hour=16))[0])

    def test_rollback_and_repair(self):
        self.avito.write_text(json.dumps([self.ad, dict(self.ad, price_rub=1)]))
        self.pepper.write_bytes(self.example)
        self.assertEqual(self.run_scan(), 1)
        self.assertEqual(len(desk.diagnostic(self.db,self.clock)[0]), 1)
        self.avito.write_text(json.dumps([self.ad]))
        self.assertEqual(self.run_scan(), 0)
        self.assertEqual(list(collector.status(self.db))[1][1], '1/2')

    def test_reject_extra_data(self):
        self.avito.write_text(json.dumps([dict(self.ad, phone='private-number')]))
        self.assertEqual(self.run_scan(), 1)
        self.assertNotIn('private-number', self.log.getvalue() + str(list(self.db.iterdump())))

    def test_bad_rows(self):
        for change in (dict(observed_at='2025-01-01T10:00'), dict(city='Москва'),
                       dict(observed_at='2030-01-01T10:00Z'), dict(price_rub=-1),
                       dict(price_rub=True), dict(ad_id='')):
            self.avito.write_text(json.dumps([dict(self.ad, **change)]))
            self.assertEqual(self.run_scan(), 1)
        self.assertFalse(desk.diagnostic(self.db,self.clock)[0])

    def test_wrong_channel_and_temporary_files(self):
        self.avito.with_suffix('.part').write_bytes(b'bad')
        self.assertEqual(self.run_scan(), 0)
        self.avito.with_suffix('.csv').write_bytes(self.example)
        self.assertEqual(self.run_scan(), 1)

    def test_two_cities(self):
        self.avito.write_text(json.dumps([self.ad, dict(self.ad, city='Новый Уренгой')]))
        self.assertEqual(self.run_scan(), 0)
        self.assertEqual(len(desk.diagnostic(self.db,self.clock)[0]), 2)

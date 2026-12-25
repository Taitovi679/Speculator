import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime
from email.message import EmailMessage
from io import StringIO
from pathlib import Path

import alerts
import collector
import desk


def message(source='pepper', text='3 499,50 ₽', domain=None, html=False):
    mail = EmailMessage()
    mail['From'] = 'test@' + (domain or source+'.ru')
    mail['To'] = 'personal@example.org'
    mail['Subject'] = 'SSD-512'
    mail['Date'] = 'Mon, 02 Jun 2025 09:00:00 +0300'
    url = 'https://www.' + source + '.ru/' + (
        'deals/example-123456' if source == 'pepper' else 'city/category/example_123456789')
    mail.set_content(f'<a href="{url}?id=test">{text}</a>' if html else f'{text} {url}',
                     subtype='html' if html else 'plain')
    return mail.as_bytes()


class MailTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = desk.connect(self.root)
        self.addCleanup(self.db.close)
        self.clock = datetime(2025,6,2,12)
        cfg = json.loads((desk.ROOT/'alerts.example.json').read_text('utf8'))
        for source in cfg:
            cfg[source].update(enabled=True,path=str(self.root/source))
        self.config = self.root/'alerts.local.json'
        self.config.write_text(json.dumps(cfg))
        self.pepper = self.root/'pepper'
        self.pepper.touch()
        self.avito = self.root/'avito'/'cur'
        self.avito.mkdir(parents=True)

    def scan(self):
        with redirect_stdout(StringIO()):
            return collector.scan(self.root,self.clock)

    def test_arrival_and_replay(self):
        self.assertEqual(self.scan(),0)
        self.pepper.write_bytes(b'From test Mon Jun 2 09:00:00 2025\n'+message())
        (self.avito/'item').write_bytes(message('avito',html=True))
        for _ in range(2):
            self.assertEqual(self.scan(),0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM candidates').fetchone()[0],2)
        self.assertEqual(self.db.execute('SELECT count(*) FROM mail_log').fetchone()[0],2)
        self.assertFalse(desk.diagnostic(self.db,self.clock)[0])
        page = desk.page(self.db,self.clock,token='demo',root=self.root)
        for word in ('3499.50','123456789','2025-06-02T11:00','Сверено с оригиналом'):
            self.assertIn(word,page)
        self.assertNotIn('personal@example.org',str(list(self.db.iterdump())))

    def test_fail_closed(self):
        for i,raw in enumerate([message('avito',domain='notavito.ru'),message('avito','100 ₽ и 200 ₽'),
                                message('avito','без цены'),message(),b'bad']):
            (self.avito/str(i)).write_bytes(raw)
        self.assertEqual(self.scan(),0)
        self.assertIn('0/5',list(alerts.status(self.db))[1])
        self.assertFalse(self.db.execute('SELECT * FROM candidates').fetchall())

    def test_disabled(self):
        self.config.unlink()
        self.assertEqual(self.scan(),0)
        self.assertFalse(list(alerts.status(self.db)))

    def test_missing_folder(self):
        self.pepper.unlink()
        self.assertEqual(self.scan(),1)

    def test_untrusted_link(self):
        for link in ('https://avito.ru.example.org/item_1234567','https://avito.ru@evil.org/item_1234567'):
            self.assertIsNone(alerts.identify(link,'avito'))

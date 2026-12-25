import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from edge_probe import probe, target, TERMS


class EdgeProbe(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cfg = dict(enabled=True,free_automated_access_confirmed=True,permission_basis='fixture',
                        search_url='https://www.avito.ru/tyumen?q=demo', interval_seconds=86400)
        self.sleep = Mock()

    def check(self, cfg, fetch):
        return probe(None,self.folder,cfg,Mock(),fetch,self.sleep)

    def test_default_only_terms(self):
        fetch = Mock(return_value=(200,'REVIEW_REQUIRED',{}))
        self.assertEqual(self.check({},fetch),2)
        fetch.assert_called_once_with(None,TERMS)
        self.sleep.assert_not_called()

    def test_stop_across_launches(self):
        fetch = Mock(return_value=(429,'STOP_HTTP',{}))
        for _ in range(2):
            self.assertEqual(self.check(self.cfg,fetch),2)
        self.assertEqual(fetch.call_count,1)
        self.sleep.assert_not_called()

    def test_second_check(self):
        fetch = Mock(side_effect=[(200,'SEARCH',{'123456':100}),(200,'SEARCH',{'123456':200})])
        self.assertEqual(self.check(self.cfg,fetch),0)
        self.sleep.assert_called_once_with(86400)
        self.assertEqual(len(list(self.folder.glob('snapshot*'))),2)

    def test_missing_id(self):
        fetch = Mock(side_effect=[(200,'SEARCH',{'123456':100}),(200,'SEARCH',{'234567':200})])
        self.assertEqual(self.check(self.cfg,fetch),2)

    def test_config(self):
        for change in (dict(search_url='https://www.avito.ru.evil.org/tyumen'),
                       dict(interval_seconds=30),dict(permission_basis=''),
                       dict(free_automated_access_confirmed=False)):
            with self.assertRaises(ValueError):
                target(self.cfg | change)

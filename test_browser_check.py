import unittest
from browser_check import classify


class BrowserPolicy(unittest.TestCase):
    def test_denial(self):
        for code in (403,429):
            self.assertEqual(classify(code,'Условия использования Авито'),'STOP_HTTP')
        self.assertEqual(classify(200,'Доступ ограничен'),'STOP_CHALLENGE')

    def test_no_automatic_approval(self):
        self.assertEqual(classify(200,'Условия использования Авито'),'REVIEW_REQUIRED')
        self.assertEqual(classify(200,''),'UNVERIFIED_PAGE')
        self.assertEqual(classify(302,''),'NO_TERMS')

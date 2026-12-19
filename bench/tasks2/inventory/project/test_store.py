import unittest
from models import Item
from store import Store
from report import report


class StoreTest(unittest.TestCase):
    def test_add_merges(self):
        s = Store()
        s.add(Item('a1', 'чай', 2, 100.0))
        s.add(Item('a1', 'чай', 3, 100.0))
        self.assertEqual(s.items['a1'].qty, 5)

    def test_remove_too_much(self):
        s = Store()
        s.add(Item('a1', 'чай', 1, 100.0))
        with self.assertRaises(ValueError):
            s.remove('a1', 2)

    def test_report_total(self):
        s = Store()
        s.add(Item('b2', 'кофе', 1, 300.0))
        self.assertTrue(report(s).endswith('Итого: 300.00'))


if __name__ == '__main__':
    unittest.main()

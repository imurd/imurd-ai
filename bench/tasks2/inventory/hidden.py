import unittest
from models import Item
from store import Store
from report import report


def filled():
    s = Store()
    s.add(Item('c3', 'сок', 5, 10.0, category='напитки'))
    s.add(Item('a1', 'чай', 2, 100.0, category='напитки'))
    s.add(Item('b2', 'хлеб', 1, 50.0, category='выпечка'))
    s.add(Item('d4', 'губка', 3, 20.0))
    return s


class Hidden(unittest.TestCase):
    def test_default_category(self):
        self.assertEqual(Item('x', 'y', 1, 1.0).category, 'прочее')

    def test_categories(self):
        self.assertEqual(filled().categories(), ['выпечка', 'напитки', 'прочее'])

    def test_by_category(self):
        self.assertEqual([i.sku for i in filled().by_category('напитки')], ['a1', 'c3'])
        self.assertEqual(filled().by_category('нет такой'), [])

    def test_report(self):
        lines = report(filled()).splitlines()
        self.assertEqual(lines[0], '[выпечка]')
        self.assertIn('b2 хлеб 1 50.00', lines)
        self.assertIn('Подытог: 50.00', lines)
        start = lines.index('[напитки]')
        self.assertEqual(lines[start + 1:start + 4], ['a1 чай 2 100.00', 'c3 сок 5 10.00', 'Подытог: 250.00'])
        self.assertIn('[прочее]', lines)
        self.assertEqual(lines[-1], 'Итого: 360.00')


if __name__ == '__main__':
    unittest.main()

import unittest
from report import total_by_city, skipped

ROWS = [
    {'city': '  тула ', 'amount': '1 234,50'},
    {'city': 'ТУЛА', 'amount': '0.5'},
    {'city': '', 'amount': '100'},
    {'city': 'Орёл', 'amount': 'нет данных'},
    {'city': 'орёл', 'amount': '10'},
    {'city': 'Тверь', 'amount': ''},
]


class Hidden(unittest.TestCase):
    def test_totals(self):
        self.assertEqual(total_by_city(ROWS), {'Тула': 1235.0, 'Орёл': 10.0})

    def test_skipped(self):
        self.assertEqual(list(skipped(ROWS)), [3, 4, 6])


if __name__ == '__main__':
    unittest.main()

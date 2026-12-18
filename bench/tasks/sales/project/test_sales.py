import unittest
import sales

ROWS = [
    {'date': '2026-01-01', 'product': 'чай', 'qty': 2, 'price': 100.0},
    {'date': '2026-01-02', 'product': 'кофе', 'qty': 1, 'price': 300.0},
]


class SalesTest(unittest.TestCase):
    def test_total(self):
        self.assertEqual(sales.total_revenue(ROWS), 500.0)


if __name__ == '__main__':
    unittest.main()

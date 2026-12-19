import unittest
from report import total_by_city


class Report(unittest.TestCase):
    def test_totals(self):
        rows = [{'city': 'Тула', 'amount': '10.5'}, {'city': 'Тула', 'amount': '2'}]
        self.assertEqual(total_by_city(rows), {'Тула': 12.5})


if __name__ == '__main__':
    unittest.main()

import unittest
from decimal import Decimal
import money


class Money(unittest.TestCase):
    def test_format(self):
        self.assertEqual(money.format_rub(1234567.5), '1 234 567,50 ₽')

    def test_vat(self):
        self.assertEqual(money.with_vat(100), Decimal('120.00'))

    def test_convert(self):
        self.assertEqual(money.convert(90, 'RUB', 'USD'), Decimal('1.00'))


if __name__ == '__main__':
    unittest.main()

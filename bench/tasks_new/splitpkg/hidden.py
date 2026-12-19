import importlib
import os
import unittest
from decimal import Decimal


class Hidden(unittest.TestCase):
    def test_package_layout(self):
        self.assertTrue(os.path.isdir('money') and os.path.isfile(os.path.join('money', '__init__.py')))
        self.assertFalse(os.path.isfile('money.py'))
        for name, attrs in {'format': ['format_rub'], 'vat': ['VAT', 'with_vat', 'vat_part'],
                            'currency': ['RATES', 'convert'], 'core': ['to_decimal', 'round_money']}.items():
            module = importlib.import_module('money.' + name)
            for attr in attrs:
                self.assertTrue(hasattr(module, attr), f'money.{name}.{attr}')

    def test_old_imports(self):
        from money import format_rub, with_vat, vat_part, convert, round_money, to_decimal, RATES, VAT
        self.assertEqual(vat_part(120), Decimal('20.00'))
        self.assertEqual(convert(98, 'RUB', 'EUR'), Decimal('1.00'))
        self.assertEqual(round_money('2.005'), Decimal('2.01'))
        self.assertEqual(VAT, Decimal('0.20'))
        self.assertIn('USD', RATES)

    def test_negative(self):
        from money import format_rub
        self.assertEqual(format_rub(-1500), '-1 500,00 ₽')
        self.assertEqual(format_rub(-0.5), '-0,50 ₽')
        self.assertEqual(format_rub(999), '999,00 ₽')


if __name__ == '__main__':
    unittest.main()

import unittest
import sales

ROWS = [
    {'date': '1', 'product': 'чай', 'qty': 2, 'price': 100.0},
    {'date': '2', 'product': 'кофе', 'qty': 1, 'price': 300.0},
    {'date': '3', 'product': 'чай', 'qty': 1, 'price': 100.0},
    {'date': '4', 'product': 'сок', 'qty': 5, 'price': 10.0},
]
EXPECTED = {'чай': 300.0, 'кофе': 300.0, 'сок': 50.0}
NAMES = ('revenue_by_product', 'report_by_product', 'product_report', 'sales_by_product', 'products_report',
         'report', 'product_revenue', 'revenue_per_product', 'products_revenue', 'sales_report')


def pairs(result):
    if isinstance(result, dict):
        return list(result.items())
    out = []
    for item in result:
        if isinstance(item, dict):
            name = item.get('product') or item.get('name')
            value = next(item[k] for k in ('revenue', 'total', 'sum', 'amount') if k in item)
            out.append((name, value))
        else:
            out.append((item[0], item[1]))
    return out


class Hidden(unittest.TestCase):
    def test_report(self):
        fn = next((getattr(sales, n) for n in NAMES if callable(getattr(sales, n, None))), None)
        self.assertIsNotNone(fn, 'нет функции отчёта')
        result = pairs(fn(ROWS))
        self.assertEqual({k: round(v, 2) for k, v in result}, EXPECTED)
        values = [v for _, v in result]
        self.assertTrue(values == sorted(values) or values == sorted(values, reverse=True))

"""Money helpers used across the shop: formatting, VAT and currency conversion."""
from decimal import Decimal, ROUND_HALF_UP

RATES = {'RUB': Decimal('1'), 'USD': Decimal('90'), 'EUR': Decimal('98')}
VAT = Decimal('0.20')


def to_decimal(value):
    return Decimal(str(value))


def round_money(value):
    return to_decimal(value).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def format_rub(value):
    amount = round_money(value)
    whole, frac = f'{amount:.2f}'.split('.')
    groups = []
    while whole:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    return ' '.join(groups) + ',' + frac + ' ₽'


def with_vat(value):
    return round_money(to_decimal(value) * (1 + VAT))


def vat_part(value_with_vat):
    v = to_decimal(value_with_vat)
    return round_money(v - v / (1 + VAT))


def convert(value, src, dst):
    return round_money(to_decimal(value) * RATES[src] / RATES[dst])

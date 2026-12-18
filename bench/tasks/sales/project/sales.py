"""Sales from a CSV file with columns date,product,qty,price."""
import csv


def load(path):
    """Rows as dicts with qty as int and price as float."""
    with open(path, encoding='utf-8', newline='') as f:
        return [dict(r, qty=int(r['qty']), price=float(r['price'])) for r in csv.DictReader(f)]


def total_revenue(rows):
    """Sum of qty * price over all rows."""
    return round(sum(r['qty'] * r['price'] for r in rows), 2)

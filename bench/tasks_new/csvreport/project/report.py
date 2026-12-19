import csv


def load(path):
    with open(path, encoding='utf8', newline='') as f:
        return list(csv.DictReader(f))


def total_by_city(rows):
    out = {}
    for r in rows:
        out[r['city']] = out.get(r['city'], 0) + float(r['amount'])
    return out

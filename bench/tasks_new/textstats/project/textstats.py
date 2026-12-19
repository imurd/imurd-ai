"""Word statistics of a text file."""
import argparse
import re
import sys
from collections import Counter


def words(text):
    return re.findall(r"[а-яёa-z]+", text.lower())


def stats(text):
    w = words(text)
    return {'words': len(w), 'unique': len(set(w))}


def main(argv=None):
    ap = argparse.ArgumentParser(description='Статистика слов')
    ap.add_argument('file')
    args = ap.parse_args(argv)
    with open(args.file, encoding='utf8') as f:
        s = stats(f.read())
    print(f"слов: {s['words']}, уникальных: {s['unique']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())

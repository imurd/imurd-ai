import unittest
import wordstat

TEXT = 'Кот и пёс. Кот спит, пёс бегает, кот ест. И всё.'
NAMES = ('top_words', 'most_common_words', 'most_common', 'frequent_words', 'top', 'most_frequent_words',
         'most_frequent', 'common_words', 'top_n_words')


def call(fn, n):
    try:
        return list(fn(TEXT, n))
    except TypeError:
        return list(fn(TEXT))[:n]


class Hidden(unittest.TestCase):
    def test_top(self):
        fn = next((getattr(wordstat, n) for n in NAMES if callable(getattr(wordstat, n, None))), None)
        self.assertIsNotNone(fn, 'нет функции')
        result = call(fn, 3)
        names = [r[0] if isinstance(r, (tuple, list)) else r for r in result]
        self.assertEqual(names[0], 'кот')
        self.assertEqual(set(names[1:3]), {'и', 'пёс'})
        if isinstance(result[0], (tuple, list)):
            self.assertEqual(result[0][1], 3)

import unittest
import textstats


class Stats(unittest.TestCase):
    def test_counts(self):
        self.assertEqual(textstats.stats('Мама мыла раму. Мама!'), {'words': 4, 'unique': 3})


if __name__ == '__main__':
    unittest.main()

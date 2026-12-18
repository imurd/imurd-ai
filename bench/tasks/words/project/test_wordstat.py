import unittest
import wordstat


class WordsTest(unittest.TestCase):
    def test_count(self):
        self.assertEqual(wordstat.count_words('Мама мыла раму.'), 3)


if __name__ == '__main__':
    unittest.main()

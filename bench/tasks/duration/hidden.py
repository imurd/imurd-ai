import unittest
from timeparse import parse_duration


class Hidden(unittest.TestCase):
    def test_values(self):
        for text, seconds in [('1h30m', 5400), ('45s', 45), ('2h', 7200), ('1h2m3s', 3723), ('90m', 5400), (' 10m ', 600)]:
            self.assertEqual(parse_duration(text), seconds, text)

    def test_invalid(self):
        for text in ('', 'abc', '10', 'h', '1x'):
            with self.assertRaises(ValueError, msg=repr(text)):
                parse_duration(text)

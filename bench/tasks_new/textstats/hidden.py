import contextlib
import io
import json
import os
import tempfile
import unittest
import textstats

TEXT = 'б а в а б а г'


def run(*args):
    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False, encoding='utf8') as f:
        f.write(TEXT)
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            try:
                code = textstats.main([f.name, *args])
            except SystemExit as e:
                code = e.code
    finally:
        os.unlink(f.name)
    return code, out.getvalue()


class Hidden(unittest.TestCase):
    def test_top_words(self):
        self.assertEqual([tuple(p) for p in textstats.top_words(TEXT, 3)], [('а', 3), ('б', 2), ('в', 1)])

    def test_top_cli(self):
        code, out = run('--top', '2')
        lines = out.strip().splitlines()
        self.assertIn(code, (0, None))
        self.assertEqual(lines[-2:], ['а: 3', 'б: 2'])

    def test_json(self):
        code, out = run('--json', '--top', '1')
        data = json.loads(out)
        self.assertEqual(data['words'], 7)
        self.assertEqual(data['unique'], 4)
        self.assertEqual(data['top'], [['а', 3]])
        code, out = run('--json')
        self.assertNotIn('top', json.loads(out))

    def test_bad_top(self):
        code, _ = run('--top', '0')
        self.assertNotIn(code, (0, None))


if __name__ == '__main__':
    unittest.main()

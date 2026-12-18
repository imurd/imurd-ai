import json, tempfile, unittest
from pathlib import Path
import config


class Hidden(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def load(self, data):
        path = Path(self.dir.name) / 'c.json'
        path.write_text(json.dumps(data), encoding='utf-8')
        return config.load_config(path)

    def test_valid(self):
        self.assertEqual(self.load({'host': 'localhost', 'port': 8080})['host'], 'localhost')

    def test_port(self):
        for bad in ({'host': 'x'}, {'host': 'x', 'port': 'abc'}, {'host': 'x', 'port': 0}, {'host': 'x', 'port': 70000}):
            with self.assertRaisesRegex(ValueError, 'port', msg=str(bad)):
                self.load(bad)

    def test_host(self):
        for bad in ({'port': 80}, {'host': '', 'port': 80}, {'host': 5, 'port': 80}):
            with self.assertRaisesRegex(ValueError, 'host', msg=str(bad)):
                self.load(bad)

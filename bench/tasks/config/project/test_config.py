import json, tempfile, unittest
from pathlib import Path
import config


class ConfigTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def write(self, data):
        path = Path(self.dir.name) / 'f.json'
        path.write_text(json.dumps(data), encoding='utf-8')
        return path

    def test_users(self):
        with self.assertRaisesRegex(ValueError, 'name'):
            config.load_users(self.write([{'name': ''}]))

    def test_config(self):
        self.assertEqual(config.load_config(self.write({'host': 'x', 'port': 80}))['port'], 80)


if __name__ == '__main__':
    unittest.main()

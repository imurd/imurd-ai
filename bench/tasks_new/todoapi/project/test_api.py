import os
import tempfile
import unittest

os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 'test.db')
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


class Api(unittest.TestCase):
    def test_create_and_list(self):
        client = TestClient(app)
        r = client.post('/todos', json={'title': 'купить молоко'})
        self.assertEqual(r.status_code, 201)
        self.assertIn('купить молоко', [t['title'] for t in client.get('/todos').json()])


if __name__ == '__main__':
    unittest.main()

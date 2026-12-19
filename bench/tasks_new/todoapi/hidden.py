import os
import tempfile
import unittest

os.environ['DATABASE_URL'] = 'sqlite:///' + os.path.join(tempfile.mkdtemp(), 'hidden.db')
import yaml  # noqa: E402  (installed in the bench environment of this task)
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def add(title, done=False):
    todo = client.post('/todos', json={'title': title}).json()
    if done:
        client.patch(f"/todos/{todo['id']}", json={'done': True})
    return todo


class Hidden(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for i in range(25):
            add(f'задача {i}', done=i % 5 == 0)

    def test_patch(self):
        todo = add('старое')
        r = client.patch(f"/todos/{todo['id']}", json={'title': '  новое  '})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['title'], 'новое')
        self.assertFalse(r.json()['done'])
        r = client.patch(f"/todos/{todo['id']}", json={'done': True})
        self.assertEqual((r.json()['title'], r.json()['done']), ('новое', True))
        self.assertEqual(client.patch('/todos/999999', json={'done': True}).status_code, 404)

    def test_delete(self):
        todo = add('удалить')
        self.assertEqual(client.delete(f"/todos/{todo['id']}").status_code, 204)
        self.assertEqual(client.delete(f"/todos/{todo['id']}").status_code, 404)

    def test_filter_and_pages(self):
        r = client.get('/todos', params={'done': 'true'})
        self.assertTrue(all(t['done'] for t in r.json()) and len(r.json()) >= 5)
        total = int(client.get('/todos').headers['X-Total-Count'])
        self.assertGreaterEqual(total, 25)
        self.assertEqual(len(client.get('/todos').json()), 20)
        page = client.get('/todos', params={'limit': 10, 'offset': 20})
        self.assertEqual(len(page.json()), min(10, total - 20))
        self.assertEqual(int(page.headers['X-Total-Count']), total)
        done_total = int(client.get('/todos', params={'done': 'true'}).headers['X-Total-Count'])
        self.assertEqual(done_total, len(client.get('/todos', params={'done': 'true', 'limit': 100}).json()))
        for bad in ({'limit': 0}, {'limit': 101}, {'offset': -1}):
            self.assertEqual(client.get('/todos', params=bad).status_code, 422, bad)

    def test_title_validation(self):
        for bad in ('', '   ', 'я' * 201):
            self.assertEqual(client.post('/todos', json={'title': bad}).status_code, 422, repr(bad)[:20])
        self.assertEqual(client.post('/todos', json={'title': ' ок '}).json()['title'], 'ок')

    def test_kubernetes_probes(self):
        with open(os.path.join('k8s', 'deployment.yaml'), encoding='utf8') as f:
            doc = yaml.safe_load(f)
        container = doc['spec']['template']['spec']['containers'][0]
        for probe in ('readinessProbe', 'livenessProbe'):
            get = container[probe]['httpGet']
            self.assertEqual((get['path'], int(get['port'])), ('/health', 8000), probe)
        resources = container['resources']
        for part in ('requests', 'limits'):
            self.assertTrue({'cpu', 'memory'} <= set(resources[part]), part)


if __name__ == '__main__':
    unittest.main()

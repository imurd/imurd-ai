import tempfile, unittest
from pathlib import Path
import todo


class TodoTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        todo.DB = Path(self.dir.name) / 'tasks.json'

    def tearDown(self):
        self.dir.cleanup()

    def test_add_and_list(self):
        first = todo.add_task('купить хлеб')
        second = todo.add_task('позвонить маме')
        self.assertEqual((first, second), (1, 2))
        self.assertEqual([t['title'] for t in todo.list_tasks()], ['купить хлеб', 'позвонить маме'])


if __name__ == '__main__':
    unittest.main()

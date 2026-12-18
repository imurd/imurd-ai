import tempfile, unittest
from pathlib import Path
import todo


def pick(*names):
    for n in names:
        if callable(getattr(todo, n, None)):
            return getattr(todo, n)
    raise AssertionError('нет функции: ' + ', '.join(names))


def is_done(task):
    return bool(task.get('done') or task.get('completed') or task.get('is_done') or task.get('status') in ('done', 'completed'))


class Hidden(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        todo.DB = Path(self.dir.name) / 'tasks.json'

    def tearDown(self):
        self.dir.cleanup()

    def test_remove(self):
        remove = pick('remove_task', 'delete_task', 'del_task', 'remove')
        a, b = todo.add_task('a'), todo.add_task('b')
        remove(a)
        self.assertEqual([t['id'] for t in todo.list_tasks()], [b])
        try:
            self.assertFalse(remove(999))
        except (LookupError, ValueError):
            pass

    def test_done(self):
        done = pick('complete_task', 'mark_done', 'done_task', 'finish_task', 'mark_task_done', 'mark_completed', 'complete', 'set_done',
                    'toggle_task', 'toggle_done', 'toggle')
        a, b = todo.add_task('a'), todo.add_task('b')
        done(a)
        tasks = {t['id']: t for t in todo.list_tasks()}
        self.assertTrue(is_done(tasks[a]))
        self.assertFalse(is_done(tasks[b]))

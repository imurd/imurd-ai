"""Simple task list stored in a JSON file."""
import json
from pathlib import Path

DB = Path('tasks.json')


def _load():
    return json.loads(DB.read_text(encoding='utf-8')) if DB.exists() else []


def _save(tasks):
    DB.write_text(json.dumps(tasks, ensure_ascii=False, indent=2), encoding='utf-8')


def add_task(title):
    """Add a task and return its id."""
    tasks = _load()
    task_id = max((t['id'] for t in tasks), default=0) + 1
    tasks.append({'id': task_id, 'title': title})
    _save(tasks)
    return task_id


def list_tasks():
    """All tasks in the order they were added."""
    return _load()

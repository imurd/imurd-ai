"""Settings of the service."""
import json


def load_users(path):
    """List of users. Each user needs a name; a clear ValueError names the bad field."""
    with open(path, encoding='utf-8') as f:
        users = json.load(f)
    for i, user in enumerate(users):
        if not isinstance(user.get('name'), str) or not user['name']:
            raise ValueError(f'users[{i}].name: нужна непустая строка')
    return users


def load_config(path):
    """Service settings: host (string) and port (1-65535)."""
    with open(path, encoding='utf-8') as f:
        return json.load(f)

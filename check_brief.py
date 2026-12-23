import check_support

check_support.isolate()
import asyncio
import tempfile
import sys
import json
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager
import core
import work
import projects
import brief

prompts = []


class Model(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status":"ok"}')

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = body["messages"][-1]["content"]
        prompts.append(body)
        if "AGENTS.md" in text and "Напиши файл" in text:
            answer = "```markdown\n## Назначение\nСписок дел\n## Проверка\npython -m unittest\n```"
        elif "уточняющих вопросов" in text:
            answer = 'Вот вопросы:\n[{"q":"Как назвать функцию удаления?","default":"remove_task(task_id)"},{"q":"Что вернуть, если задачи нет?","default":"False"}]'
        else:
            answer = "## Цель\nУдаление задач\n## Что сделать\n1. remove_task(task_id)"
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"choices": [{"message": {"content": answer}}]}).encode())


class FakeServer:
    log = None

    def alive(self):
        return True

    def stop(self):
        pass


async def main(t):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    core.URL = f"http://127.0.0.1:{srv.server_address[1]}"
    core.ROOT = t
    brief.BRIEFS = t / "briefs"
    manager.STATE = core.STATE = t / "state.json"
    core.DB = t / "db"
    work.PREF = t / "prefs"
    work.RUNS = t / "jobs"
    m = t / "cache/models--a--b/snapshots/abc/m.gguf"
    m.parent.mkdir(parents=True)
    m.write_bytes(b"GGUF")
    core.CFG["cache"] = str(t / "cache")
    core.CFG["server"] = str(t / "llama-server.exe")
    Path(core.CFG["server"]).touch()
    projects.state_path = lambda: t / "last.json"
    src = t / "todo"
    src.mkdir()
    (src / "todo.py").write_text('def add_task(title):\n    """Return id."""\n')
    (src / "test_todo.py").write_text("import unittest\n")
    (src / ".env").write_text("SECRET=1")
    d = brief.digest(src)
    assert (
        "todo.py" in d
        and "add_task" in d
        and "SECRET" not in d
        and d.index("test_todo.py ---") < d.index("todo.py ---")
    ), d
    app = manager.Manager()
    async with app.run_test(size=(140, 60)) as p:
        w = app.w
        await p.pause(0.5)
        app.s = FakeServer()
        app.s.active = app.selection()
        app.running_args = core.PROFILES[app.s.active[2]]
        w("src").value = str(src)
        await p.pause(0.2)
        assert not w("brief").text and not w("qa").display
        await app.dispatch("describe")
        assert w("brief").text.startswith("## Назначение") and "```" not in w("brief").text, w("brief").text
        assert brief.load_brief(src).startswith("## Назначение")
        w("jobtext").load_text("сделай удаление задач")
        await app.dispatch("clarify")
        # the model's answer is only a hint: an empty field stays open for the agent
        assert (
            w("qa").display
            and w("a0").value == ""
            and "remove_task(task_id)" in w("a0").placeholder
            and not w("q2").display
        ), app.lastmsg
        await app.dispatch("acceptqa")
        assert w("a0").value == "remove_task(task_id)" and w("a1").value == "False"
        w("a0").value = ""
        w("a1").value = "None"
        await app.dispatch("compose")
        assert w("jobtext").text.startswith("## Цель") and not w("qa").display, app.lastmsg
        last = prompts[-1]["messages"][-1]["content"]
        assert (
            "сделай удаление задач" in last
            and "Что вернуть, если задачи нет? — None" in last
            and "## Назначение" in last
        )
        assert "Как назвать функцию удаления? — на усмотрение агента" in last and "главнее уточнений" in last
        assert all(x["chat_template_kwargs"] == {"enable_thinking": False} for x in prompts)
        # the saved brief comes back when the project is selected again, and lands in the copy only
        w("src").value = ""
        await p.pause(0.1)
        w("src").value = str(src)
        await p.pause(0.1)
        assert w("brief").text.startswith("## Назначение")
        w("jobtext").load_text("")
        w("template").value = "4"
        await p.pause(0.3)
        assert (
            w("jobtext").text.startswith("Объясни")
            and w("access").value == "read"
            and not isinstance(w("template").value, str)
        )
        w("template").value = "0"
        await p.pause(0.3)
        assert (
            w("jobtext").text.startswith("Объясни")
            and "Найди и исправь" in w("jobtext").text
            and w("access").value == "dev"
        )
        print("brief PASS")
    from unittest.mock import patch

    with patch("work.shutil.which", return_value="x"):
        folder = work.prepare(src, "m", "http://x", 4096, "dev", "task", lambda m: None, "no", "## Назначение\n")
    assert (folder / "AGENTS.md").read_text(encoding="utf8") == "## Назначение\n" and not (src / "AGENTS.md").exists()
    assert "AGENTS.md" not in work.changes(folder)
    print("prepare PASS")
    srv.shutdown()


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d).resolve()))

# the 'Проверка' section of a generated AGENTS.md holds the commands found in the project, not the model's guess
with tempfile.TemporaryDirectory() as d:
    src = Path(d)
    (src / "test_a.py").write_text("")
    text = brief.with_checks("# P\n## Проверка\n`make test`\n## Нельзя\n- `x.py`\n", src)
    assert "make test" not in text and "- `python -m unittest discover`" in text, text
    assert text.index("## Проверка") < text.index("## Нельзя") and work.protected(text) == ["x.py"], text
    assert work.project_checks(src, text) == ["python -m unittest discover"]
    (src / "test_a.py").unlink()
    assert work.project_checks(src, brief.with_checks("# P\n", src)) == []
    print("brief checks PASS")

# a plan is a JSON list of steps; garbage falls back to the task as one step
from unittest.mock import patch as _patch

with tempfile.TemporaryDirectory() as d:
    with _patch.object(
        brief, "ask", return_value='Вот план:\n["Убедись, что тесты есть", "Добавь функцию parse в app.py"]'
    ):
        assert brief.plan("задача", "# P", Path(d)) == ["Сделай так: тесты есть", "Добавь функцию parse в app.py"]
    with _patch.object(brief, "ask", return_value="не понял"):
        assert brief.plan("задача", "# P", Path(d)) == ["задача"]
    print("plan PASS")

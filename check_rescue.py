import check_support

check_support.isolate()
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import work
import rescue
import brief
import preview

ACCEPT = """Тесты:
```python
import unittest
class Accept(unittest.TestCase):
    def test_add(self):
        import calc
        self.assertEqual(calc.add(2,3),5)
```"""
ANALYSIS = '{"why":"add вычитает вместо сложения","steps":["Исправь add в calc.py: верни a+b"]}'

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d)
    work.RUNS = t / "jobs"
    # The fake agent gets add wrong until it is given a step of the analysis.
    (t / "bin").mkdir()
    check_support.script(
        t / "bin/fake.py",
        "from pathlib import Path\njob=Path('LOCALAI_JOB.md').read_text(encoding='utf8')\n"
        "Path('calc.py').write_text('def add(a,b):return '+('a+b' if 'Сейчас выполни шаг 1' in job else 'a-b')+'\\n')\nprint('готово')\n",
        "opencode",
    )
    os.environ["PATH"] = str(t / "bin") + os.pathsep + os.environ["PATH"]
    src = t / "calc"
    src.mkdir()
    (src / "calc.py").write_text("def add(a,b):return 0\n")
    abort = threading.Event()
    log = lambda m: None
    asked = []

    def fake(messages, *a):
        asked.append(messages[0]["content"])
        if "Выпиши все требования" in messages[0]["content"]:
            return '["add складывает два числа","add(2,3) возвращает 5"]'
        return ANALYSIS if "три раза" in messages[0]["content"] else ACCEPT

    brief.ask = fake

    folder = work.prepare(
        src,
        "m",
        "http://x",
        16384,
        "dev",
        "Сделай add в calc.py, которая складывает два числа",
        log,
        test="project",
        accept=True,
    )
    assert (folder / rescue.ACCEPT_PY).is_file() and "def test_add" in (folder / rescue.ACCEPT_PY).read_text(
        encoding="utf8"
    )
    # First the requirements from the task alone, then a check for each of them with the project in view.
    assert "складывает" in asked[0] and "calc.py" in asked[1] and "2. add(2,3) возвращает 5" in asked[1], asked[:2]
    card = (folder.parent / "accept.txt").read_text(encoding="utf8")
    assert "требований 2" in card and "1) add складывает два числа" in card, card
    assert rescue.requirements("t", lambda m, *a: "не список") == [] and rescue.requirements(
        "t", lambda m, *a: '["a",3,""]'
    ) == ["a"]
    rules = json.loads((folder.parent / "opencode.json").read_text(encoding="utf8"))["permissions"]
    assert dict(action="edit", resource=rescue.ACCEPT_PY, effect="deny") in rules, (
        "the agent may not change the acceptance check"
    )
    print("acceptance written PASS")

    stats = {}
    r = rescue.recover(folder, "Сделай add в calc.py", "dev", "project", abort, log, stats)
    assert r.startswith("После разбора неудачи (шаг 1 из 1)") and stats["tests"] is True, (r, stats)
    assert stats["why"] == "add вычитает вместо сложения" and stats["attempts"] == 4, stats
    assert "a-b" in asked[-1] and "AssertionError" in asked[-1], "the analysis sees the edits and the failed check"
    patch = work.changes(folder)
    assert "calc.py" in patch and rescue.ACCEPT_PY not in (folder.parent / "changes.patch").read_text(
        encoding="utf8"
    ), "the acceptance check never reaches the project"
    print("recovery PASS")

    # An unusable analysis gives the error of the first run.
    brief.ask = lambda m, *a: "не знаю"
    (src / "AGENTS.md").write_text('## Проверка\n`python -c "raise SystemExit(3)"`\n', encoding="utf8")
    folder = work.prepare(src, "m", "http://x", 16384, "dev", "task", log, test="project")
    try:
        rescue.recover(folder, "task", "dev", "project", abort, log, {})
        raise AssertionError("failure passed")
    except ValueError as e:
        assert "трёх попыток" in str(e), e
    # Without checks there is no failure to analyse and no acceptance check is asked for.
    stats = {}
    rescue.recover(folder, "task", "dev", "no", abort, log, stats)
    assert "why" not in stats
    (src / "AGENTS.md").unlink()
    print("no analysis PASS")

    # What the model writes is used only when it is a check of the right kind.
    one = t / "one"
    one.mkdir()
    (one / "a.py").write_text("x=1\n")
    assert rescue.write_accept(one, "t", lambda m, *a: "```python\ndef broken(:\n```") == ""
    assert rescue.write_accept(one, "t", lambda m, *a: "print(1)") == ""
    npm = t / "npm"
    npm.mkdir()
    (npm / "package.json").write_text('{"scripts":{"dev":"vite"}}')
    assert rescue.kind(npm, "страница") is None
    empty = t / "empty"
    empty.mkdir()
    assert rescue.kind(empty, "Сделай страницу с кнопкой") == "page" and rescue.kind(empty, "Напиши скрипт") is None
    assert rescue.write_accept(empty, "страница", lambda m, *a: "console.log(1)") == ""
    assert rescue.analyse("t", one, "out", lambda m, *a: '{"why":"x","steps":"шаг"}') == ("x", [])
    # A fence the model never closed, and an answer cut off at the token limit (seen on the bench: 180 lines cut mid-if).
    assert (
        rescue.fence("```javascript\nconsole.log(1);\n") == "console.log(1);"
        and rescue.fence("```js\nx=1\n```") == "x=1"
    )
    assert (
        rescue.write_accept(
            empty, "страница", lambda m, *a: '```javascript\nif(!document.body)console.error("ACCEPT FAIL: x");\n'
        )
        == rescue.ACCEPT_JS
    )
    assert (empty / rescue.ACCEPT_JS).read_text(encoding="utf8").startswith("if(")
    (empty / rescue.ACCEPT_JS).unlink()
    assert (
        rescue.write_accept(
            empty, "страница", lambda m, *a: '```javascript\ntry{ if (x) {console.error("ACCEPT FAIL: x");\n  if ('
        )
        == ""
    )
    assert not rescue.script_ok("function f(){ if (")
    print("model answers PASS")

    # A page that misses a requirement goes back to the agent with what the acceptance script found.
    if preview.browser():
        site = t / "jobs" / "page"
        (site / "project").mkdir(parents=True)
        (site / "project" / "index.html").write_text("<html><body><h1>Привет</h1></body></html>", encoding="utf8")
        (site / "project" / rescue.ACCEPT_JS).write_text(
            'if(!document.querySelector("button"))console.error("ACCEPT FAIL: нет кнопки");', encoding="utf8"
        )
        code, out = work.page_errors(site, log)
        assert code == 1 and "нет кнопки" in out and rescue.ACCEPT_JS in out, out
        (site / "project" / "index.html").write_text("<html><body><button>Жми</button></body></html>", encoding="utf8")
        assert work.page_errors(site, log) == (0, "")
        # A broken acceptance script is left out: the agent cannot change it.
        (site / "project" / rescue.ACCEPT_JS).write_text("if (", encoding="utf8")
        assert work.page_errors(site, log) == (0, "")
        print("page acceptance PASS")
print("ALL PASS")

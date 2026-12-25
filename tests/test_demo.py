import subprocess
import sys
import types

import console
import starters
import work


def test_the_demo_fails_its_checks_until_fixed(tmp_path):
    folder, task = starters.demo(tmp_path)
    assert work.project_checks(folder) == ["python -m unittest"]
    assert task
    run = lambda: subprocess.run([sys.executable, "-m", "unittest"], cwd=folder, capture_output=True)  # noqa: E731
    assert run().returncode != 0
    calc = folder / "calc.py"
    calc.write_text(calc.read_text().replace("    return sum", "    if not values:\n        return 0\n    return sum"))
    assert run().returncode == 0
    assert starters.demo(tmp_path)[0].name == "demo-2"


def test_the_demo_is_offered_once_and_only_after_a_yes(monkeypatch, tmp_path):
    runs, answers = [], iter([False])
    monkeypatch.setattr(console.ui, "confirm", lambda text, default: next(answers))
    monkeypatch.setattr(console, "solve", lambda session, source, task, demo: runs.append((source, demo)))
    monkeypatch.setattr(console.starters, "home", lambda: tmp_path)
    session = types.SimpleNamespace(prefs={})
    console.offer_demo(session)
    console.offer_demo(session)
    assert session.prefs["demo_asked"] and runs == []
    answers, session = iter([True]), types.SimpleNamespace(prefs={})
    monkeypatch.setattr(console, "ask", lambda text: "")
    console.offer_demo(session)
    assert runs == [(tmp_path / "demo", True)]


def test_the_demo_shows_the_edited_lines_and_enter_applies_them(monkeypatch, tmp_path, capsys):
    folder = tmp_path / "job" / "demo"
    folder.mkdir(parents=True)
    (folder.parent / "changes.patch").write_text(
        "diff --git a/calc.py b/calc.py\nindex 1..2 100644\n--- a/calc.py\n+++ b/calc.py\n"
        "@@ -8,2 +8,4 @@\n def average(values):\n+    if not values:\n+        return 0\n     return sum\n"
    )
    applied = []
    monkeypatch.setattr(console.work, "changes", lambda f: "calc.py | 2 ++")
    monkeypatch.setattr(console.work, "apply_patch", lambda root: applied.append(root) or (tmp_path / "src", None))
    monkeypatch.setattr(console, "ask", lambda text: "")
    console.offer_changes(folder, tmp_path / "src", demo=True)
    out = capsys.readouterr().out
    assert "  calc.py\n  +    if not values:\n  +        return 0\n" in out and "@@" not in out
    assert applied == [folder.parent]
    console.offer_changes(folder, tmp_path / "src")
    assert applied == [folder.parent] and "if not values" not in capsys.readouterr().out

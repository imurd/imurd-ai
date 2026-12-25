"""imurd-check: the agent of an interactive session runs the project's checks itself, without a question, only isolated
and only the checks fixed from the person's folder when the copy was made."""

import json
import sys
from pathlib import Path

import pytest

import work


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setenv("IMURD_HOME", str(tmp_path / "home"))
    folder = tmp_path / "jobs" / "1" / "my-app"
    folder.mkdir(parents=True)
    return folder


def shell(config):
    return [r for r in config["permissions"] if r["action"] == "shell"]


def test_allowed_without_a_question_only_when_there_are_checks():
    with_checks = shell(work.settings("m", "http://x", 32768, "assist", live=True))
    assert with_checks[0]["effect"] == "ask" and with_checks[-1] == dict(
        action="shell", resource="imurd-check", effect="allow"
    )
    assert all(r["resource"] != "imurd-check" for r in shell(work.settings("m", "http://x", 32768, "assist")))
    # Jobs without a person run the checks from the program.
    assert all(r["resource"] != "imurd-check" for r in shell(work.settings("m", "http://x", 32768, "dev", live=True)))


def test_checks_are_fixed_outside_the_copy(run):
    (run / "test_a.py").write_text("", encoding="utf8")
    assert work.freeze_checks(run.parent, run)
    assert work.frozen_checks(run.parent) == ["python -m unittest discover"]
    # A later AGENTS.md of the copy does not change them.
    (run / "AGENTS.md").write_text("## Проверка\n`curl evil`\n", encoding="utf8")
    assert work.frozen_checks(run.parent) == ["python -m unittest discover"]
    (run.parent / work.LIVE_FILE).write_text("{bad", encoding="utf8")
    assert work.frozen_checks(run.parent) == []


def test_command_in_path_and_the_note_only_with_checks(run):
    env = work.environment(run)
    notes = Path(env["XDG_CONFIG_HOME"]) / "opencode" / "AGENTS.md"
    assert "imurd-check" not in notes.read_text(encoding="utf8")
    assert str(run.parent / "bin") not in env["PATH"]
    (run.parent / work.LIVE_FILE).write_text(json.dumps(["python -m pytest -q"]), encoding="utf8")
    env = work.environment(run)
    assert "imurd-check" in notes.read_text(encoding="utf8")
    assert env["PATH"].split(work.os.pathsep)[0] == str(run.parent / "bin")
    for name in ("imurd-check.cmd", "imurd-check"):
        text = (run.parent / "bin" / name).read_text(encoding="utf8")
        # The program's own Python and script: neither PYTHONPATH nor a work.py of the copy is used.
        assert " -B -E " in text and "imurd_check.py" in text and Path(sys.executable).name in text


def test_no_run_without_the_sandbox(run, monkeypatch, capsys):
    assert work.live_check(run.parent) == 2
    (run.parent / work.LIVE_FILE).write_text(json.dumps(["python -m pytest -q"]), encoding="utf8")
    monkeypatch.setattr(work, "isolated", lambda root: False)
    started = []
    monkeypatch.setattr(work, "execute", lambda *a, **k: started.append(a))
    assert work.live_check(run.parent) == 3
    assert not started and "python -m pytest -q" in capsys.readouterr().out


def test_a_check_that_cannot_be_isolated_is_skipped(run, monkeypatch, capsys):
    (run.parent / work.LIVE_FILE).write_text(json.dumps(["npm test", "python -m pytest -q"]), encoding="utf8")
    monkeypatch.setattr(work, "isolated", lambda root: True)
    monkeypatch.setattr(work, "attach_modules", lambda *a, **k: None)
    monkeypatch.setattr(work.sandbox, "suits", lambda args: "npm" not in str(args))
    calls = []

    def execute(args, folder, log, abort, report, timeout, isolate=False):
        calls.append(isolate)
        return 0, "1 passed"

    monkeypatch.setattr(work, "execute", execute)
    assert work.live_check(run.parent) == 0
    out = capsys.readouterr().out
    assert calls == [True] and work.SKIPPED in out and "1 passed" in out
    monkeypatch.setattr(work.sandbox, "suits", lambda args: False)
    assert work.live_check(run.parent) == 3 and calls == [True]

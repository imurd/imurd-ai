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


def allowed(config):
    return [r["resource"] for r in shell(config) if r["effect"] == "allow"]


def test_allowed_without_a_question_only_when_there_are_checks():
    with_checks = shell(work.settings("m", "http://x", 32768, "assist", live=True))
    assert with_checks[0]["effect"] == "ask" and "imurd-check" in allowed({"permissions": with_checks})
    assert "imurd-check" not in allowed(work.settings("m", "http://x", 32768, "assist"))
    # A job runs its tests through imurd-check, isolated, and no longer as the commands themselves.
    job = allowed(work.settings("m", "http://x", 32768, "dev", "project", checks=["pytest"], live=True))
    assert "imurd-check" in job and "pytest" not in job
    assert "pytest" in allowed(work.settings("m", "http://x", 32768, "dev", "project", checks=["pytest"]))


def test_reading_and_deleting_in_every_mode_that_edits():
    for mode in ("assist", "dev"):
        rules = allowed(work.settings("m", "http://x", 32768, mode))
        assert {"ls -la", "git log", "python --version", "imurd-rm"} <= set(rules)
        # Whole commands only: a * would pass a redirect into a file outside the copy.
        assert not any("*" in r for r in rules)
    assert "imurd-rm" not in allowed(work.settings("m", "http://x", 32768, "read"))


def test_imurd_rm_deletes_only_listed_files_inside_the_copy(tmp_path, capsys):
    root = tmp_path / "run"
    folder = root / "project"
    (folder / "pkg").mkdir(parents=True)
    for name in ["old.py", "pkg/gone.py", "AGENTS.md", "keep.py"]:
        (folder / name).write_text("x", encoding="utf8")
    outside = tmp_path / "secret.txt"
    outside.write_text("x", encoding="utf8")
    (folder / ".imurd-delete").write_text(
        "old.py\n./pkg\\gone.py\n# a comment\n\n../secret.txt\n" + str(outside) + "\nAGENTS.md\nmissing.py\npkg\n",
        encoding="utf8",
    )
    assert work.remove_listed(root) == 1
    assert not (folder / "old.py").exists() and not (folder / "pkg" / "gone.py").exists()
    assert outside.exists() and (folder / "AGENTS.md").exists() and (folder / "keep.py").exists()
    assert (folder / "pkg").is_dir() and not (folder / ".imurd-delete").exists()
    out = capsys.readouterr().out
    assert out.count("Удалён ") == 2 and out.count("Не удалён ") == 5
    assert work.remove_listed(root) == 2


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
    monkeypatch.setattr(work.sandbox, "suits", lambda args, folder=None: "npm" not in str(args))
    calls = []

    def execute(args, folder, log, abort, report, timeout, isolate=False):
        calls.append(isolate)
        return 0, "1 passed"

    monkeypatch.setattr(work, "execute", execute)
    assert work.live_check(run.parent) == 0
    out = capsys.readouterr().out
    assert calls == [True] and work.SKIPPED in out and "1 passed" in out
    monkeypatch.setattr(work.sandbox, "suits", lambda args, folder=None: False)
    assert work.live_check(run.parent) == 3 and calls == [True]


def test_a_second_probe_gets_its_folder_again(tmp_path):
    import sandbox

    folder = tmp_path / "sandbox-probe"
    (tmp_path / sandbox.GRANTS).write_text(json.dumps([[str(folder), "M"], [str(tmp_path / "x"), "M"]]))
    sandbox.forget(tmp_path, folder)
    assert json.loads((tmp_path / sandbox.GRANTS).read_text()) == [[str(tmp_path / "x"), "M"]]


@pytest.mark.parametrize(
    "command, script, version, safe",
    [
        ("python -m pytest", None, (24, 14), True),
        ("node --check app.js", None, (24, 14), True),
        ("node --test", None, (22, 8), True),
        ("node --test", None, (20, 11), False),
        ("npm test", "node --test", (24, 14), True),
        ("npm run check", "node --test test/", (24, 14), True),
        ("npm test", "jest", (24, 14), False),
        ("npm test", "node --test && vite build", (24, 14), False),
        ("npx vitest", None, (24, 14), False),
        ("npm test", None, (24, 14), False),
    ],
)
def test_node_checks_run_isolated_on_windows_when_they_only_run_node(
    monkeypatch, tmp_path, command, script, version, safe
):
    # Node stopped at C:\ in the container; with NODE_FLAGS node itself runs there, other test runners do not.
    monkeypatch.setattr(work.sandbox, "WINDOWS", True)
    monkeypatch.setattr(work.sandbox, "node_version", lambda env=None: version)
    if script:
        name = command.split()[-1] if "run" in command else "test"
        (tmp_path / "package.json").write_text(json.dumps({"scripts": {name: script}}), encoding="utf8")
    assert work.sandbox.suits(f'cmd.exe /d /s /c "{command}"', tmp_path) is safe


def test_the_sandbox_gives_node_its_flags_only_where_node_knows_them(monkeypatch, tmp_path):
    monkeypatch.setattr(work.sandbox, "WINDOWS", True)
    monkeypatch.setattr(work.sandbox, "NAME", "imurd-test")
    monkeypatch.setattr(work.sandbox, "node_version", lambda env=None: (24, 14))
    env = work.sandbox.environment({"NODE_OPTIONS": "--max-old-space-size=512"}, tmp_path)
    assert env["NODE_OPTIONS"] == " ".join([*work.sandbox.NODE_FLAGS, "--max-old-space-size=512"])
    monkeypatch.setattr(work.sandbox, "node_version", lambda env=None: (20, 11))
    assert "NODE_OPTIONS" not in work.sandbox.environment({}, tmp_path)


def test_imurd_run_comes_with_the_sandbox_and_edits_only():
    assert "imurd-run" in allowed(work.settings("m", "http://x", 32768, "assist", live=True))
    assert "imurd-run" not in allowed(work.settings("m", "http://x", 32768, "assist"))
    assert "imurd-run" not in allowed(work.settings("m", "http://x", 32768, "read", live=True))


def test_imurd_run_runs_the_listed_commands_isolated_and_only_five(monkeypatch, tmp_path, capsys):
    root = tmp_path / "run"
    folder = root / "project"
    folder.mkdir(parents=True)
    ran = []
    monkeypatch.setattr(work, "isolated", lambda root: True)
    monkeypatch.setattr(work.sandbox, "suits", lambda args, folder=None: "vite" not in str(args))
    monkeypatch.setattr(work.sandbox, "release", lambda root: ran.append("released"))

    def execute(args, folder, log, abort, report, timeout, isolate=False):
        ran.append((str(args), timeout, isolate))
        return (1 if "fail" in str(args) else 0), "out"

    monkeypatch.setattr(work, "execute", execute)
    lines = ['python -c "print(1)"', "# a comment", "", "npx vite build", "python fail.py", "a", "b", "c"]
    (folder / ".imurd-run").write_text("\n".join(lines), encoding="utf8")
    assert work.run_listed(root) == 3
    out = capsys.readouterr().out
    assert [r[1:] for r in ran[:-1]] == [(120, True)] * 4 and ran[-1] == "released"
    assert "Пропущена" in out and "не больше 5" in out and "(код 1)" in out
    assert not (folder / ".imurd-run").exists() and work.run_listed(root) == 2


def test_imurd_run_runs_nothing_without_the_sandbox(monkeypatch, tmp_path, capsys):
    folder = tmp_path / "run" / "project"
    folder.mkdir(parents=True)
    (folder / ".imurd-run").write_text('python -c "print(1)"', encoding="utf8")
    monkeypatch.setattr(work, "isolated", lambda root: False)
    monkeypatch.setattr(work, "execute", lambda *a, **k: pytest.fail("ran without the sandbox"))
    monkeypatch.setattr(work.sandbox, "release", lambda root: None)
    assert work.run_listed(tmp_path / "run") == 3 and "недоступна" in capsys.readouterr().out

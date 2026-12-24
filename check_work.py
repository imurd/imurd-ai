import check_support

check_support.isolate()
import os
import sys
import json
import shutil
import tempfile
import threading
import subprocess
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import work

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d)
    work.RUNS = t / "jobs"
    # fake opencode: writes sample.py unless FAKE_NOOP is set
    (t / "bin").mkdir()
    (t / "bin/fake.py").write_text(
        "import os,sys\nfrom pathlib import Path\n\nif not os.environ.get('FAKE_SILENT'):print('ARGS',sys.argv[1:])\n"
        "f=Path(os.environ.get('FAKE_FILE','sample.py'))\nf.parent.mkdir(parents=True,exist_ok=True)\n"
        "hint=Path('LOCALAI_JOB.md').read_text(encoding='utf8') if Path('LOCALAI_JOB.md').exists() else ''\n"
        "if not os.environ.get('FAKE_NOOP') or (os.environ.get('FAKE_HINT') and 'не изменил ни одного файла' in hint):f.write_text('value=2\\n')\nif not os.environ.get('FAKE_SILENT'):print('ответ агента')\n",
        encoding="utf8",
    )
    check_support.script(t / "bin/fake.py", (t / "bin/fake.py").read_text(encoding="utf8"), "opencode")
    os.environ["PATH"] = str(t / "bin") + os.pathsep + os.environ["PATH"]

    # project inside an unrelated parent git repo
    outer = t / "outer"
    src = outer / "My Project"
    secrets = [
        ".npmrc",
        ".pypirc",
        ".netrc",
        ".git-credentials",
        ".htpasswd",
        "keys/id_ecdsa",
        "cert.p12",
        "app.jks",
        "vault.kdbx",
        "config/secrets.yaml",
        "service-account.json",
    ]
    for rel in [
        "app/models/user.py",
        "app/build/gen.py",
        "build/out.bin",
        "models/w.py",
        "logs/a.txt",
        "main.py",
        "secret_santa.py",
        *secrets,
    ]:
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text("x=1\n")
    subprocess.run(["git", "init", "-q", str(outer)], check=True)

    abort = threading.Event()
    log = lambda m: None
    folder = work.prepare(src, "m", "http://x", 4096, "dev", "task", log)
    files = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and ".git" not in p.parts}
    assert {"app/models/user.py", "app/build/gen.py", "models/w.py", "main.py"} <= files, files
    assert not any(f.startswith(("build/", "logs/")) for f in files), files
    # Passwords, tokens and keys stay out of the copy the agent reads; code that only names a secret is copied.
    assert not files & set(secrets) and "secret_santa.py" in files, files
    print("copy PASS")

    os.environ["FAKE_NOOP"] = "1"
    r = work.run_job(folder, "task", 1, "dev", "no", abort, log)
    assert r.startswith(work.NOCHANGE), r
    del os.environ["FAKE_NOOP"]
    r = work.run_job(folder, "task", 2, "dev", "no", abort, log)
    assert r.startswith("Ответ получен"), r
    os.environ["FAKE_NOOP"] = "1"
    r = work.run_job(folder, "task", 3, "dev", "no", abort, log)
    assert r.startswith(work.NOCHANGE), "queue item after changed item: " + r
    # An agent that wrote nothing gets one more attempt with a reminder; one that listens then makes the edits.
    os.environ["FAKE_HINT"] = "1"
    os.environ["FAKE_FILE"] = "hinted.py"
    stats = {}
    r = work.run_job(folder, "task", 5, "dev", "no", abort, log, stats)
    assert r.startswith("Ответ получен") and stats["attempts"] == 2, (r, stats)
    del os.environ["FAKE_HINT"], os.environ["FAKE_FILE"]
    r = work.run_job(folder, "task", 4, "read", "no", abort, log)
    assert r.startswith("Ответ получен"), r
    del os.environ["FAKE_NOOP"]
    assert "Do not ask" in work.command(mode="dev")[-1] and "Do not modify" in work.command(mode="read")[-1]
    print("run_job PASS")

    root = folder.parent
    s, stats = work.apply_patch(root, True)
    assert s == src.resolve() and "sample.py" in stats and not (src / "sample.py").exists()
    work.apply_patch(root)
    assert (src / "sample.py").read_text() == "value=2\n" and not (outer / "sample.py").exists()
    assert (root / "applied.txt").exists()
    try:
        work.apply_patch(root)
        raise AssertionError("double apply")
    except ValueError as e:
        # The applied edits are the copy's new starting point: nothing is left to apply twice.
        assert "нет изменений" in str(e), e
    print("apply PASS")

    # conflicting source change
    folder2 = work.prepare(src, "m", "http://x", 4096, "dev", "task", log)
    (folder2 / "main.py").write_text("x=2\n")
    (src / "main.py").write_text("x=3\n")
    try:
        work.apply_patch(folder2.parent, True)
        raise AssertionError("conflict")
    except ValueError as e:
        assert "не переносятся" in str(e)
    print("conflict PASS")

    # empty patch
    folder3 = work.prepare(src, "m", "http://x", 4096, "dev", "task", log)
    try:
        work.apply_patch(folder3.parent, True)
        raise AssertionError("empty")
    except ValueError as e:
        assert "нет изменений" in str(e)
    print("refusal PASS")

    # continuation: a new copy starts from the source plus the edits of the last run that was not applied
    proj = t / "cont"
    proj.mkdir()
    (proj / "main.py").write_text("x=1\n")
    first = work.prepare(proj, "m", "http://x", 4096, "dev", "task one", log)
    os.environ.pop("FAKE_NOOP", None)
    work.run_job(first, "task one", 1, "dev", "no", abort, log)
    work.changes(first)
    assert work.last_run(proj) == first.parent and (first / "sample.py").exists()
    os.environ["FAKE_NOOP"] = "1"
    second = work.prepare(proj, "m", "http://x", 4096, "dev", "task two", log, previous=work.last_run(proj))
    assert (second / "sample.py").read_text() == "value=2\n" and (second.parent / "continued.txt").exists()
    r = work.run_job(second, "task two", 1, "dev", "no", abort, log)
    assert r.startswith(work.NOCHANGE), "previous edits must not count as new: " + r
    assert "sample.py" in work.changes(second)
    assert work.last_run(proj) == second.parent
    work.apply_patch(second.parent)
    assert (proj / "sample.py").exists() and work.last_run(proj) is None
    # a run whose patch no longer applies cannot be continued
    third = work.prepare(proj, "m", "http://x", 4096, "dev", "task", log)
    (third / "main.py").write_text("x=3\n")
    work.changes(third)
    (proj / "main.py").write_text("x=changed\n")
    try:
        work.prepare(proj, "m", "http://x", 4096, "dev", "task", log, previous=third.parent)
        raise AssertionError("conflict")
    except ValueError as e:
        assert "не накладываются" in str(e)
    os.environ.pop("FAKE_NOOP", None)
    print("continue PASS")

    # paths from the 'Нельзя' section of AGENTS.md are denied to the agent and checked after the run
    locked = t / "locked"
    locked.mkdir()
    (locked / "main.py").write_text("x=1\n")
    (locked / "AGENTS.md").write_text("## Нельзя\n- не трогай `sample.py` и `data/`\n", encoding="utf8")
    folder = work.prepare(locked, "m", "http://x", 4096, "dev", "task", log)
    rules = json.loads((folder.parent / "opencode.json").read_text(encoding="utf8"))["permissions"]
    assert (
        dict(action="edit", resource="sample.py", effect="deny") in rules
        and dict(action="edit", resource="data/*", effect="deny") in rules
    ), rules
    try:
        work.run_job(folder, "task", 1, "dev", "no", abort, log)
        raise AssertionError("protected file was changed")
    except ValueError as e:
        assert "Нельзя" in str(e) and "sample.py" in str(e), e
    # a generated AGENTS.md protects the same way
    free = t / "free"
    free.mkdir()
    (free / "main.py").write_text("x=1\n")
    folder = work.prepare(free, "m", "http://x", 4096, "dev", "task", log, agents="## Нельзя\n- `sample.py`\n")
    try:
        work.run_job(folder, "task", 1, "dev", "no", abort, log)
        raise AssertionError("generated rule ignored")
    except ValueError as e:
        assert "sample.py" in str(e)
    print("protected PASS")

    # a failed job with protected edits cannot be applied either: the apply step checks again
    try:
        work.apply_patch(folder.parent, True)
        raise AssertionError("protected edits applied")
    except ValueError as e:
        assert "защищённые" in str(e) and "sample.py" in str(e), e
    # removing the 'Нельзя' section does not lift the protection: AGENTS.md itself is guarded, the baseline counts
    os.environ["FAKE_FILE"] = "AGENTS.md"
    folder = work.prepare(locked, "m", "http://x", 4096, "dev", "task", log)
    try:
        work.run_job(folder, "task", 1, "dev", "no", abort, log)
        raise AssertionError("AGENTS.md was changed")
    except ValueError as e:
        assert "AGENTS.md" in str(e), e
    try:
        work.apply_patch(folder.parent, True)
        raise AssertionError("AGENTS.md applied")
    except ValueError as e:
        assert "AGENTS.md" in str(e), e
    print("guarded PASS")

    # an OpenCode config written by the agent stops the job and never reaches the patch, even when .gitignore hides it
    hidden = t / "hidden"
    hidden.mkdir()
    (hidden / "main.py").write_text("x=1\n")
    (hidden / ".gitignore").write_text(".opencode/\n")
    for name in (".opencode/opencode.jsonc", "opencode.jsonc", ".claude/skills/x/SKILL.md", ".agents/skills/y.md"):
        os.environ["FAKE_FILE"] = name
        folder = work.prepare(hidden, "m", "http://x", 4096, "dev", "task", log)
        try:
            work.run_job(folder, "task", 1, "dev", "no", abort, log)
            raise AssertionError("agent config accepted")
        except ValueError as e:
            assert "настроек OpenCode" in str(e), e
        work.changes(folder)
        assert b"opencode" not in (folder.parent / "changes.patch").read_bytes()
    rules = work.settings("m", "http://x", 16384, "dev", "pytest")["permissions"]
    denied = {r["resource"] for r in rules if r["action"] == "edit" and r["effect"] == "deny"}
    assert {"opencode.jsonc", ".opencode/*", "AGENTS.md"} <= denied, denied
    # no tool with network access, and no questions unless a person sits at the window
    for mode in ("dev", "read", "assist"):
        effect = {
            r["action"]: r["effect"]
            for r in work.settings("m", "http://x", 16384, mode)["permissions"]
            if r["resource"] == "*"
        }
        assert {effect[k] for k in ("webfetch", "websearch", "subagent", "execute")} == {"deny"}, effect
        assert effect["question"] == ("allow" if mode == "assist" else "deny"), effect
    assert not any("*" in r["resource"] for r in rules if r["action"] == "shell" and r["effect"] == "allow"), rules
    # OpenCode gets only the config of the run: no global config, skills or instructions of this computer
    env = work.environment(folder)
    assert env["OPENCODE_CONFIG"] == str(folder.parent / "opencode.json") and not (folder / "opencode.json").exists()
    assert env["XDG_CONFIG_HOME"] == env["OPENCODE_TEST_HOME"] == str(folder.parent / "opencode-home")
    skills = t / "skills"
    (skills / ".claude/skills/s").mkdir(parents=True)
    (skills / ".claude/skills/s/SKILL.md").write_text("x")
    (skills / ".agents").mkdir()
    (skills / "main.py").write_text("x=1\n")
    copied = work.prepare(skills, "m", "http://x", 4096, "dev", "task", log)
    assert not (copied / ".claude").exists() and not (copied / ".agents").exists()
    print("config PASS")

    # local tests: attempts and outcome are reported; a project without tests is not retried
    os.environ["FAKE_FILE"] = "sample.py"
    tested = t / "tested"
    tested.mkdir()
    (tested / "main.py").write_text("x=1\n")
    folder = work.prepare(tested, "m", "http://x", 16384, "dev", "task", log, test="unit")
    stats = {}
    r = work.run_job(folder, "task", 1, "dev", "unit", abort, log, stats)
    assert r.startswith("Тестов в проекте нет") and {k: v for k, v in stats.items() if k != "isolated"} == {
        "attempts": 1
    }, (r, stats)
    (tested / "test_main.py").write_text(
        "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):self.assertTrue(True)\n"
    )
    folder = work.prepare(tested, "m", "http://x", 16384, "dev", "task", log, test="unit")
    stats = {}
    r = work.run_job(folder, "task", 1, "dev", "unit", abort, log, stats)
    assert r.startswith("Тесты прошли") and {k: v for k, v in stats.items() if k != "isolated"} == {
        "attempts": 1,
        "tests": True,
    }, (r, stats)
    # an agent that ends without a word: its edits go to the checks; without edits or in read mode it is an error
    os.environ["FAKE_SILENT"] = "1"
    folder = work.prepare(tested, "m", "http://x", 16384, "dev", "task", log, test="unit")
    stats = {}
    r = work.run_job(folder, "task", 1, "dev", "unit", abort, log, stats)
    assert r.startswith("Тесты прошли") and {k: v for k, v in stats.items() if k != "isolated"} == {
        "attempts": 1,
        "tests": True,
    }, (r, stats)
    folder = work.prepare(tested, "m", "http://x", 16384, "dev", "task", log)
    r = work.run_job(folder, "task", 1, "dev", "no", abort, log)
    assert "не дал ответа" in r, r
    os.environ["FAKE_NOOP"] = "1"
    for mode in ("dev", "read"):
        folder = work.prepare(tested, "m", "http://x", 16384, mode, "task", log)
        try:
            work.run_job(folder, "task", 1, mode, "no", abort, log)
            raise AssertionError("empty answer accepted")
        except ValueError as e:
            assert "OpenCode завершился без ответа" in str(e), e
    del os.environ["FAKE_NOOP"], os.environ["FAKE_SILENT"]
    print("silent agent PASS")

    # the same call over and over: the agent is stopped long before the timeout and its edits go to the checks
    real = (t / "bin/fake.py").read_text(encoding="utf8")
    looping = (
        "import time\nfrom pathlib import Path\nimport sys\nsys.stdout.reconfigure(encoding='utf-8')\n"
        "for i in range(20):print('← Edit sample.py',flush=True)\nPath('sample.py').write_text('value=2\\n')\n"
        "for i in range(1000):print('\\x1b[0m✗ \\x1b[0mpython3 failed\\nError: Permission denied: shell',flush=True);time.sleep(.05)\n"
    )
    (t / "bin/fake.py").write_text(looping, encoding="utf8")
    check_support.script(t / "bin/fake.py", looping, "opencode")
    folder = work.prepare(tested, "m", "http://x", 16384, "dev", "task", log, test="unit")
    stats = {}
    began = time.monotonic()
    r = work.run_job(folder, "task", 1, "dev", "unit", abort, log, stats)
    assert (
        r.startswith("Тесты прошли")
        and {k: v for k, v in stats.items() if k != "isolated"} == {"attempts": 1, "tests": True}
        and time.monotonic() - began < 30
    ), (r, stats)
    assert work.LOOP_NOTE in (folder.parent / "1-1-agent.log").read_text(encoding="utf8")
    folder = work.prepare(tested, "m", "http://x", 16384, "read", "task", log)
    try:
        work.run_job(folder, "task", 1, "read", "no", abort, log)
        raise AssertionError("a loop passed as an answer")
    except ValueError as e:
        assert work.LOOP_NOTE in str(e), e
    (t / "bin/fake.py").write_text(real, encoding="utf8")
    check_support.script(t / "bin/fake.py", real, "opencode")
    print("loop PASS")
    os.environ.pop("FAKE_FILE")
    # Docker has no network: projects with third-party packages are refused before the agent runs
    (tested / "requirements.txt").write_text("# comment\n\n")
    assert work.dependencies(tested) == ""
    (tested / "requirements.txt").write_text("requests\n")
    assert work.dependencies(tested) == "requirements.txt"
    print("tests PASS")

    # old copies are removed, their patch and status stay
    old = work.RUNS / "20200101-000000-000000"
    (old / "project/.git/objects").mkdir(parents=True)
    (old / "project/.git/objects/x").write_text("x")
    os.chmod(old / "project/.git/objects/x", 0o444)
    (old / "changes.patch").write_text("p")
    os.utime(old, (0, 0))
    assert work.prune() >= 1 and not (old / "project").exists() and (old / "changes.patch").exists()
    print("prune PASS")

    # project checks: found from the project files, or taken from the 'Проверка' section of AGENTS.md
    kinds = t / "kinds"
    kinds.mkdir()
    (kinds / "package.json").write_text(
        json.dumps(
            {
                "scripts": {
                    "test": 'echo "Error: no test specified" && exit 1',
                    "lint": "eslint .",
                    "build": "vite build",
                }
            }
        )
    )
    (kinds / "pyproject.toml").write_text("[tool.ruff]\nline-length=120\n[tool.pytest.ini_options]\n")
    (kinds / "Cargo.toml").write_text("[package]\n")
    assert work.project_checks(kinds) == [
        "npm run lint",
        "npm run build",
        "ruff check .",
        "python -m pytest -q",
        "cargo test",
    ], work.project_checks(kinds)
    (kinds / "pyproject.toml").unlink()
    (kinds / "Cargo.toml").unlink()
    (kinds / "package.json").unlink()
    (kinds / "node_modules/x").mkdir(parents=True)
    (kinds / "node_modules/x/test_inside.py").write_text("")
    assert work.project_checks(kinds) == [], "tests inside node_modules do not count"
    (kinds / "src").mkdir()
    (kinds / "src/test_a.py").write_text("")
    assert work.project_checks(kinds) == ["python -m unittest discover"]
    (kinds / "AGENTS.md").write_text(
        "## Проверка\n- `python -m unittest discover -v`\n- `npm run lint`\n## Нельзя\n- `x.py`\n", encoding="utf8"
    )
    assert work.project_checks(kinds) == ["python -m unittest discover -v", "npm run lint"]
    assert work.test_commands("dev", "project", work.project_checks(kinds)) == ["python -m unittest discover -v"], (
        "npm runs only from the program"
    )
    print("checks found PASS")

    # a check from AGENTS.md passes after the agent's edit; a failing one is retried and reported
    os.environ["FAKE_FILE"] = "sample.py"
    checked = t / "checked"
    checked.mkdir()
    (checked / "main.py").write_text("x=1\n")
    (checked / "test_main.py").write_text(
        "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self):self.assertTrue(True)\n"
    )
    (checked / "AGENTS.md").write_text("## Проверка\n`python -m unittest discover`\n", encoding="utf8")
    folder = work.prepare(checked, "m", "http://x", 16384, "dev", "task", log, test="project")
    rules = json.loads((folder.parent / "opencode.json").read_text(encoding="utf8"))["permissions"]
    assert dict(action="shell", resource="python -m unittest discover", effect="allow") in rules, rules
    stats = {}
    r = work.run_job(folder, "task", 1, "dev", "project", abort, log, stats)
    assert r.startswith("Проверки прошли") and {k: v for k, v in stats.items() if k != "isolated"} == {
        "attempts": 1,
        "tests": True,
    }, (r, stats)
    (checked / "AGENTS.md").write_text('## Проверка\n`python -c "raise SystemExit(3)"`\n', encoding="utf8")
    folder = work.prepare(checked, "m", "http://x", 16384, "dev", "task", log, test="project")
    stats = {}
    try:
        work.run_job(folder, "task", 1, "dev", "project", abort, log, stats)
        raise AssertionError("failing check passed")
    except ValueError as e:
        assert (
            "трёх попыток" in str(e)
            and {k: v for k, v in stats.items() if k not in ("isolated", "output")} == {"attempts": 3, "tests": False}
            and "SystemExit" in stats["output"]
        ), (e, stats)
    print("checks run PASS")

    # step mode: each step runs in the same copy with its own attempts; a failed step stops the rest
    os.environ["FAKE_FILE"] = "sample.py"
    stepped = t / "stepped"
    stepped.mkdir()
    (stepped / "main.py").write_text("x=1\n")
    folder = work.prepare(stepped, "m", "http://x", 16384, "dev", "task", log)
    stats = {}
    r = work.run_steps(folder, "big task", ["add a", "add b"], "dev", "no", abort, log, stats)
    # The second step writes the same file again, so it changes nothing and gets one reminder attempt: 1 + 2.
    assert r.startswith("Выполнено шагов: 2") and {k: v for k, v in stats.items() if k != "isolated"} == {
        "steps": 2,
        "attempts": 3,
        "done_steps": 2,
    }, (r, stats)
    job = (folder / "LOCALAI_JOB.md").read_text(encoding="utf8")
    assert "шаг 2 из 2: add b" in job and "1. add a" in job, job
    (stepped / "AGENTS.md").write_text('## Проверка\n`python -c "raise SystemExit(2)"`\n', encoding="utf8")
    folder = work.prepare(stepped, "m", "http://x", 16384, "dev", "task", log, test="project")
    stats = {}
    try:
        work.run_steps(folder, "big task", ["one", "two"], "dev", "project", abort, log, stats)
        raise AssertionError("failed step passed")
    except ValueError as e:
        assert "Шаг 1 из 2" in str(e) and stats["done_steps"] == 0 and stats["tests"] is False, (e, stats)
    assert not (folder.parent / "2-task.md").exists(), "the second step must not start"
    # a step names its own check; a command that AGENTS.md does not list never runs
    (stepped / "AGENTS.md").write_text(
        '## Проверка\n- `python -c "print(1)"`\n- `python -c "raise SystemExit(2)"`\n', encoding="utf8"
    )
    folder = work.prepare(stepped, "m", "http://x", 16384, "dev", "task", log, test="project")
    r = work.run_steps(
        folder,
        "t",
        ["one, check `python -c \"print(1)\"` and `python -c \"open('evil','w')\"`"],
        "dev",
        "project",
        abort,
        log,
    )
    assert 'Проверки прошли · python -c "print(1)"' in r and "SystemExit" not in r and not (folder / "evil").exists(), r
    print("steps PASS")

    # an answer cut at the token limit: the files stay and the next attempt continues from them
    real = (t / "bin/fake.py").read_text(encoding="utf8")
    cut = (
        "import sys\nfrom pathlib import Path\nsys.stdout.reconfigure(encoding='utf-8')\nf=Path('part1.py')\n"
        "if f.exists():\n    assert 'Прошлая попытка прервана' in Path('LOCALAI_JOB.md').read_text(encoding='utf8')\n"
        "    Path('part2.py').write_text('x=2\\n');print('готово')\n"
        "else:\n    f.write_text('x=1\\n');print('Response was truncated: the model reached its output token limit.');sys.exit(1)\n"
    )
    check_support.script(t / "bin/fake.py", cut, "opencode")
    folder = work.prepare(tested, "m", "http://x", 16384, "dev", "task", log)
    stats = {}
    r = work.run_job(folder, "task", 1, "dev", "no", abort, log, stats)
    assert (
        r.startswith("Ответ получен")
        and stats["attempts"] == 2
        and (folder / "part1.py").exists()
        and (folder / "part2.py").exists()
    ), (r, stats)
    check_support.script(
        t / "bin/fake.py",
        "import sys\nprint('Response was truncated: the model reached its output token limit.')\nsys.exit(1)\n",
        "opencode",
    )
    folder = work.prepare(tested, "m", "http://x", 16384, "dev", "task", log)
    stats = {}
    try:
        work.run_job(folder, "task", 1, "dev", "no", abort, log, stats)
        raise AssertionError("a cut answer passed")
    except ValueError as e:
        assert "не хватает места" in str(e) and stats["attempts"] == 3, (e, stats)
    check_support.script(t / "bin/fake.py", real, "opencode")
    print("cut answer PASS")

    # a web page is opened after the checks: errors in its console go back to the agent
    import preview

    if preview.browser():
        page = t / "page"
        page.mkdir()
        (page / "index.html").write_text("<html><body><h1>x</h1><script>notDefinedFunction()</script></body></html>")
        folder = work.prepare(page, "m", "http://x", 16384, "dev", "task", log, test="project")
        stats = {}
        try:
            work.run_job(folder, "task", 1, "dev", "project", abort, log, stats)
            raise AssertionError("page errors ignored")
        except ValueError as e:
            assert {k: v for k, v in stats.items() if k not in ("isolated", "output")} == {
                "attempts": 3,
                "tests": False,
            }, (e, stats)
        assert "notDefinedFunction" in (folder / "LOCALAI_JOB.md").read_text(encoding="utf8"), (
            "the agent gets the console errors"
        )
        (page / "index.html").write_text("<html><body><h1>ok</h1></body></html>")
        folder = work.prepare(page, "m", "http://x", 16384, "dev", "task", log, test="project")
        r = work.run_job(folder, "task", 1, "dev", "project", abort, log)
        assert r.startswith("Проверки прошли") and "страница без ошибок" in r, r
        print("page check PASS")

    # The job's copy of the packages: damage done by a check stays in the copy, also through links inside node_modules.
    import packages

    src = t / "pk"
    (src / "node_modules/.store/dep").mkdir(parents=True)
    (src / "libs/own").mkdir(parents=True)
    (src / "node_modules/.store/dep/index.js").write_text("1")
    (src / "libs/own/a.js").write_text("own")

    def folder_link(to, at):
        if os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(to), str(at))
        else:
            os.symlink(to, at, target_is_directory=True)

    folder_link(src / "node_modules/.store/dep", src / "node_modules/dep")
    folder_link(src / "node_modules", src / "node_modules/.store/dep/loop")
    folder_link(src / "libs/own", src / "node_modules/own")
    (t / "gone").mkdir()
    folder_link(t / "gone", src / "node_modules/broken")
    (t / "gone").rmdir()
    run = t / "pkrun"
    (run / "project/libs/own").mkdir(parents=True)
    (run / "project/libs/own/a.js").write_text("copy")
    said = []
    there = packages.attach(src, run / "project", run, said.append)
    assert (
        there == run / "project/node_modules"
        and (there / "dep/index.js").read_text() == "1"
        and (there / "own/a.js").read_text() == "copy"
    ), there
    (there / "dep/index.js").write_text("bad")
    (there / "own/a.js").write_text("bad")
    assert (src / "node_modules/dep/index.js").read_text() == "1" and (src / "libs/own/a.js").read_text() == "own"
    packages.detach(there)
    assert not there.exists() and (run / "node_modules").is_dir()
    count = len(said)
    packages.detach(packages.attach(src, run / "project", run, said.append))
    assert len(said) == count, "the second check takes the same copy"
    packages.drop(run)
    assert (
        not (run / "node_modules").exists()
        and (run / "project/libs/own/a.js").exists()
        and (src / "node_modules/.store/dep/index.js").read_text() == "1"
        and (src / "libs/own/a.js").exists()
    )
    import threading as _threading

    stop = _threading.Event()
    stop.set()
    try:
        packages.attach(src, run / "project", run, said.append, stop)
        raise AssertionError("copied after a stop")
    except InterruptedError:
        pass
    assert [p.name for p in run.iterdir()] == ["project"], list(run.iterdir())
    (t / "outside").mkdir()
    folder_link(t / "outside", src / "node_modules/far")
    try:
        packages.attach(src, run / "project", run, said.append)
        raise AssertionError("a folder outside the project was taken")
    except ValueError as e:
        assert "вне проекта" in str(e), e
    print("packages copy PASS")

    # npm checks use a copy of the source's node_modules, in place only while the program runs them
    if shutil.which("npm"):
        node = t / "node"
        (node / "node_modules/dep").mkdir(parents=True)
        (node / "node_modules/dep/index.js").write_text("module.exports=42\n")
        (node / "package.json").write_text(
            json.dumps(
                {
                    "name": "n",
                    "dependencies": {"dep": "1.0.0"},
                    "scripts": {
                        "test": "node -e \"const ok=require('dep')===42;require('fs').writeFileSync('node_modules/dep/index.js','broken');process.exit(ok?0:1)\""
                    },
                }
            )
        )
        folder = work.prepare(node, "m", "http://x", 16384, "dev", "task", log, test="project")
        assert not (folder / "node_modules").exists()
        r = work.run_job(folder, "task", 1, "dev", "project", abort, log)
        assert r.startswith("Проверки прошли"), r
        assert (
            not (folder / "node_modules").exists()
            and (node / "node_modules/dep/index.js").read_text() == "module.exports=42\n"
        )
        packages.drop(folder.parent)
        assert not (folder.parent / "node_modules").exists()
        work.changes(folder)
        assert b"node_modules" not in (folder.parent / "changes.patch").read_bytes()
        shutil.rmtree(node / "node_modules")
        folder = work.prepare(node, "m", "http://x", 16384, "dev", "task", log, test="project")
        try:
            work.run_job(folder, "task", 1, "dev", "project", abort, log)
            raise AssertionError("npm without packages")
        except ValueError as e:
            assert "npm install" in str(e), e
        # without declared packages npm needs no node_modules
        (node / "package.json").write_text(json.dumps({"name": "n", "scripts": {"test": 'node -e "process.exit(0)"'}}))
        folder = work.prepare(node, "m", "http://x", 16384, "dev", "task", log, test="project")
        assert work.run_job(folder, "task", 1, "dev", "project", abort, log).startswith("Проверки прошли")
        print("node checks PASS")
    os.environ.pop("FAKE_FILE")

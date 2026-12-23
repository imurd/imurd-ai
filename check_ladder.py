"""The ladder after a failure (rescue.ladder) with a fake agent, a fake pi and a fake model: which rung solves,
the clean copy, the other agent, the budget of runs and time, the loop guard and the final message."""

import check_support

check_support.isolate()
import itertools
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import work
import rescue

# FAKE_GOOD: when the agent writes a right add. first: always; clean: on the clean copy only if the edits of the
# failed rung are gone; split: on a step of the analysis; never. FAKE_VARY: a wrong answer differs on every run.
AGENT = r"""import os
from pathlib import Path
job=Path('LOCALAI_JOB.md').read_text(encoding='utf8')
runs=Path(os.environ['FAKE_RUNS'])
n=int(runs.read_text() or 0)+1 if runs.exists() else 1
runs.write_text(str(n))
how=os.environ['FAKE_GOOD']
good=how=='first' or (how=='clean' and 'код снова исходный' in job and not Path('junk.txt').exists()) or (how=='split' and 'Сейчас выполни шаг' in job)
Path('junk.txt').write_text('x')
Path('calc.py').write_text('def add(a,b):return '+('a+b' if good else 'a-b'+('+%d'%n if os.environ.get('FAKE_VARY') else ''))+'\n')
print('готово')
"""
PI = r"""#!/usr/bin/env python3
from pathlib import Path
Path('calc.py').write_text('def add(a,b):return a+b\n')
Path('pi-was-here.txt').write_text('1')
print('done')
"""
ANALYSIS = '{"why":"add вычитает","steps":["Исправь add в calc.py"]}'

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d)
    work.RUNS = t / "jobs"
    (t / "bin").mkdir()
    check_support.script(t / "bin/fake.py", AGENT, "opencode")
    pi = check_support.script(t / "bin/fakepi.py", PI)
    os.environ["PATH"] = str(t / "bin") + os.pathsep + os.environ["PATH"]
    src = t / "calc"
    src.mkdir()
    (src / "calc.py").write_text("def add(a,b):return 0\n")
    (src / "test_calc.py").write_text(
        "import unittest,calc\nclass T(unittest.TestCase):\n    def test_add(self):self.assertEqual(calc.add(2,3),5)\n"
    )
    (src / "AGENTS.md").write_text("## Проверка\n`python -m unittest discover`\n", encoding="utf8")
    abort = threading.Event()
    log = lambda m: None
    nopi = work.PI
    work.pi_command = lambda root, mode, allowed: [str(pi)]

    def run(good, ask=lambda m, *a: "не знаю", vary=False, clock=None, with_pi=False):
        os.environ["FAKE_GOOD"] = good
        os.environ["FAKE_RUNS"] = str(t / f"runs-{run.n}.txt")
        run.n += 1
        if vary:
            os.environ["FAKE_VARY"] = "1"
        else:
            os.environ.pop("FAKE_VARY", None)
        work.PI = pi if with_pi else t / "no-pi"
        folder = work.prepare(src, "m", "http://x", 32768, "dev", "Сделай add", log, test="project")
        stats = {}
        try:
            result = rescue.ladder(
                folder, "Сделай add", "dev", "project", abort, log, stats, ask, **({"clock": clock} if clock else {})
            )
        except ValueError as e:
            result = e
        return folder, result, stats

    run.n = 0

    folder, r, stats = run("first")
    assert str(r).startswith("Решено на ступени «повтор»") and stats["rung"] == "retry" and stats["runs"] == 1, (
        r,
        stats,
    )
    print("rung retry PASS")

    # The same wrong output twice ends the retries; the clean copy has none of their edits.
    folder, r, stats = run("clean")
    assert (
        str(r).startswith("Решено на ступени «чистая копия»")
        and stats["rungs"] == ["retry", "clean"]
        and stats["runs"] == 3
    ), (r, stats)
    print("rung clean PASS")

    folder, r, stats = run("split", lambda m, *a: ANALYSIS)
    assert str(r).startswith("Решено на ступени «разбор и шаги» · шаг 1 из 1") and stats["why"] == "add вычитает", (
        r,
        stats,
    )
    print("rung split PASS")

    folder, r, stats = run("never", with_pi=True)
    assert str(r).startswith("Решено на ступени «другой агент»") and (folder / "pi-was-here.txt").is_file(), (r, stats)
    assert work.harness_of(folder.parent) == "opencode", "the agent of the job is restored"
    print("rung agent PASS")

    # Nothing helps: the loop guard ends each rung early, the message names the last rung and a stronger model.
    folder, r, stats = run("never")
    assert (
        isinstance(r, ValueError)
        and "Лестница пройдена до ступени «разбор и шаги»" in str(r)
        and "модель сильнее" in str(r)
    ), r
    assert stats["runs"] == 3 and stats["tests"] is False and "по кругу" in str(r), (r, stats)
    print("loop guard PASS")

    rescue.RUNS = 4
    folder, r, stats = run("never", vary=True)
    assert isinstance(r, ValueError) and "Исчерпан бюджет: 4 запусков" in str(r) and stats["runs"] == 4, (r, stats)
    rescue.RUNS = 10
    print("run budget PASS")

    # A fake clock: every reading 400 s later. The first attempt took 400 s: the budget is 3 × 400 s = 20 minutes, over the 10 minute floor.
    ticks = itertools.count(0, 400)
    folder, r, stats = run("never", vary=True, clock=lambda: next(ticks))
    assert isinstance(r, ValueError) and "бюджет времени: 20 мин" in str(r), (r, stats)
    print("time budget PASS")

    assert rescue.same(
        "FAIL in 0.012s at C:\\Temp\\a1\\x.py line 3 http://127.0.0.1:5000/",
        "FAIL in 0.5s at C:\\Temp\\b2\\x.py line 9 http://127.0.0.1:6000/",
    )
    assert not rescue.same("expected 5 got 1", "expected 5 got 2") and not rescue.same("", None)
    work.PI = nopi
print("ALL PASS")

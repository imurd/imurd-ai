import check_support

check_support.isolate()
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import taskstats


def job(runs, name, **s):
    (runs / name).mkdir(parents=True)
    (runs / name / "status.json").write_text(json.dumps(s, ensure_ascii=False), encoding="utf8")
    return runs / name


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d)
    runs = t / "jobs"
    secret = "C:\\Users\\anna\\Documents\\tajny-proekt"
    base = dict(
        source=secret,
        task="Сделай секретную вещь",
        model="gemma-4-E4B",
        profile="Weak PC 24K",
        mode="dev",
        test="project",
    )
    job(
        runs,
        "a",
        state="done",
        finished="2026-12-21T10:00:00",
        seconds=120,
        attempts=1,
        tests_passed=True,
        prompt_tokens=1000,
        generated_tokens=200,
        **base,
    )
    job(
        runs,
        "b",
        state="done",
        finished="2026-12-22T10:00:00",
        seconds=600,
        attempts=3,
        tests_passed=True,
        prompt_tokens=500,
        generated_tokens=100,
        why="x",
        **base,
    )
    job(runs, "c", state="failed", finished="2026-12-23T10:00:00", seconds=900, attempts=3, tests_passed=False, **base)
    pi = job(
        runs,
        "d",
        state="nochange",
        finished="2026-12-23T11:00:00",
        seconds=60,
        attempts=2,
        **{**base, "model": "Qwen4", "test": "no"},
    )
    (pi / "harness.txt").write_text("pi")
    job(runs, "e", state="running", started="2026-12-23T12:00:00", **base)
    job(runs, "f", state="done", finished="2026-12-01T09:00:00", seconds=30, attempts=1, tests_passed=True, **base)
    (runs / "g").mkdir()
    (runs / "g" / "status.json").write_text("{broken")

    jobs = taskstats.load(runs)
    assert len(jobs) == 5, "running and broken jobs are left out"
    week = [j for j in jobs if j["when"].date() >= date(2026, 12, 21)]
    s = taskstats.summary(week)
    assert (s["jobs"], s["done"], s["failed"], s["nochange"], s["checked"], s["passed"], s["rate"]) == (
        4,
        2,
        1,
        1,
        3,
        2,
        67,
    ), s
    assert (
        s["median_min"] == round(360 / 60, 1) and s["attempts"] == 2.2 and s["tokens"] == 1800 and s["rescued"] == 1
    ), s
    assert taskstats.period(date(2026, 12, 23), "week")[0] == "2026-W52" and taskstats.period(
        date(2026, 12, 23), "month"
    )[1:] == (date(2026, 12, 1), date(2027, 1, 1))
    print("numbers PASS")

    reports = t / "reports"
    written = taskstats.write(runs, reports, date(2026, 12, 23))
    names = sorted(p.name for p in written)
    assert names == ["stats-month-2026-12.md", "stats-week-2026-W49.md", "stats-week-2026-W52.md"], names
    text = (reports / "stats-week-2026-W52.md").read_text(encoding="utf8")
    assert "| gemma-4-E4B | 3 | 3 | 2 | 67 |" in text and "| pi | 1 |" in text, text
    every = "".join(p.read_text(encoding="utf8") for p in reports.iterdir())
    assert "anna" not in every and "tajny" not in every and "секретную" not in every and "Users" not in every, (
        "no paths, names or task texts"
    )
    # An earlier period keeps its report; the current one is rewritten.
    (reports / "stats-week-2026-W49.md").write_text("old", encoding="utf8")
    again = taskstats.write(runs, reports, date(2026, 12, 23))
    assert (reports / "stats-week-2026-W49.md").read_text(
        encoding="utf8"
    ) == "old" and reports / "stats-week-2026-W52.md" in again
    empty = taskstats.write(t / "none", t / "r2", date(2026, 12, 23))
    assert len(empty) == 2 and "Заданий: 0" in empty[0].read_text(encoding="utf8")
    print("reports PASS")
print("ALL PASS")

"""Statistics of finished jobs: weekly and monthly reports in reports/ of the program folder.
Read from jobs/*/status.json. Only counts, times and model names reach a report: no task texts, project paths or user
names. Nothing is sent anywhere; the person decides whether to share a report."""

from i18n import tr
import json
import statistics
from datetime import datetime, date, timedelta
from pathlib import Path

FINISHED = {"done", "nochange", "failed", "stopped"}


def load(runs):
    """Finished jobs as dicts with the fields used here; a broken status.json is skipped."""
    out = []
    for path in sorted(Path(runs).glob("*/status.json")):
        try:
            s = json.loads(path.read_text(encoding="utf8"))
        except (OSError, ValueError):
            continue
        if s.get("state") not in FINISHED:
            continue
        try:
            when = datetime.fromisoformat(s.get("finished") or s.get("started") or "")
        except ValueError:
            continue
        out.append(
            dict(
                when=when,
                state=s["state"],
                model=str(s.get("model") or "—"),
                profile=str(s.get("profile") or "—"),
                mode=str(s.get("mode") or "—"),
                test=str(s.get("test") or "—"),
                harness="pi" if (path.parent / "harness.txt").is_file() else "opencode",
                seconds=s.get("seconds"),
                attempts=s.get("attempts"),
                tests=s.get("tests_passed"),
                tokens=(s.get("prompt_tokens") or 0) + (s.get("generated_tokens") or 0),
                rescued=bool(s.get("why")),
                accept=bool(s.get("accept")),
            )
        )
    return out


def week_of(day):
    y, w, _ = day.isocalendar()
    return f"{y}-W{w:02d}"


def period(day, kind):
    """(name, first day, day after the last) of the week or month that holds day."""
    if kind == "week":
        start = day - timedelta(days=day.weekday())
        return week_of(day), start, start + timedelta(days=7)
    start = day.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1)
    return f"{start:%Y-%m}", start, end


def summary(jobs):
    """Numbers for a group of jobs."""
    checked = [j for j in jobs if j["tests"] is not None]
    passed = sum(1 for j in checked if j["tests"])
    secs = [j["seconds"] for j in jobs if isinstance(j["seconds"], (int, float))]
    tries = [j["attempts"] for j in jobs if isinstance(j["attempts"], int)]
    return dict(
        jobs=len(jobs),
        done=sum(j["state"] == "done" for j in jobs),
        failed=sum(j["state"] == "failed" for j in jobs),
        nochange=sum(j["state"] == "nochange" for j in jobs),
        stopped=sum(j["state"] == "stopped" for j in jobs),
        checked=len(checked),
        passed=passed,
        rate=round(100 * passed / len(checked)) if checked else None,
        median_min=round(statistics.median(secs) / 60, 1) if secs else None,
        attempts=round(statistics.mean(tries), 1) if tries else None,
        tokens=sum(j["tokens"] for j in jobs),
        rescued=sum(j["rescued"] for j in jobs),
    )


def cell(v):
    return "—" if v is None else str(v)


def table(jobs, key, title):
    groups = {}
    for j in jobs:
        groups.setdefault(j[key], []).append(j)
    lines = [
        f"\n## {title}\n",
        "| "
        + " | ".join(
            [
                title,
                tr("Заданий"),
                tr("Проверено"),
                tr("Прошли проверки"),
                tr("Успех, %"),
                tr("Медиана, мин"),
                tr("Попыток в среднем"),
            ]
        )
        + " |",
        "|---|---|---|---|---|---|---|",
    ]
    for name, group in sorted(groups.items(), key=lambda x: -len(x[1])):
        s = summary(group)
        lines.append(
            "| "
            + " | ".join(
                map(cell, [name, s["jobs"], s["checked"], s["passed"], s["rate"], s["median_min"], s["attempts"]])
            )
            + " |"
        )
    return lines


def report(jobs, kind, day):
    """Markdown of the period of kind ('week' or 'month') that holds day, and its name."""
    name, start, end = period(day, kind)
    chosen = [j for j in jobs if start <= j["when"].date() < end]
    s = summary(chosen)
    head = (
        tr("Статистика заданий за неделю {name}", name=name)
        if kind == "week"
        else tr("Статистика заданий за месяц {name}", name=name)
    )
    lines = [
        f"# {head}",
        "",
        tr("Только числа: тексты заданий, пути и имена в отчёт не попадают. Программа никуда его не отправляет."),
        "",
        tr(
            "- Заданий: {n} · выполнено {done}, без правок {nochange}, с ошибкой {failed}, остановлено {stopped}",
            n=s["jobs"],
            done=s["done"],
            nochange=s["nochange"],
            failed=s["failed"],
            stopped=s["stopped"],
        ),
        tr(
            "- С проверками: {checked}, прошли {passed} ({rate} %)",
            checked=s["checked"],
            passed=s["passed"],
            rate=cell(s["rate"]),
        ),
        tr(
            "- Медиана времени: {m} мин · попыток в среднем: {a} · токенов: {t}",
            m=cell(s["median_min"]),
            a=cell(s["attempts"]),
            t=f"{s['tokens']:,}".replace(",", " "),
        ),
        tr("- Спасено разбором неудачи: {r}", r=s["rescued"]),
    ]
    if chosen:
        lines += (
            table(chosen, "model", tr("Модель"))
            + table(chosen, "harness", tr("Агент"))
            + table(chosen, "mode", tr("Режим"))
        )
    return name, "\n".join(lines) + "\n"


def write(runs, folder, today=None):
    """Writes the reports of the current week and month and of every earlier period that has jobs and no report yet.
    Returns the paths written."""
    today = today or date.today()
    jobs = load(runs)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for kind in ("week", "month"):
        days = {j["when"].date() for j in jobs} | {today}
        names = {}
        for d in sorted(days):
            names.setdefault(period(d, kind)[0], d)
        current = period(today, kind)[0]
        for name, d in names.items():
            path = folder / f"stats-{kind}-{name}.md"
            if path.exists() and name != current:
                continue
            path.write_text(report(jobs, kind, d)[1], encoding="utf8")
            written.append(path)
    return written


if __name__ == "__main__":
    import core
    import work

    for p in write(work.RUNS, core.ROOT / "reports"):
        print(p)

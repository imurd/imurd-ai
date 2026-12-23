"""Measurement of the harness: OpenCode against pi, on every bench task (bench/tasks, tasks2, tasks_new).

O: OpenCode. P: pi with the guard (harness/guard.ts). Both get the task word for word and «проверки проекта»;
each run uses a fresh copy and is judged by hidden checks the agent never sees (bench/judge.py). Usage:
    .venv\\Scripts\\python.exe bench\\harness_ab.py --reps 2 [--profile "Qwen Coding 32K"] [--model Qwen3.8] [--resume FILE]
    --tasks FOLDER: tasks kept outside the program. --no-judge: runs only; --grade FILE judges them later, for checks
    that need Docker and do not fit in memory next to the model. --steps: the steps of steps.json, one by one.
"""

import argparse
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "bench"))
import core
import lab
import work
import judge
import jobs
import paths
import rescue

SETS = [ROOT / "bench" / "tasks", ROOT / "bench" / "tasks2", ROOT / "bench" / "tasks_new"]
OUT = paths.results()
HARNESS = {"O": "opencode", "P": "pi"}


def tasks():
    return sorted(
        (p for base in SETS if base.is_dir() for p in [base, *base.iterdir()] if (p / "task.txt").is_file()),
        key=lambda p: p.name,
    )


def one(task_dir, variant, model, ctx, runs, log, stepwise=False, accept=False, recover=False, ladder=False):
    task = (task_dir / "task.txt").read_text(encoding="utf8").strip()
    row = dict(task=task_dir.name, variant=variant, started=datetime.now().isoformat(timespec="seconds"))
    work.RUNS = runs
    judge.setup(task_dir)
    folder = work.prepare(
        task_dir / "project",
        model,
        core.URL,
        ctx,
        "dev",
        task,
        lambda m: None,
        "project",
        harness=HARNESS[variant],
        accept=accept,
    )
    row["accept"] = rescue.summary(folder)
    stats = {}
    offset = log.stat().st_size if log and log.exists() else 0
    t = time.perf_counter()
    try:
        if stepwise:
            steps = json.loads((task_dir / "steps.json").read_text(encoding="utf8"))
            row["result"] = work.run_steps(
                folder, task, steps, "dev", "project", threading.Event(), lambda m: None, stats
            )
        elif ladder:
            row["result"] = rescue.ladder(folder, task, "dev", "project", threading.Event(), lambda m: None, stats)
        elif recover:
            row["result"] = rescue.recover(folder, task, "dev", "project", threading.Event(), lambda m: None, stats)
        else:
            row["result"] = work.run_job(folder, task, 1, "dev", "project", threading.Event(), lambda m: None, stats)
    except Exception as e:
        row["result"] = "error: " + str(e)[:300]
    row.update(
        seconds=round(time.perf_counter() - t, 1),
        attempts=stats.get("attempts"),
        checks_passed=stats.get("tests"),
        done_steps=stats.get("done_steps"),
        why=stats.get("why"),
        rescue=stats.get("rescue"),
        rung=stats.get("rung"),
        rungs=stats.get("rungs"),
        runs=stats.get("runs"),
    )
    row["prompt_tokens"], row["generated_tokens"] = jobs.tokens(log, offset)
    row["changed"] = work.changes(folder).strip().splitlines()[-1:] or ["0 files"]
    row["folder"] = str(folder)
    return row


def grade(row, task_dir):
    try:
        row["hidden"], row["visible"], row["hidden_out"] = judge.judge(Path(row["folder"]), task_dir)
    except Exception as e:
        row["hidden"], row["visible"], row["hidden_out"] = False, False, "judge error: " + str(e)[:200]


def summary(rows):
    lines = ["| Задача | O: OpenCode | P: pi | O: мин | P: мин |", "|---|---|---|---|---|"]
    for name in sorted({r["task"] for r in rows}):
        pick = lambda v: [r for r in rows if r["task"] == name and r["variant"] == v]  # noqa: B023
        ok = lambda xs: f"{sum(r['hidden'] for r in xs)}/{len(xs)}" if xs else "—"
        avg = lambda xs: f"{sum(r['seconds'] for r in xs) / len(xs) / 60:.1f}" if xs else "—"
        lines.append(f"| {name} | {ok(pick('O'))} | {ok(pick('P'))} | {avg(pick('O'))} | {avg(pick('P'))} |")
    for v in "OP":
        xs = [r for r in rows if r["variant"] == v]
        if not xs:
            continue
        solved = sum(r["hidden"] for r in xs)
        spent = [(r["prompt_tokens"] or 0) + (r["generated_tokens"] or 0) for r in xs]
        per = f", токенов на решённую задачу {sum(spent) / solved:,.0f}".replace(",", " ") if solved else ""
        lines.append(
            f"\n{v} ({HARNESS[v]}): решено {solved}/{len(xs)}, видимые проверки целы {sum(r['visible'] for r in xs)}/{len(xs)}, "
            f"без правок {sum(str(r['result']).startswith(work.NOCHANGE) for r in xs)}, ошибок {sum(str(r['result']).startswith('error') for r in xs)}{per}"
        )
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--profile", default="Qwen Coding 32K")
    ap.add_argument("--model", default="Qwen3.8-35B")
    ap.add_argument("--resume")
    ap.add_argument("--variants", default="OP")
    ap.add_argument("--tasks", type=Path)
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--steps", action="store_true")
    ap.add_argument(
        "--accept", action="store_true", help="acceptance checks written by the model before the agent starts"
    )
    ap.add_argument("--rescue", action="store_true", help="after three failed attempts: analysis and steps (rescue.py)")
    ap.add_argument(
        "--ladder", action="store_true", help="the whole ladder after a failure under one budget (rescue.ladder)"
    )
    ap.add_argument("--grade", type=Path)
    args = ap.parse_args()
    if args.tasks:
        SETS[:] = [args.tasks.resolve()]
    if args.grade:
        data = json.loads(args.grade.read_text(encoding="utf8"))
        dirs = {p.name: p for p in tasks()}
        for row in data["rows"]:
            if "hidden" in row:
                continue
            grade(row, dirs[row["task"]])
            args.grade.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf8")
            print(
                row["task"],
                row["variant"],
                f"rep{row['rep']} hidden={row['hidden']}",
                row["hidden_out"][-400:],
                flush=True,
            )
        print(summary(data["rows"]))
        return
    OUT.mkdir(parents=True, exist_ok=True)
    out = Path(args.resume) if args.resume else OUT / datetime.now().strftime("harness-%Y%m%d-%H%M%S.json")
    data = json.loads(out.read_text(encoding="utf8")) if out.exists() else dict(rows=[])
    exe = core.servers()[0]
    model = next(p for p in core.models() if args.model.lower() in p.name.lower())
    data.update(model=model.name, profile=args.profile, accept=args.accept, rescue=args.rescue, ladder=args.ladder)
    core.LOGS = OUT
    server = core.Server()
    server.start((exe, model, args.profile))
    try:
        while not core.ready():
            if not server.alive():
                raise RuntimeError("сервер не запустился, см. " + str(server.log))
            time.sleep(1)
        model_id = core.api("/v1/models", None, 10)["data"][0]["id"]
        ctx = lab.context()
        done = {(r["task"], r["variant"], r["rep"]) for r in data["rows"]}
        for rep in range(args.reps):
            for i, task_dir in enumerate(tasks()):
                # Alternate the order so drift (heat, cache) does not favour one variant.
                for variant in args.variants if (i + rep) % 2 == 0 else args.variants[::-1]:
                    if (task_dir.name, variant, rep) in done:
                        continue
                    row = one(
                        task_dir,
                        variant,
                        model_id,
                        ctx,
                        OUT / "runs",
                        server.log,
                        args.steps,
                        args.accept,
                        args.rescue,
                        args.ladder,
                    )
                    row["rep"] = rep
                    if not args.no_judge:
                        grade(row, task_dir)
                    data["rows"].append(row)
                    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf8")
                    print(
                        f"{task_dir.name:10} {variant} rep{rep} hidden={row.get('hidden')} visible={row.get('visible')} "
                        f"{row['seconds']}s tokens={row['prompt_tokens']}+{row['generated_tokens']} · {str(row['result'])[:70]}",
                        flush=True,
                    )
    finally:
        server.stop()
    if args.no_judge:
        print("не оценено:", out)
        return
    table = summary(data["rows"])
    out.with_suffix(".md").write_text(
        f"Модель {data['model']} · профиль {data['profile']} · {datetime.now():%Y-%m-%d}\n\n" + table + "\n",
        encoding="utf8",
    )
    print(table)


if __name__ == "__main__":
    main()

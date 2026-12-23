"""Measurement of the step mode on multi-file tasks (bench/tasks2): Python, JavaScript (node --test) and a web page.

A: one run with «проверки проекта». S: the same task split into steps by the model, each step with the same checks.
Each run uses a fresh copy; the result is judged by hidden checks the agent never sees (bench/judge.py). Usage:
    .venv\\Scripts\\python.exe bench\\modes_ab.py --reps 2 [--profile "Qwen Coding 32K"] [--model Qwen3.8] [--resume FILE]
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
import brief
import judge
import jobs
import paths

TASKS = ROOT / "bench" / "tasks2"
OUT = paths.results()


def one(task_dir, variant, model, ctx, runs, log=None):
    task = (task_dir / "task.txt").read_text(encoding="utf8").strip()
    row = dict(task=task_dir.name, variant=variant, started=datetime.now().isoformat(timespec="seconds"))
    work.RUNS = runs
    judge.setup(task_dir)
    folder = work.prepare(task_dir / "project", model, core.URL, ctx, "dev", task, lambda m: None, "project")
    stats = {}
    offset = log.stat().st_size if log and log.exists() else 0
    t = time.perf_counter()
    try:
        if variant == "S":
            steps = brief.plan(task, work.baseline_agents(folder), folder)
            row["plan"] = steps
            row["result"] = work.run_steps(
                folder, task, steps, "dev", "project", threading.Event(), lambda m: None, stats
            )
        else:
            row["result"] = work.run_job(folder, task, 1, "dev", "project", threading.Event(), lambda m: None, stats)
    except Exception as e:
        row["result"] = "error: " + str(e)[:300]
    row.update(
        seconds=round(time.perf_counter() - t, 1),
        attempts=stats.get("attempts"),
        steps=stats.get("steps", 1),
        checks_passed=stats.get("tests"),
    )
    row["prompt_tokens"], row["generated_tokens"] = jobs.tokens(log, offset) if log else (None, None)
    row["changed"] = work.changes(folder).strip().splitlines()[-1:] or ["0 files"]
    row["hidden"], row["visible"], row["hidden_out"] = judge.judge(folder, task_dir)
    row["folder"] = str(folder)
    return row


def summary(rows):
    lines = ["| Задача | A: скрытые | S: скрытые | A: мин | S: мин | S: шагов |", "|---|---|---|---|---|---|"]
    for name in sorted({r["task"] for r in rows}):
        pick = lambda v: [r for r in rows if r["task"] == name and r["variant"] == v]  # noqa: B023
        a, s = pick("A"), pick("S")
        ok = lambda xs: f"{sum(r['hidden'] for r in xs)}/{len(xs)}"
        avg = lambda xs, k: f"{sum(r[k] or 0 for r in xs) / len(xs) / (60 if k == 'seconds' else 1):.1f}" if xs else "—"
        lines.append(f"| {name} | {ok(a)} | {ok(s)} | {avg(a, 'seconds')} | {avg(s, 'seconds')} | {avg(s, 'steps')} |")
    for v in "AS":
        xs = [r for r in rows if r["variant"] == v]
        if xs:
            lines.append(
                f"\n{v}: решено {sum(r['hidden'] for r in xs)}/{len(xs)}, видимые проверки целы {sum(r['visible'] for r in xs)}/{len(xs)}"
            )
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--profile", default="Qwen Coding 32K")
    ap.add_argument("--model", default="Qwen3.8-35B")
    ap.add_argument("--resume")
    ap.add_argument("--variants", default="AS")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    out = Path(args.resume) if args.resume else OUT / datetime.now().strftime("modes-%Y%m%d-%H%M%S.json")
    data = json.loads(out.read_text(encoding="utf8")) if out.exists() else dict(rows=[])
    exe = core.servers()[0]
    model = next(p for p in core.models() if args.model.lower() in p.name.lower())
    data.update(model=model.name, profile=args.profile)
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
            for i, task_dir in enumerate(sorted(p for p in TASKS.iterdir() if (p / "task.txt").is_file())):
                # Alternate the order so drift (heat, cache) does not favour one variant.
                for variant in [v for v in ("AS" if (i + rep) % 2 == 0 else "SA") if v in args.variants]:
                    if (task_dir.name, variant, rep) in done:
                        continue
                    row = one(task_dir, variant, model_id, ctx, OUT / "runs", server.log)
                    row["rep"] = rep
                    data["rows"].append(row)
                    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf8")
                    print(
                        f"{task_dir.name:9} {variant} rep{rep} hidden={row['hidden']} visible={row['visible']} "
                        f"{row['seconds']}s steps={row['steps']} · {str(row['result'])[:70]}",
                        flush=True,
                    )
    finally:
        server.stop()
    table = summary(data["rows"])
    out.with_suffix(".md").write_text(
        f"Модель {data['model']} · профиль {data['profile']} · {datetime.now():%Y-%m-%d}\n\n" + table + "\n",
        encoding="utf8",
    )
    print(table)


if __name__ == "__main__":
    main()

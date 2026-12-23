"""A/B measurement of the task wizard.

A: the task exactly as a user typed it. B: AGENTS.md from the project, clarifying questions answered with the
model's own defaults, then the composed task. C: the task word for word plus facts collected by code (facts.py). Each run uses a fresh copy; the result is judged by hidden tests
the agent never sees. Usage:
    .venv\\Scripts\\python.exe bench\\brief_ab.py --reps 2 [--profile "Qwen Coding 32K"] [--model Qwen3.8] [--resume FILE]
"""

import argparse
import json
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

# Output redirected to a log file would otherwise use the ANSI code page and fail on Cyrillic.
sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import core
import lab
import work
import brief
import jobs
import paths

TASKS = ROOT / "bench" / "tasks"
OUT = paths.results()
ANSWERS = "empty"


def judge(folder, hidden):
    """(hidden tests passed, visible tests passed, short output)."""
    (folder / "test_zz_hidden.py").write_bytes(hidden.read_bytes())
    run = lambda args: subprocess.run(
        [sys.executable, "-B", "-m", "unittest", *args],
        cwd=folder,
        capture_output=True,
        text=True,
        errors="replace",
        timeout=120,
    )
    h = run(["-q", "test_zz_hidden"])
    (folder / "test_zz_hidden.py").unlink()
    v = run(["discover", "-q"])
    return h.returncode == 0, v.returncode == 0, (h.stdout + h.stderr)[-600:]


def one(task_dir, variant, model, ctx, runs, log=None):
    src = task_dir / "project"
    task = (task_dir / "task.txt").read_text(encoding="utf8").strip()
    row = dict(task=task_dir.name, variant=variant, started=datetime.now().isoformat(timespec="seconds"))
    t0 = time.perf_counter()
    agents = ""
    if variant == "B":
        try:
            agents = brief.describe(src)
            qa = brief.questions(task, agents, src)
            # v2: nobody answers, the questions stay open; v1 passed the model's own suggestions as answers.
            task = brief.compose(task, [(q, "") for q, _ in qa] if ANSWERS == "empty" else qa, agents, src)
        except Exception as e:
            # A wizard failure is a failure of variant B, as it would be for a user.
            row.update(
                wizard_s=round(time.perf_counter() - t0, 1),
                result="wizard error: " + str(e)[:200],
                agent_s=0,
                changed=["0 files"],
                hidden=False,
                visible=True,
                hidden_out="",
                folder="",
            )
            return row
        row.update(questions=len(qa), qa=qa, spec=task, agents_lines=len(agents.splitlines()))
    row["wizard_s"] = round(time.perf_counter() - t0, 1)
    work.RUNS = runs
    folder = work.prepare(src, model, core.URL, ctx, "dev", task, lambda m: None, "no", agents, facts=variant == "C")
    offset = log.stat().st_size if log and log.exists() else 0
    t1 = time.perf_counter()
    try:
        row["result"] = work.run_job(folder, task, 1, "dev", "no", threading.Event(), lambda m: None)
    except Exception as e:
        row["result"] = "error: " + str(e)[:300]
    row["agent_s"] = round(time.perf_counter() - t1, 1)
    row["prompt_tokens"], row["generated_tokens"] = jobs.tokens(log, offset) if log else (None, None)
    row["changed"] = work.changes(folder).strip().splitlines()[-1:] or ["0 files"]
    row["hidden"], row["visible"], row["hidden_out"] = judge(folder, task_dir / "hidden.py")
    row["folder"] = str(folder)
    return row


def rejudge(path):
    """Grade saved copies again, e.g. after a hidden test was corrected. The agent is not run."""
    data = json.loads(Path(path).read_text(encoding="utf8"))
    for r in data["rows"]:
        if r.get("folder") and Path(r["folder"]).is_dir():
            r["hidden"], r["visible"], r["hidden_out"] = judge(Path(r["folder"]), TASKS / r["task"] / "hidden.py")
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf8")
    return data


def summary(rows):
    variants = [v for v in "ABC" if any(r["variant"] == v for r in rows)]
    lines = [
        "| Задача | "
        + " | ".join(f"{v}: скрытые тесты" for v in variants)
        + " | "
        + " | ".join(f"{v}: время, с" for v in variants)
        + " |",
        "|---|" + "---|" * 2 * len(variants),
    ]
    ok = lambda xs: f"{sum(r['hidden'] for r in xs)}/{len(xs)}" if xs else "—"
    t = lambda xs: f"{sum(r.get('wizard_s', 0) + r['agent_s'] for r in xs) / len(xs):.0f}" if xs else "—"
    for name in sorted({r["task"] for r in rows}):
        cell = lambda v: [r for r in rows if r["task"] == name and r["variant"] == v]  # noqa: B023
        lines.append(
            f"| {name} | "
            + " | ".join(ok(cell(v)) for v in variants)
            + " | "
            + " | ".join(t(cell(v)) for v in variants)
            + " |"
        )
    for v in variants:
        xs = [r for r in rows if r["variant"] == v]
        solved = sum(r["hidden"] for r in xs)
        spent = [r["prompt_tokens"] + r["generated_tokens"] for r in xs if r.get("prompt_tokens") is not None]
        per = (
            f", токенов на решённую задачу {sum(spent) / solved:,.0f}".replace(",", " ")
            if spent and solved and len(spent) == len(xs)
            else ""
        )
        lines.append(
            f"\n{v}: решено {solved}/{len(xs)}, видимые тесты целы {sum(r['visible'] for r in xs)}/{len(xs)}, "
            f"без правок {sum(str(r['result']).startswith(work.NOCHANGE) for r in xs)}{per}"
        )
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--profile", default="Qwen Coding 32K")
    ap.add_argument("--model", default="Qwen3.8-35B")
    ap.add_argument("--exe", default=None)
    ap.add_argument("--resume")
    ap.add_argument("--rejudge")
    ap.add_argument("--answers", choices=["empty", "defaults"], default="empty", help="empty: wizard v2; defaults: v1")
    ap.add_argument("--variants", default="AB", help="any of A (plain), B (wizard), C (task + facts), e.g. AC")
    args = ap.parse_args()
    global ANSWERS
    ANSWERS = args.answers
    if args.rejudge:
        data = rejudge(args.rejudge)
        print(summary(data["rows"]))
        return
    OUT.mkdir(parents=True, exist_ok=True)
    out = Path(args.resume) if args.resume else OUT / datetime.now().strftime("ab-%Y%m%d-%H%M%S.json")
    data = json.loads(out.read_text(encoding="utf8")) if out.exists() else dict(profile=args.profile, rows=[])
    exe = Path(args.exe) if args.exe else core.servers()[0]
    model = next(p for p in core.models() if args.model.lower() in p.name.lower())
    data.update(model=model.name, exe=str(exe), profile=args.profile)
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
            for i, task_dir in enumerate(sorted(p for p in TASKS.iterdir() if p.is_dir())):
                # Alternate the order so drift (heat, cache) does not favour one variant.
                order = args.variants if (i + rep) % 2 == 0 else args.variants[::-1]
                for variant in order:
                    if (task_dir.name, variant, rep) in done:
                        continue
                    row = one(task_dir, variant, model_id, ctx, OUT / "runs", server.log)
                    row["rep"] = rep
                    data["rows"].append(row)
                    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf8")
                    print(
                        f"{task_dir.name:9} {variant} rep{rep} hidden={row['hidden']} visible={row['visible']} "
                        f"wizard={row['wizard_s']}s agent={row['agent_s']}s · {str(row['result'])[:60]}",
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

from i18n import tr
import csv
import re
import sqlite3
import json
import time
import statistics
from datetime import datetime
import core as c

plans = {}


def group(label, variants):
    names = []
    for ctx, t, mode, kv, fa in variants:
        name = f"Code {ctx}K {t}T {mode} {kv} {fa}"
        args = ["--fit", "on", "--fit-target", "1024", "-c", str(ctx * 1024), "-t", str(t), "-ctk", kv, "-ctv", kv]
        if fa == "on":
            args += ["-fa", "on"]
        if mode == "none":
            args += ["--load-mode", "none"]
        c.template(name, args, replace=True)
        names.append(name)
    plans[label] = names


group("16K · потоки", [(16, t, "default", "f16", "auto") for t in (12, 16, 24)])
group("Контекст · 16T", [(k, 16, "default", "f16", "auto") for k in (4, 8, 16, 32)])
group(
    "KV и FA · 16K",
    [(16, 16, "default", kv, fa) for kv, fa in [("f16", "auto"), ("f16", "on"), ("q8_0", "on"), ("q4_0", "on")]],
)
group("Load · 16K", [(16, 16, m, "f16", "auto") for m in ("default", "none")])
plans["Все серии"] = list(dict.fromkeys(n for groupnames in plans.values() for n in groupnames))
plans["Текущий профиль"] = []
fields = "stamp model engine profile args speed prompt ttft samples series input_tokens output_tokens ctx seconds ram_gib vram_mib temp_c watts".split()


def rows(row=None):
    c.history()
    with sqlite3.connect(c.DB) as db:
        db.execute("CREATE TABLE IF NOT EXISTS code_runs (" + ",".join(fields) + ")")
        if row:
            db.execute("INSERT INTO code_runs VALUES (" + ",".join("?" for _ in fields) + ")", row)
        return db.execute("SELECT * FROM code_runs ORDER BY rowid DESC").fetchall()


def export(path):
    data = rows()
    with sqlite3.connect(c.DB) as db:
        old = db.execute("SELECT * FROM runs ORDER BY rowid DESC").fetchall()
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(fields)
        for r in data + [(*x, "short-v2", None, 256, None, None, None, None, None, None) for x in old]:
            w.writerow(["'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@")) else v for v in r])


def context():
    props = c.api("/props", timeout=8)
    return int(props.get("default_generation_settings", {}).get("n_ctx") or props.get("n_ctx") or 0)


def tokens(count):
    text = "".join(
        f"def total_{i}(values):\n    return sum(v for v in values if v > {i})\n\n" for i in range(count // 12 + 8)
    )

    def encode(t):
        return c.api("/tokenize", {"content": t, "add_special": False}, timeout=30)["tokens"]

    end = encode("\n# Review the above functions and refactor them into one reusable function.\n")
    ids = encode(text)[: count - len(end)] + end
    if len(ids) != count or not all(isinstance(i, int) for i in ids):
        raise ValueError(tr("Ошибка токенизации"))
    return ids


def measure(ids, out, abort):
    begin = time.perf_counter()
    first = None
    metrics = {}

    def take(chunk):
        nonlocal first
        if abort.is_set():
            raise InterruptedError(tr("Прервано"))
        if chunk.get("truncated"):
            raise ValueError(tr("Запрос обрезан"))
        if chunk.get("content") and first is None:
            first = 1000 * (time.perf_counter() - begin)
        metrics.update(chunk.get("timings") or {})

    c.api(
        "/completion",
        dict(prompt=ids, n_predict=out, cache_prompt=False, temperature=0, seed=42, stream=True, ignore_eos=True),
        900,
        take,
    )
    elapsed = time.perf_counter() - begin
    if not first or metrics.get("predicted_n") != out or abs(metrics.get("prompt_n", -1) - len(ids)) > 1:
        raise ValueError(
            tr(
                "Неполный замер: {metrics} → {metrics2}",
                metrics=metrics.get("prompt_n"),
                metrics2=metrics.get("predicted_n"),
            )
        )
    return [metrics["predicted_per_second"], metrics["prompt_per_second"], first, elapsed, metrics["prompt_n"]]


def record(sel, series, size, out, ctx, runs, peaks):
    e, m, n = sel
    v, p, t, seconds, _ = map(statistics.median, zip(*runs, strict=False))
    row = (
        datetime.now().isoformat(timespec="seconds"),
        str(m),
        str(e),
        n,
        json.dumps(c.PROFILES[n]),
        v,
        p,
        t,
        json.dumps(runs),
        series,
        size,
        out,
        ctx,
        seconds,
        *peaks,
    )
    rows(row)
    return row


def server_tokens(log, offset):
    """Prompt and generated tokens the server reported after offset in its log."""
    try:
        with open(log, "rb") as f:
            f.seek(offset)
            text = f.read().decode(errors="replace")
    except (OSError, TypeError):
        return None, None
    count = lambda kind: sum(int(n) for n in re.findall(kind + r" time =\s*[\d.]+ ms /\s*(\d+) tokens", text))
    return count("prompt eval"), count(r"\|\s+eval")

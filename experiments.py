from i18n import tr
import ast
import csv
import html
import json
import operator
import os
import re
import sqlite3
import statistics
import subprocess
import time
from pathlib import Path
from datetime import datetime
import core as c

BASE = "Qwen Coding 32K"
c.template(BASE, "--fit on --fit-target 1024 -c 32768 -t 16 --load-mode none -ctk f16 -ctv f16 -fa auto".split())
PRESETS = {
    "Быстрый": (512, 128),
    "Чат": (2048, 512),
    "Код": (4096, 1024),
    "Модуль": (8192, 1024),
    "Рефакторинг": (16384, 2048),
    "Агент": (24576, 2048),
    "Стресс": (28672, 2048),
    "Длинный ответ": (4096, 4096),
}
MODES = {
    "run": tr("Замер"),
    "ctx": tr("Контекст"),
    "cache": tr("KV-кеш"),
    "quality": tr("Задачи Python"),
    "soak": tr("Стабильность"),
    "compare": tr("Две модели"),
    "tune": tr("Подбор 32K"),
    "agent": tr("OpenCode · оценка"),
}
DETAIL = {
    "run": tr("Синтетический Python · меняйте размеры вручную или выберите шаблон."),
    "ctx": tr("Вход 512 → 2048 → 4096 → 8192 → 16384 → 24576 → 28672. Выход фиксирован."),
    "cache": tr("Холодный → повтор → +256 → +1024 → правка в середине. Выход задаётся ниже."),
    "quality": tr("3 задачи на целочисленные выражения · 256 токенов на ответ · без запуска чужого кода."),
    "soak": tr("Непрерывные запросы выбранного размера. Число повторов задаёт длительность в запросах."),
    "compare": tr("Текущая и вторая модель с одинаковым профилем. Будет перезапуск и сброс чата."),
    "tune": tr("6 вариантов 32K · 12/16/24 потока × default/none."),
    "agent": tr("Синтетический цикл · код, дополнение +256, три задачи. Итог — баллы и время."),
}
TUNING = []
for t in [12, 16, 24]:
    for load in ["default", "none"]:
        name = f"Opt 32K {t}T {load}"
        c.template(
            name,
            f"--fit on --fit-target 1024 -c 32768 -t {t} -ctk f16 -ctv f16 -fa auto".split()
            + (["--load-mode", "none"] if load == "none" else []),
            replace=True,
        )
        TUNING.append(name)


def win_sensors():
    if os.name != "nt":
        return None, None
    script = """$p=Get-CimInstance Win32_PageFileUsage -ErrorAction SilentlyContinue
$t=Get-CimInstance -Namespace root/LibreHardwareMonitor -ClassName Sensor -ErrorAction SilentlyContinue | Where-Object { $_.SensorType -eq 'Temperature' -and $_.Name -eq 'CPU Package' } | Select-Object -First 1
@{page=$(if($p){($p|Measure-Object CurrentUsage -Sum).Sum});cpu=$t.Value}|ConvertTo-Json -Compress"""
    try:
        data = json.loads(
            subprocess.check_output(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                timeout=8,
                stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        )
        return data.get("page"), data.get("cpu")
    except Exception:
        return None, None


def ask(ids, n, abort, cache=False):
    timings = {}
    first = None
    begin = time.perf_counter()

    def take(d):
        nonlocal first
        if abort.is_set():
            raise InterruptedError()
        if d.get("truncated") or d.get("error"):
            raise ValueError(tr("Обрезка входа или ошибка API"))
        if first is None and d.get("content"):
            first = (time.perf_counter() - begin) * 1000
        timings.update(d.get("timings") or {})

    if abort.is_set():
        raise InterruptedError()
    c.api(
        "/completion",
        dict(
            prompt=ids, n_predict=n, stream=True, temperature=0, cache_prompt=cache, id_slot=0, ignore_eos=True, seed=42
        ),
        900,
        take,
    )
    p = timings.get("prompt_n")
    if p is None or first is None or timings.get("predicted_n") != n or not timings.get("predicted_per_second"):
        raise ValueError(tr("Нет полных данных timings"))
    if not cache and abs(len(ids) - p) > 1:
        raise ValueError(tr("Вход {ids}, обработано {p}. Проверьте кеш.", ids=len(ids), p=p))
    reused = timings.get("cache_n")
    origin = "API"
    if reused is None:
        reused = max(0, len(ids) - p)
        origin = tr("оценка")
    if abs(reused + p - len(ids)) > 1:
        reused = None
        origin = tr("нет данных")
    return dict(
        seconds=time.perf_counter() - begin,
        ttft=first,
        speed=timings["predicted_per_second"],
        prompt=timings.get("prompt_per_second") or 0,
        processed=p,
        reused=reused,
        cache_pct=min(100, 100 * reused / len(ids)) if reused is not None else None,
        source=origin,
    )


TASKS = [
    ("the square of the difference of x and y", lambda x, y: (x - y) ** 2),
    ("the number of boxes needed for x items and capacity y (round up)", lambda x, y: (x + y - 1) // y),
    ("the sum of all integer multiples of y from 1 through x inclusive", lambda x, y: y * (x // y) * (x // y + 1) // 2),
]
OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}


def check_expression(text, expected):
    def calc(n, x, y):
        if isinstance(n, ast.Name) and n.id in ("x", "y"):
            return x if n.id == "x" else y
        if isinstance(n, ast.Constant) and type(n.value) is int and abs(n.value) < 10000:
            return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -calc(n.operand, x, y)
        if isinstance(n, ast.BinOp) and type(n.op) in OPS:
            a, b = calc(n.left, x, y), calc(n.right, x, y)
            if isinstance(n.op, ast.Pow) and b not in (0, 1, 2, 3):
                raise ValueError()
            r = OPS[type(n.op)](a, b)
            if r.bit_length() <= 64:
                return r
        raise ValueError()

    try:
        text = re.sub(r"^\s*```(?:python)?\s*|\s*```\s*$", "", text).strip()
        if len(text) > 240:
            return False
        tree = ast.parse(text, mode="eval").body
        return all(calc(tree, x, y) == expected(x, y) for x in [0, 1, 5, 8, 12, 19, 100, 101] for y in [1, 2, 3, 7, 11])
    except Exception:
        return False


def quality(abort):
    marks = []
    for task, fn in TASKS:
        if abort.is_set():
            raise InterruptedError()
        prompt = (
            "Return ONLY a Python integer expression for "
            + task
            + ". x >= 0, y > 0. Allowed: x y integers + - * **2 // % parentheses. No imports, no calls, no explanation."
        )
        answer = c.api(
            "/v1/chat/completions",
            dict(
                model="local",
                messages=[{"role": "user", "content": prompt}],
                temperature=0,
                max_tokens=256,
                chat_template_kwargs={"enable_thinking": False},
            ),
            180,
        )
        marks.append(int(check_expression(answer["choices"][0]["message"]["content"] or "", fn)))
    return marks


def cases(mode, size, out, ctx):
    if mode == "quality":
        return [("Python", 0, 0)]
    if mode == "ctx":
        return [(str(n), n, out) for n in (512, 2048, 4096, 8192, 16384, 24576, 28672) if n + out + 2 <= ctx]
    if mode in ("cache", "agent"):
        return (
            [
                ("Холодный", size, out),
                ("Повтор", size, out),
                ("+256", size + 256, out),
                ("+1024", size + 1024, out),
                ("Правка 50%", size, out),
            ]
            if mode == "cache"
            else [("Цикл", size + 256, out)]
        )
    return [("Запрос", size, out)]


def trial(mode, label, size, out, abort, base, extra):
    if mode == "quality":
        start = time.monotonic()
        marks = quality(abort)
        return dict(seconds=time.monotonic() - start, passed=sum(marks), marks=marks)
    if mode == "agent":
        cold = ask(base, out, abort)
        warm = ask(base + extra[:256], out, abort, True)
        marks = quality(abort)
        elapsed = cold["seconds"] + warm["seconds"]
        warm.update(
            seconds=elapsed,
            passed=sum(marks),
            marks=marks,
            cold_s=cold["seconds"],
            score=round(100 * sum(marks) / 3 * min(1, (len(base) / 400 + 2 * out / 40) / elapsed), 1),
        )
        return warm
    if mode != "cache" or label == "Холодный":
        return ask(base, out, abort)
    # A one-token seed often has no decode timings. Only the measured reply needs them.
    if abort.is_set():
        raise InterruptedError()
    c.api(
        "/completion",
        dict(prompt=base, n_predict=1, stream=False, cache_prompt=False, id_slot=0, temperature=0, ignore_eos=True),
        900,
    )
    ids = base.copy()
    if label.startswith("+"):
        ids += extra[: int(label[1:])]
    if label.startswith("Правка"):
        i = len(ids) // 2
        ids[i] = next((v for v in extra if v != ids[i]), ids[i])
        if ids[i] == base[i]:
            raise ValueError(tr("Не найден другой токен для правки"))
    return ask(ids, out, abort, True)


def store(row=None):
    with sqlite3.connect(c.DB) as db:
        db.execute("CREATE TABLE IF NOT EXISTS experiments (payload TEXT NOT NULL)")
        if row is not None:
            db.execute("INSERT INTO experiments VALUES (?)", (json.dumps(row, ensure_ascii=False, allow_nan=False),))
            return
        return [json.loads(v) for (v,) in db.execute("SELECT payload FROM experiments ORDER BY rowid DESC")]


def summarize(meta, runs, peaks):
    row = dict(meta, samples=runs, count=len(runs))
    for k in ("seconds", "speed", "ttft", "prompt", "processed", "reused", "cache_pct", "passed", "score"):
        vals = [r[k] for r in runs if r.get(k) is not None]
        if vals:
            row[k] = round(statistics.median(vals), 3)
            row[k + "_mean"] = round(statistics.mean(vals), 3)
            row[k + "_sd"] = round(statistics.pstdev(vals), 3)
    row.update(zip(("ram_gib", "vram_mib", "gpu_c", "watts", "page_mib", "cpu_c"), peaks, strict=False))
    row["source"] = runs[-1].get("source", "")
    store(row)
    return row


def export(root):
    rows = store()
    if not rows:
        raise ValueError(tr("Нет замеров Лаборатории"))
    stem = root / datetime.now().strftime("Lab-%Y%m%d-%H%M%S")
    with stem.with_suffix(".csv").open("w", encoding="utf-8-sig", newline="") as f:
        headers = list(dict.fromkeys(k for r in rows for k in r))
        w = csv.DictWriter(f, fieldnames=headers, delimiter=";")
        w.writeheader()
        for r in rows:
            w.writerow(
                {
                    k: json.dumps(v, ensure_ascii=False)
                    if isinstance(v, list)
                    else "'" + v
                    if isinstance(v, str) and v.startswith(("=", "+", "-", "@"))
                    else v
                    for k, v in r.items()
                }
            )
    esc = lambda s: html.escape(str(s))
    page = [
        "<meta charset=utf-8><title>"
        + c.NAME
        + " · "
        + c.VERSION
        + tr(
            "</title><style>body{font:16px system-ui;background:#101a28;color:#e2ecf4;margin:4%}h2{color:#69dfca}td,th{padding:7px;text-align:right;border-bottom:1px solid #345}b{display:inline-block;background:#3287c8;height:12px}summary{cursor:pointer;padding:12px}</style><h1>LocalAI · Лаборатория</h1><p>Медианы по запросам. Разброс σ по времени указан в секундах. Графики масштабируются внутри серии.</p>"
        )
    ]
    for batch in dict.fromkeys(r["batch"] for r in rows):
        group = [r for r in reversed(rows) if r["batch"] == batch]
        page.append(f"<h2>{esc(batch)} · {esc(MODES[group[0]['mode']])}</h2>")
        for key, title in [
            ("speed", tr("Генерация · ток/с")),
            ("ttft", tr("До текста · мс")),
            ("seconds", tr("Весь запрос · с")),
        ]:
            mx = max(r.get(key, 0) for r in group)
            if mx:
                page.append("<h3>" + title + "</h3>")
                for r in group:
                    page.append(
                        f'<div>{esc(Path(r["model"]).stem)} · {esc(r["profile"])} · {esc(tr(r["label"]))} ({r["input"]}) <b style="width:{40 * r.get(key, 0) / mx}%"></b> {r.get(key, "—")}</div>'
                    )
        page.append(
            "<table><tr>"
            + "".join(
                "<th>" + x + "</th>"
                for x in tr("Тест Вход Выход N Медиана Среднее σ Кеш% RAM VRAM Подкачка CPU°C GPU°C Баллы").split()
            )
            + "</tr>"
        )
        for r in group:
            page.append(
                "<tr>"
                + "".join(
                    "<td>" + esc(r.get(k, "—")) + "</td>"
                    for k in "label input output count seconds seconds_mean seconds_sd cache_pct ram_gib vram_mib page_mib cpu_c gpu_c score".split()
                )
                + "</tr>"
            )
        page.append(
            tr("</table><details><summary>Параметры и сырые данные</summary><pre>")
            + esc(json.dumps(group, indent=2, ensure_ascii=False))
            + "</pre></details>"
        )
    file = stem.with_suffix(".html")
    file.write_text("".join(page), encoding="utf8")
    return file

"""Measurement of imurd AI on this computer, for the author: 4 child tasks that start from a working page and 5
agent tasks, with the model and profile the setup wizard chose here. Each task runs in a fresh copy and is judged
by hidden checks the model never sees. The result is one zip file: the hardware, the model, and per task whether it
was solved, how long it took and how many tokens it used. No user name, no paths, no files of yours, no logs.
Run run-bench.bat (Windows) or run-bench.sh (Linux) from this folder, which lies inside the folder of the program."""

import json
import os
import platform
import re
import secrets
import shutil
import sys
import time
import zipfile
from pathlib import Path

KIT = Path(__file__).resolve().parent
APP = KIT.parent
os.environ["IMURD_BENCH"] = str(KIT / "data")
sys.path[:0] = [str(APP), str(KIT / "bench")]


def say(text):
    print(text, flush=True)


def main():
    if not (APP / "core.py").is_file():
        sys.exit("Положите папку набора внутрь папки imurd AI (рядом с start.bat) и запустите снова.")
    import core
    import hardware

    core.save_settings = lambda: None
    try:
        state = json.loads(core.STATE.read_text(encoding="utf8"))
    except (OSError, ValueError):
        state = {}
    model = Path(state.get("model", ""))
    profile = state.get("profile")
    if not model.is_file() or profile not in core.PROFILES:
        sys.exit(
            "Сначала пройдите мастер в imurd AI: он подберёт и скачает модель для этого компьютера. Затем запустите замер снова."
        )
    missing = [n for n in ("git", "opencode") if not shutil.which(n)]
    if missing:
        sys.exit(
            "Не найдены: "
            + ", ".join(missing)
            + ". Установите их кнопками на вкладке «Задача» в imurd AI и запустите замер снова."
        )
    import preview

    if not preview.browser():
        sys.exit("Нужен браузер Edge, Chrome или Chromium: страницы детских заданий проверяются в нём.")
    data = KIT / "data"
    shutil.rmtree(data, ignore_errors=True)
    (data / "results").mkdir(parents=True)
    hw = hardware.detect()
    say(f"Компьютер: {hardware.describe(hw)}")
    say(f"Модель: {model.name} · профиль {profile}")
    say("Замер идёт сам, от 30 минут до нескольких часов. Компьютер можно не трогать, но не выключайте его.")
    started = time.time()
    rows = []
    import runpy

    for part in ("kids", "agent"):
        before = set((data / "results").glob("harness-*.json"))
        sys.argv = [
            "harness_ab.py",
            "--variants",
            "O",
            "--reps",
            "1",
            "--tasks",
            str(KIT / "tasks" / part),
            "--model",
            model.name,
            "--profile",
            profile,
        ]
        say(f"\n== {'Детские задания' if part == 'kids' else 'Задания агента'}")
        try:
            runpy.run_path(str(KIT / "bench" / "harness_ab.py"), run_name="__main__")
        except SystemExit:
            pass
        except Exception as e:
            say(f"Часть «{part}» остановилась: {e!r}"[:300])
        for f in set((data / "results").glob("harness-*.json")) - before:
            for r in json.loads(f.read_text(encoding="utf8")).get("rows", []):
                rows.append(
                    dict(
                        part=part,
                        task=r["task"],
                        solved=r.get("hidden"),
                        checks=r.get("visible"),
                        seconds=r.get("seconds"),
                        prompt_tokens=r.get("prompt_tokens"),
                        generated_tokens=r.get("generated_tokens"),
                        result=clean(str(r.get("result", "")))[:160],
                    )
                )
    report = dict(
        kit=1,
        date=time.strftime("%Y-%m-%d"),
        minutes=round((time.time() - started) / 60),
        version=core.VERSION,
        os=platform.platform(terse=True),
        cpu=clean(platform.processor()),
        hardware={k: hw.get(k) for k in ("gpus", "cuda", "ram_gib", "cores", "threads", "arch")},
        model=model.name,
        profile=profile,
        profile_args=core.PROFILES[profile],
        speed=speeds(data / "results"),
        rows=rows,
    )
    report = json.loads(clean(json.dumps(report, ensure_ascii=False)))
    name = KIT / f"zamer-{time.strftime('%Y%m%d')}-{secrets.token_hex(2)}.zip"
    with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.json", json.dumps(report, ensure_ascii=False, indent=1))
        z.writestr("report.md", table(report))
    say("\n" + table(report))
    say(f"\nГотово. Передайте автору файл:\n{name}\nВ нём только то, что выше: железо, модель и результаты заданий.")


def clean(text):
    """No user name and no paths of this computer in the report."""
    for p in {str(Path.home()), str(APP), str(KIT)}:
        for form in (p, p.replace("\\", "\\\\"), p.replace("\\", "/")):
            text = text.replace(form, "~")
    user = os.environ.get("USERNAME") or os.environ.get("USER")
    if user and len(user) > 2:
        text = re.sub(re.escape(user), "user", text, flags=re.I)
    return re.sub(r'[A-Za-z]:\\\\?[^\s"\']+', "<path>", text)


def speeds(results):
    """Prompt reading and generation speed reported by the server, averaged over the run."""
    import statistics

    text = "".join(f.read_text(encoding="utf8", errors="replace") for f in results.glob("*.log"))
    prompt = [float(x) for x in re.findall(r"prompt eval time =.*?([\d.]+) tokens per second", text)]
    gen = [float(x) for x in re.findall(r"\|\s+eval time =.*?([\d.]+) tokens per second", text)]
    return dict(
        prompt_tok_s=round(statistics.median(prompt), 1) if prompt else None,
        gen_tok_s=round(statistics.median(gen), 1) if gen else None,
    )


def table(r):
    gpus = (
        ", ".join(
            f"{g.get('name')} {round((g.get('vram_mib') or 0) / 1024, 1)} GiB" for g in r["hardware"].get("gpus") or []
        )
        or "нет"
    )
    lines = [
        f"# Замер imurd AI {r['version']} · {r['date']}",
        "",
        f"- Система: {r['os']}",
        f"- Процессор: {r['cpu']} · ядер {r['hardware']['cores']}/{r['hardware']['threads']}",
        f"- Память: {r['hardware']['ram_gib']} ГиБ · видеокарта: {gpus}",
        f"- Модель: {r['model']} · профиль {r['profile']}",
        f"- Скорость: чтение {r['speed']['prompt_tok_s']} ток/с, ответ {r['speed']['gen_tok_s']} ток/с · всего {r['minutes']} мин",
        "",
        "| часть | задание | решено | время, с | токены | итог |",
        "|---|---|---|---|---|---|",
    ]
    for x in r["rows"]:
        lines.append(
            f"| {x['part']} | {x['task']} | {'да' if x['solved'] else 'нет'} | {x['seconds']} | {x['prompt_tokens']}+{x['generated_tokens']} | {x['result'][:70]} |"
        )
    solved = sum(bool(x["solved"]) for x in r["rows"])
    lines += ["", f"Решено {solved} из {len(r['rows'])}."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()

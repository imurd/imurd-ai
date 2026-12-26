"""imurd in a plain console: the default start of imurd.exe, start.bat and start.sh. A checklist of the launch
options this computer gains from, llama-server with its chat in the browser, then projects: OpenCode opens in an
isolated copy of a folder in this same console, and its edits go into the folder only after a yes.
Text can be copied and pasted as anywhere in the console. imurd --tui opens the window with tabs."""

import json
import os
import re
import signal
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

import psutil
from rich.markdown import Markdown
from rich.markup import escape
from rich.text import Text

import companions
import core
import docsearch
import hardware
import i18n
import provision
import router
import shelf
import storage
import research as research_pipeline
import ui
import updates
import userpath
import starters
import webchat
import work
from i18n import tr

PROFILE = "Console"
CONTEXTS = (8192, 16384, 24576, 32768, 65536)
OWN_PAGE = len(starters.STARTERS) - 1
# Answers in both languages: a Russian keyboard left on gives й for q.
QUIT = {"q", "exit", tr("й"), tr("выход")}
DELETE = {"d", "del", tr("у"), tr("удалить")}
YES = {"y", "yes", tr("д"), tr("да")}
NO = {"n", "no", tr("н"), tr("нет")}


def say(text=""):
    print(text, flush=True)


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        return "q"


def help_text(exe):
    """llama-server --help of this build, to offer only the options it has."""
    try:
        return subprocess.run([str(exe), "--help"], capture_output=True, text=True, errors="replace", timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


class Options:
    """The checklist. Choices are kept in settings.json "console"; MTP and n-gram in the keys the server reads."""

    def __init__(self, hw, exe, model, backend):
        self.hw, self.exe, self.model, self.backend = hw, exe, model, backend
        self.flags = help_text(exe)
        # A better model of the catalog for this PC that is not downloaded yet: named once above the checklist.
        best = hardware.recommend(hw, backend)[1]
        self.better = best if not provision.local_model(best) else None
        self.moe = provision.is_moe(model)
        self.mtp = core.drafter(model) is not None
        base = hardware.profile(hw, backend, core.resident_size(model) / hardware.GIB)[1]
        self.base = base
        # Choices are remembered for the model they were made with; another model starts from its own defaults.
        saved = core.CFG.get("console", {})
        saved = saved if saved.get("model") == str(model) else {}
        ctx = int(base[base.index("-c") + 1]) if "-c" in base else 16384
        self.state = {
            "moe": saved.get("moe", self.moe and backend != "cpu"),
            "mtp": core.CFG.get("mtp", True),
            "ngram": core.CFG.get("ngram", True),
            "q8": saved.get("q8", "q8_0" in base),
            "disk": saved.get("disk", False),
            "web": core.CFG.get("console", {}).get("web", False),
            "ctx": saved.get("ctx", ctx),
        }

    def rows(self):
        """(key, title, gain) of the options this model and this build can use."""
        rows = []
        if self.moe and "--moe-cache-fit" in self.flags:
            rows.append(
                ("moe", tr("MoE: эксперты в ОЗУ, остальное в видеопамяти"), tr("обработка запроса ×2.5 на Qwen4"))
            )
        if self.mtp:
            rows.append(("mtp", tr("MTP: модель угадывает следующие токены"), tr("+11–13 %, качество то же")))
        rows.append(("ngram", tr("n-gram: повторы уже написанного текста"), tr("чтение файлов агентом ×2–6")))
        rows.append(("q8", tr("Сжатый кеш q8_0"), tr("окно в 2 раза больше в той же памяти")))
        if "--cache-disk" in self.flags:
            rows.append(("disk", tr("Кеш запросов на диске"), tr("повторный запуск 0.2 с вместо 15 с на Qwen4")))
        rows.append(
            ("web", tr("Агент ищет и читает в интернете"), tr("свежие данные; запросы уходят в Exa и на сайты"))
        )
        return rows

    def args(self, model=None):
        """The profile from the profile of this PC and the checklist: of the chosen model, or of another model of the
        chat's list, which keeps the window this PC has room for with it."""
        other = model is not None and Path(model) != Path(self.model)
        base = (
            hardware.profile(self.hw, self.backend, core.resident_size(model) / hardware.GIB)[1] if other else self.base
        )
        ctx = int(base[base.index("-c") + 1]) if other and "-c" in base else self.state["ctx"]
        moe = provision.is_moe(model) if other else self.moe
        # The profile of this PC without the window and the cache type: the checklist sets them.
        args, it = [], iter(base)
        for a in it:
            if a in ("-c", "-ctk", "-ctv"):
                next(it, None)
            else:
                args.append(a)
        args += ["-c", str(ctx)]
        if self.state["q8"]:
            args += ["-ctk", "q8_0", "-ctv", "q8_0"]
            if "-fa" not in args:
                args += ["-fa", "on"]
        if self.state["moe"] and moe and "--moe-cache-fit" in self.flags:
            args.append("--moe-cache-fit")
        limit = hardware.cache_ram(self.hw.get("ram_gib") or 0)
        if limit and "--cache-ram" in self.flags:
            args += ["--cache-ram", str(limit)]
        if self.state["disk"] and any(k == "disk" for k, _, _ in self.rows()):
            # llama-server refuses a folder that is not there yet.
            (core.HOME / "prompt-cache").mkdir(parents=True, exist_ok=True)
            args += ["--cache-disk", str(core.HOME / "prompt-cache"), "--cache-disk-min-tokens", "512"]
        return args

    def save(self):
        core.CFG["mtp"], core.CFG["ngram"] = self.state["mtp"], self.state["ngram"]
        core.CFG["console"] = {k: self.state[k] for k in ("moe", "q8", "disk", "ctx", "web")} | {
            "model": str(self.model)
        }
        core.PROFILES[PROFILE] = self.args()
        core.save_settings()


def purpose(path):
    """What a model is for, short: the catalog note, else what its size suits."""
    entry = router.entry_of(path)
    suits = hardware.suits(Path(path).name)
    return entry["note"] if entry else suits[0] if suits else ""


def fresh(path):
    """The knowledge column: the cutoff the vendor states, "≤ release" when it states none, "" when unknown."""
    dates = hardware.knowledge_dates(Path(path).name)
    if not dates:
        return ""
    return dates[0] or "≤ " + dates[1]


def short_pc(hw):
    """RTX 4070 Laptop GPU · 8 ГБ · ОЗУ 32 ГБ"""
    gpu = next((g for g in hw["gpus"] if not g["integrated"]), None)
    card = (
        tr(
            "{name} · {gib:.0f} ГБ",
            name=re.sub(r"^(NVIDIA|AMD|Intel\(R\)) (GeForce )?", "", gpu["name"]),
            gib=gpu["vram_mib"] / 1024,
        )
        if gpu
        else tr("без видеокарты")
    )
    return card + " · " + tr("ОЗУ {gib:.0f} ГБ", gib=hw["ram_gib"])


# The row under the models on the disk that opens the list of models to download.
MORE = "more"


def model_rows(hw, backend, current, only_downloads=False, fold=True):
    """(items, rows): the models on the disk, ranked, and one row «Скачать другую модель…» for the ones to download;
    with no model on the disk yet, those are listed at once. The best one for this PC stays in sight when it is not
    downloaded. only_downloads: only the models to download."""
    best, best_path, here, outdated, missing = shelf.offer(hw, backend)
    if only_downloads:
        here = []
    elif fold and here and missing:
        shown = [e for e in missing if e is best]
        items, rows = model_rows_of([*here, *shown], best, best_path, outdated, current)
        rest = len(missing) - len(shown)
        if not rest:
            return items, rows
        more = Text("  ")
        more.append(tr("＋ Скачать другую модель…"), style="cyan")
        more.append("  " + tr("подходящих этому ПК: {n}", n=rest), style="dim")
        return [*items, MORE], [*rows, more]
    return model_rows_of([*here, *missing], best, best_path, outdated, current)


def model_rows_of(items, best, best_path, outdated, current):
    here = [i for i in items if isinstance(i, Path)]
    missing = [i for i in items if not isinstance(i, Path)]
    names = [router.short_name(p) for p in here] + [router.short_name(e["file"]) for e in missing]
    width = max([len(n) for n in names] + [10])
    rows = []
    for item, name in zip(items, names, strict=True):
        path = item if isinstance(item, Path) else Path(item["file"])
        best_one = item is best or (best_path is not None and item == best_path)
        old = outdated.get(item) if isinstance(item, Path) else None
        row = Text()
        row.append("★ " if best_one else "  ", style="yellow")
        row.append(f"{name:<{width}}  ", style="dim" if old else "")
        if isinstance(item, Path):
            state = tr("выбрана") if item == current else tr("готова")
            row.append(f"{state:<10}", style="green" if item == current else "")
        else:
            row.append(f"{'↓ ' + tr('{gib:.0f} ГБ', gib=item['gib']):<10}", style="cyan")
        # old is on the disk already: the row says this one can go, not that something new came out.
        what = (
            tr("устарела: есть {name} · удалить — d", name=router.short_name(old))
            if old
            else (tr("лучшая для этого ПК") if best_one else purpose(path))
        )
        knows = fresh(path)
        row.append("  " + what[:60] + (f" · {tr('знания')} {knows}" if knows else ""), style="dim")
        if (
            (core.projector(item) or provision.photos(item))
            if isinstance(item, Path)
            else provision.seeing(item.get("repo"), item["file"])
        ):
            row.append(" · " + tr("видит фото"), style="dim")
        rows.append(row)
    return items, rows


def downloads(session):
    """The models to download that suit this PC; Enter downloads one and chooses it. Returns a message or None."""
    items, rows = model_rows(session.hw, session.backend, session.model, only_downloads=True)
    if not items:
        return tr("Подходящих этому ПК моделей для скачивания сейчас нет.")
    title = Text(tr("Скачать модель · подобраны по памяти этого ПК"), style="bold")
    keys = [("↑↓", tr("модель")), ("Enter", tr("скачать")), ("q", tr("назад"))]
    action, index = ui.choose(title, rows, keys, {"enter": "take", "q": "back"})
    if action == "take":
        take(session, items[index])
    return None


def settings_screen(options):
    """The options as a checklist: Space switches, ←→ change the context window, Enter or q is done."""
    index = 0
    while True:
        rows_info = options.rows()
        rows = [Text(f"{title:<46}") + Text(gain, style="dim") for _, title, gain in rows_info]
        marks = [options.state[k] for k, _, _ in rows_info]
        ctx = options.state["ctx"] // 1024
        rows.append(Text(tr("Окно контекста") + f"   ◂ {ctx}K ▸", style=""))
        marks.append(None)
        title = Text(tr("Настройки · {name}", name=router.short_name(options.model)), style="bold")
        keys = [("↑↓", tr("строка")), (tr("Пробел"), tr("вкл/выкл")), ("←→", tr("окно")), ("Enter", tr("готово"))]
        action, index = ui.choose(
            title, rows, keys, {"enter": "done", "q": "done", "left": "less", "right": "more"}, index, marks
        )
        for (key, _, _), mark in zip(rows_info, marks, strict=False):
            options.state[key] = mark
        if action == "done":
            return
        steps = [c for c in CONTEXTS]
        now = options.state["ctx"]
        if action == "more":
            options.state["ctx"] = next((c for c in steps if c > now), steps[-1])
        else:
            options.state["ctx"] = next((c for c in reversed(steps) if c < now), steps[0])


def progress(text):
    say("  " + str(text))


def chat_list(options, model):
    """(title, path, arguments) of every model of this program for the chat's list, the chosen one first."""
    paths = [model, *[p for p in core.models() if p != model]]
    entries, seen = [], set()
    # One short tag at most: the chat's list shows the tags before the name, and long ones hid the names.
    tagged = "--tags" in options.flags
    best = best_on_disk(options) if tagged else None
    for p in paths:
        name = router.model_id(p)
        n = 2
        while name in seen:
            name, n = f"{router.model_id(p)} ({n})", n + 1
        seen.add(name)
        labels = ["best"] if p == best else []
        entries.append(
            (name, p, router.model_args(p, options.args(p)) + (["--tags", ",".join(labels)] if labels else []))
        )
    # A model that reads pictures comes twice: the entry with its projector costs text speed, so OpenCode keeps the
    # plain one and the chat offers this one for photos.
    for name, p, _ in list(entries):
        if core.projector(p):
            # Plain letters: llama-server reads models.ini in the ANSI code page and spoiled "фото".
            labels = ["photo"] if tagged else []
            entries.append(
                (
                    name + PHOTO,
                    p,
                    router.model_args(p, options.args(p), picture=True)
                    + (["--tags", ",".join(labels)] if labels else []),
                )
            )
    return entries


def best_on_disk(options):
    """The recommended model for this PC when it is downloaded, else None."""
    try:
        return provision.local_model(hardware.recommend(options.hw, options.backend)[1])
    except (AttributeError, KeyError, OSError):
        return None


# Latin letters only, as model_id: the chat sends the name in an HTTP header.
PHOTO = " (photo)"


def start_router(server, exe, entries, name, chat=None, page=None):
    """Starts the router and loads the chosen model, with a spinner."""
    with ui.spinner(tr("Запускаю сервер…")) as update:
        server.start(exe, entries, chat, page)
        for _ in range(60):
            if not server.alive():
                raise RuntimeError(tr("Сервер остановился:\n") + tail(server))
            if router.ready():
                break
            time.sleep(0.5)
        update(tr("Загружаю {name}…", name=router.short_name(entries[0][1])))
        try:
            router.load(
                name,
                report=lambda s: update(tr("Загружаю {name}…", name=router.short_name(entries[0][1]))),
                alive=server.alive,
            )
        except (RuntimeError, TimeoutError) as e:
            raise RuntimeError(str(e) + "\n" + tail(server)) from None


def tail(server):
    return "\n".join(server.log.read_text(encoding="utf8", errors="replace").splitlines()[-12:]) if server.log else ""


def project(model_id, ctx, web, source, conversation=None):
    """One project: an isolated copy, OpenCode in this console, then the edits into the folder after a yes.
    conversation: an earlier one from work.conversations, reopened in its own copy with its history."""
    task = tr(
        "Работа с проектом вместе с человеком. Выполняй его просьбы правками файлов этой папки и объясняй, что сделал."
    )
    if conversation and conversation["folder"]:
        folder = work.reopen(conversation["folder"], model_id, core.URL, ctx, web)
        say(tr("Продолжаю разговор «{title}» в его копии.", title=conversation["title"]))
    else:
        folder = work.prepare(source, model_id, core.URL, ctx, "assist", task, progress, web=web)
        conversation = None
    if web:
        say(
            tr(
                "Поиск и чтение страниц разрешены: OpenCode спросит перед каждым запросом. Не соглашайтесь, если в запросе есть код или данные проекта."
            )
        )
    say(tr("OpenCode открывается в копии проекта. Ваша папка не меняется, пока вы не согласитесь."))
    say(tr("Пишите, что сделать. Выход из OpenCode: Ctrl+C."))
    say(
        tr(
            "Другие разговоры этого проекта — в списке Искина по Enter. В OpenCode не переключайте их через /sessions: правки уйдут в другую копию."
        )
    )
    time.sleep(1)
    ui.flush_keys()
    # Ctrl+C reaches every program of the console: it closes OpenCode, not imurd.
    old = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        subprocess.run(
            work.command(True, session=conversation["id"] if conversation else None),
            cwd=folder,
            env=work.environment(folder),
        )
    finally:
        signal.signal(signal.SIGINT, old)
    offer_changes(folder, source)


class Session:
    """The chosen build, model and options, and the router serving them, started when the chat or the agent needs it
    and stopped when the model, the options or the models on the disk change."""

    def __init__(self, hw, exe, backend, model, prefs):
        self.hw, self.exe, self.backend, self.model, self.prefs = hw, exe, backend, model, prefs
        self.options = Options(hw, exe, model, backend)
        self.server = router.Router()
        self.search = docsearch.Server()
        self.model_id = self.ctx = None
        self.asked_photos = self.asked_search = False
        # (tag, bytes, offer) of a newer llama.cpp build, found in the background after the start.
        self.engine_offer = None

    def status(self):
        if self.model_id and self.server.alive():
            return tr("работает · {url}", url=core.URL)
        return tr("не запущен")

    def ready(self):
        if self.model_id and self.server.alive():
            return
        self.options.save()
        entries = chat_list(self.options, self.model)
        chat = router.chat_settings(self.options.state["web"]) if "--webui-config" in self.options.flags else None
        # imurd's chat page in place of llama.cpp's, unless settings.json says "webchat": "llama".
        web = self.options.state["web"]
        page = None
        if webchat.wanted():
            # The document search of the workspaces: its own small server on the processor, when its model is here.
            embed = docsearch.URL if self.search.start(self.exe) else None
            page = webchat.prepare(entries[0][0], router.LANGUAGE, PHOTO, web, embed)
        start_router(self.server, self.exe, entries, entries[0][0], chat, page)
        self.model_id = entries[0][0]
        self.ctx = router.context(self.model_id)

    def stop(self):
        if self.server.alive():
            say(tr("Останавливаю модель…"))
            self.server.stop()
        self.search.stop()
        self.model_id = self.ctx = None

    def use(self, model):
        self.stop()
        self.model = model
        self.options = Options(self.hw, self.exe, model, self.backend)
        self.options.save()
        core.save(core.STATE, dict(self.prefs, exe=str(self.exe), model=str(model), profile=PROFILE))


def choose_task(source):
    """The task: typed, or a ready project with its task when no folder is given. Returns (source, task) or None."""
    if source is None:
        say(tr("Готовые проекты: страница уже частично работает, агент достраивает её по заданию."))
        for i, (name, _, _) in enumerate(starters.STARTERS, 1):
            say(f"  {i}  {name}")
        answer = ask(tr("Номер проекта (Enter — пустая страница): ")).strip()
        index = int(answer) - 1 if answer.isdigit() and 1 <= int(answer) <= len(starters.STARTERS) else OWN_PAGE
        source, task = starters.create(index, None, i18n.LANG)
        say(tr("Новый проект: ") + str(source))
        say(tr("Задание: ") + task)
        extra = ask(tr("Что добавить к заданию (Enter — ничего): ")).strip()
        return source, (task + "\n\n" + extra if extra else task)
    task = ask(tr("Задание одной строкой: ")).strip()
    return (source, task) if task else None


def run_task(session):
    """A task without a person: the agent works in a copy, the program runs the project's checks and gives the agent
    their output for up to 3 attempts; the edits go into the folder only after a yes."""
    say()
    answer = ask(tr("Папка проекта (вставьте путь; Enter — новый проект): ")).strip().strip('"')
    source = None
    if answer:
        source = Path(answer).expanduser()
        if not source.is_dir():
            say(tr("Нет такой папки: ") + str(source))
            return
        checks = work.project_checks(source)
        say(
            tr("Проверки проекта: ") + "; ".join(checks)
            if checks
            else tr(
                "В проекте не найдено проверок: задайте их разделом «Проверка» в AGENTS.md. Страницу index.html программа проверит сама."
            )
        )
    chosen = choose_task(source)
    if chosen:
        solve(session, *chosen)


def solve(session, source, task, demo=False):
    """The task in a copy of source: the agent, then the checks of the project for up to 3 attempts, then the edits
    after a yes. In the demo the edits are shown line by line and Enter applies them: the project is ours."""
    import threading

    import packages
    import rescue
    import sandbox

    if companions.missing():
        say(tr("Для проектов нужны Git и OpenCode. Ставлю их в папку программы…"))
        companions.install(progress)
        companions.activate()
    session.ready()
    accept = bool(core.CFG.get("accept", False))
    folder = work.prepare(
        source, session.model_id, core.URL, session.ctx, "dev", task, progress, "project", accept=accept
    )
    root = folder.parent
    say(tr("Агент работает в копии проекта. Остановить: Ctrl+C."))
    abort, stats, result = threading.Event(), {}, {}

    def job():
        try:
            if core.CFG.get("ladder", False):
                result["text"] = rescue.ladder(folder, task, "dev", "project", abort, progress, stats)
            else:
                result["text"] = work.run_job(folder, task, 1, "dev", "project", abort, progress, stats)
        except Exception as e:  # noqa: BLE001 the error is shown to the person, the copy stays for a look
            result["error"] = e

    thread = threading.Thread(target=job, daemon=True)
    clock = time.monotonic()
    thread.start()
    try:
        while thread.is_alive():
            thread.join(0.5)
    except KeyboardInterrupt:
        abort.set()
        say(tr("Останавливаю агента…"))
        thread.join(60)
    finally:
        packages.drop(root)
        sandbox.release(root)
    say()
    if "error" in result:
        say(tr("Ошибка: ") + str(result["error"]))
    else:
        say(tr("Итог: ") + str(result.get("text", tr("остановлено"))))
    say(tr("Время: {m} мин · попыток: {n}", m=round((time.monotonic() - clock) / 60, 1), n=stats.get("attempts", "?")))
    offer_changes(folder, source, demo)


def offer_changes(folder, source, demo=False):
    stats = work.changes(folder).strip()
    if not stats:
        say(tr("Правок нет. Папка проекта не изменилась."))
        return
    say()
    say(tr("Правки:"))
    say(stats)
    if demo:
        say()
        for line in edited_lines(folder.parent / "changes.patch"):
            say("  " + line)
        say()
    if demo:
        apply = ask(tr("Перенести правки в {source}? [Д/н] ", source=source)).lower() not in NO
    else:
        apply = ask(tr("Перенести правки в {source}? [д/Н] ", source=source)).lower() in YES
    if apply:
        target, _ = work.apply_patch(folder.parent)
        say(tr("Перенесено в ") + str(target))
        page = Path(target) / "index.html"
        if page.is_file() and ask(tr("Открыть страницу в браузере? [Д/н] ")).lower() not in NO:
            webbrowser.open(page.as_uri())
    else:
        say(tr("Не перенесено. Копия с правками: ") + str(folder))


def edited_lines(patch, limit=40):
    """The added and removed lines of a patch, with the file they are in: what the agent changed, without git's
    headers."""
    lines = []
    for line in patch.read_text(encoding="utf8", errors="replace").splitlines():
        if line.startswith("diff --git "):
            lines.append(line.split(" b/", 1)[-1])
        elif line[:1] in "+-" and not line.startswith(("+++ ", "--- ")):
            lines.append(line)
    return lines[:limit] + ([tr("… и ещё строк: {n}", n=len(lines) - limit)] if len(lines) > limit else [])


def get(picked):
    """A path as is; a catalog entry downloaded first."""
    if isinstance(picked, dict):
        say(tr("Готовлю {file}. Один раз, нужен интернет.", file=picked["file"]))
        return provision.model(provision.with_projector(picked), progress)
    return picked


def launch_folder():
    """The folder imurd was started in (IMURD_CWD from start.bat, imurd.cmd or imurd.exe) when it looks like a
    project: not the program's folder, the home folder, a drive root or Windows. None otherwise."""
    value = os.environ.get("IMURD_CWD", "")
    if not value:
        return None
    folder = Path(value).expanduser()
    try:
        folder = folder.resolve()
    except OSError:
        return None
    windows = Path(os.environ.get("SystemRoot", "C:/Windows"))
    if not folder.is_dir() or folder == folder.parent or folder in (Path.home(), core.ROOT.resolve()):
        return None
    if folder == windows or windows in folder.parents or core.ROOT.resolve() in folder.parents:
        return None
    return folder


def research(session):
    """r on the start screen: a question, then the pipeline of research.py on the chosen model: Exa finds pages, the
    model makes notes of each in a fresh request and writes research.md from them, saved into the project after a yes.
    The question goes to Exa: asked for when web reading is off."""
    if not session.options.state["web"]:
        if not ui.confirm(
            tr("Для исследования вопрос уходит в поиск Exa, страницы читаются через него. Включить чтение интернета?"),
            True,
        ):
            return None
        session.options.state["web"] = True
        session.options.save()
    question = ui.ask(tr("Что исследовать:"), "").strip()
    if not question:
        return None
    source, note = project_folder(session)
    if not source:
        return note
    session.ready()
    ask = lambda messages, tokens: research_pipeline.chat(session.model_id, messages, tokens)
    with ui.spinner(tr("Исследую…")) as update:
        text = research_pipeline.run(question, ask, session.ctx, update=lambda t: update(escape(t)))
    say()
    # Without the heading: the question is on the screen above it, the file keeps it.
    ui.console.print(Markdown(text.split("\n\n", 1)[-1] if text.startswith("# ") else text))
    say()
    target = free_name(source / "research.md")
    if not ui.confirm(tr("Сохранить в {path}?", path=target), True):
        return None
    target.write_bytes(text.encode("utf8"))
    return tr(
        "Сохранено: {path}. В OpenCode (Enter) можно попросить: «прочитай {name} и …».", path=target, name=target.name
    )


def free_name(path):
    """research.md, or research-2.md and so on when it is there: an earlier research is never overwritten."""
    n = 1
    while path.exists():
        n += 1
        path = path.with_name(f"research-{n}.md")
    return path


def project_folder(session):
    """(folder, None) for a project: the folder imurd started in, else asked for, made after a yes, a new starter
    project for 'новый проект'; (None, message or None) when there is none."""
    here = launch_folder()
    if here:
        return here, None
    last = session.prefs.get("folder", "")
    new = tr("новый проект")
    answer = ui.ask(tr("Папка проекта:"), last or new)
    if answer == new:
        source, _ = starters.create(OWN_PAGE, None, i18n.LANG)
        say(tr("Новый проект: ") + str(source))
        return source, None
    if not answer.strip():
        return None, None
    typed = Path(answer.strip()).expanduser()
    # The drive of an absolute path has its colon; "C:name" without a backslash is refused with the rest.
    names = typed.parts[1:] if typed.is_absolute() else typed.parts
    if any(c in name for name in names for c in '<>:"|?*'):
        return None, tr('В имени папки не может быть символов < > : " | ? *')
    if not typed.is_absolute() and ".." in typed.parts:
        return None, tr("Имя проекта без «..»: проекты лежат в папке проектов программы.")
    # A name without a path is a project in the program's projects folder, never under the current folder.
    source = typed if typed.is_absolute() else starters.home() / typed
    if source.exists() and not source.is_dir():
        return None, tr("Это файл, а не папка: ") + str(source)
    if not source.exists():
        if not ui.confirm(tr("Создать папку {path}?", path=source), True):
            return None, None
        source.mkdir(parents=True)
    session.prefs["folder"] = str(source)
    return source, None


def code(session):
    """Enter on the start screen: a project folder, the model, OpenCode in a safe copy, the edits after a yes.
    Started in a project folder (imurd in a terminal there), that folder is used without a question."""
    source, note = project_folder(session)
    if not source:
        return note
    if companions.missing():
        with ui.spinner(tr("Ставлю Git и OpenCode в папку программы…")) as update:
            companions.install(update)
        companions.activate()
    picked = choose_conversation(source)
    if picked is None:
        return None
    if picked != "new" and picked["folder"] is None:
        say(tr("Копия разговора «{title}» уже удалена: начинаю новый разговор.", title=picked["title"]))
    session.ready()
    project(session.model_id, session.ctx, session.options.state["web"], source, None if picked == "new" else picked)
    return after_session(session)


CONVERSATION_KEYS = [("↑↓", tr("разговор")), ("Enter", tr("открыть")), ("q", tr("назад"))]


def choose_conversation(source):
    """'new', an earlier conversation of the project, or None to go back. Without earlier ones: 'new' at once."""
    found = work.conversations(source)
    if not found:
        return "new"
    rows = [Text("+ " + tr("Новый разговор"), style="bold")]
    for c in found:
        rows.append(conversation_row(c))
    title = Text(tr("Разговоры · {name}", name=Path(source).name), style="bold cyan")
    note = tr("Прошлый разговор открывается в своей копии: правки остаются вместе с ним.")
    action, index = ui.choose(title, rows, CONVERSATION_KEYS, {"enter": "open", "q": "back"}, note=note)
    if action == "back":
        return None
    return "new" if index == 0 else found[index - 1]


def conversation_row(c):
    """'25.12 14:56  Проверки падают, найди причину… · сообщений: 3 · правки в файлах: 2  Название': the facts first,
    the person's own first words; the title the model gave, often off the point, dim at the end."""
    when = time.strftime("%d.%m %H:%M", time.localtime(c["updated"])) if c["updated"] else " " * 11
    first = c.get("first") or c["title"] or tr("без названия")
    row = Text("  " + when + "  ", style="dim")
    row.append(first[:50] + ("…" if len(first) > 50 else ""))
    row.append(" · " + tr("сообщений: {n}", n=c.get("messages", 0)), style="dim")
    if c.get("files"):
        row.append(" · " + tr("правки в файлах: {n}", n=c["files"]), style="dim")
    if c.get("first") and c["title"]:
        row.append("  " + c["title"][:40], style="dim italic")
    if c["folder"] is None:
        row.append(" · " + tr("копия удалена, откроется новым"), style="dim")
    return row


def context_note(use):
    """'контекст 28K из 32K · 87 %' and a style: dim while there is room, yellow from 60 %, red with advice from 80 %
    or once the server cut the start of the conversation. (text, style, advice or None)."""
    share = use["used"] / use["ctx"]
    text = tr(
        "контекст {used}K из {ctx}K · {pct} %",
        used=round(use["used"] / 1024),
        ctx=use["ctx"] // 1024,
        pct=round(share * 100),
    )
    if use["cut"]:
        return (
            text,
            "bold red",
            tr(
                "Окно переполнилось: сервер отрезал начало разговора или отказал в запросе, модель может путаться. Начните новый сеанс (в OpenCode: /new) или увеличьте окно в настройках (s)."
            ),
        )
    if share >= 0.8:
        return (
            text,
            "bold red",
            tr(
                "Окно почти заполнено: дальше модель начнёт терять начало разговора. Начните новый сеанс (в OpenCode: /new) или увеличьте окно в настройках (s)."
            ),
        )
    return text, "yellow" if share >= 0.6 else "dim", None


def after_session(session):
    """The fill of the context after a session with OpenCode: the advice when it is near the end, else nothing."""
    use = router.context_use(getattr(session.server, "log", None))
    return context_note(use)[2] if use else None


def offer_search(session):
    """Once per start: the embedding model of the workspaces, search over the person's documents in the chat."""
    if session.asked_search or not webchat.wanted() or docsearch.model() is not None:
        return
    session.asked_search = True
    if not ui.confirm(
        tr(
            "Рабочие области в чате ищут по вашим документам с помощью модели поиска Qwen3-Embedding ({gib:.1f} ГБ, работает на процессоре). Скачать?",
            gib=docsearch.SIZE / 2**30,
        ),
        True,
    ):
        return
    try:
        with ui.spinner(tr("Скачиваю {name}…", name=docsearch.FILE)) as update:
            docsearch.fetch(update)
    except (OSError, ValueError) as e:
        say(tr("Не скачано: ") + str(e))
        return
    # The page gets the address of the search server: the chat starts again with it.
    session.stop()


def chat(session):
    offer_photos(session)
    offer_search(session)
    session.ready()
    webbrowser.open(core.URL)
    if webchat.wanted():
        note = tr(
            "Чат открыт в браузере: {url}. Разговоры хранятся в этом браузере, модель меняется под полем ввода.",
            url=core.URL,
        )
        if core.projector(session.model):
            note += " " + tr(
                "Фото: прикрепите плюсом, вставьте или перетащите в поле ввода, модель для фото выберется сама."
            )
        note += " " + tr(
            "Поиск в интернете: кнопка «Интернет» под полем ввода, модель сама ищет через Exa. Запросы уходят в Exa и на сайты."
        )
        return note
    note = tr("Чат открыт в браузере: {url}. Модель меняется в списке над полем ввода.", url=core.URL)
    if core.projector(session.model):
        note += " " + tr(
            "Фото: выберите в списке «{name}», прикрепите картинку скрепкой или перетащите её в поле ввода и спросите, что на ней.",
            name=router.model_id(session.model) + PHOTO,
        )
    if "--webui-config" in session.options.flags:
        # The chat takes the web option on its first visit only; afterwards its own settings decide.
        note += " " + tr(
            "Поиск в интернете через Exa: перед каждым запросом чат спрашивает «Allow». Включается и выключается в настройках чата, раздел MCP."
        )
    return note


def photo(session):
    """Photos without the background, beside the photos. The model is downloaded once, after a yes; RMBG 2.0 only
    with its non-commercial licence named first."""
    import cutout

    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
        from PIL import Image  # noqa: F401
    except ImportError as e:
        # A copy from git before start.bat installed them, or Linux older than glibc 2.28 (the oldest onnxruntime
        # supports): the rest of the program works there.
        return tr("Удаление фона здесь не работает: не загружаются onnxruntime, numpy или Pillow ({error}).", error=e)
    say()
    answer = ask(tr("Фото или папка с фото (вставьте путь; Enter — назад): ")).strip().strip('"')
    if not answer:
        return None
    files = cutout.photos(Path(answer).expanduser())
    if not files:
        return tr("Нет фото JPG, PNG, WebP, BMP или TIFF: ") + answer
    # Photos without their background already (the results of f, a PNG from elsewhere) take their own transparency:
    # no model, no download.
    ready = [cutout.cut(f) for f in files]
    key = None
    if not all(ready):
        key = choose_cutout()
        if key is None:
            return None
    # Transparent is nothing new for photos cut already; their own background is gone, nothing to blur.
    kind, value = choose_background(transparent=not all(ready), blur=not any(ready))
    if kind == "back":
        return None
    if kind == "error":
        return value
    background = None if kind == "none" else (kind, value)
    where = Path(answer).expanduser()
    here = where if where.is_dir() else where.parent
    # From the folder "no background" the new one goes beside it, not into it.
    if all(ready) and here.name == tr("без фона"):
        here = here.parent
    folder = here / (tr("с новым фоном") if background else tr("без фона"))
    typed = ask(tr("Куда сохранить (Enter — {folder}): ", folder=folder)).strip().strip('"')
    folder = Path(typed).expanduser() if typed else folder
    if key:
        model = cutout.MODELS[key]
        if not cutout.ready(key):
            if not model["free"]:
                say(
                    tr(
                        "Лицензия RMBG 2.0 (BRIA, CC BY-NC 4.0): только некоммерческое использование. Для работы на заказ, магазина или рекламы нужна лицензия BRIA или модель 2."
                    )
                )
            if not ui.confirm(
                tr(
                    "Скачать {title} ({mb:.0f} МБ)? Один раз, нужен интернет.",
                    title=model["title"],
                    mb=model["size"] / 2**20,
                ),
                True,
            ):
                return None
            with ui.spinner(tr("Скачиваю {name}…", name=model["title"])) as update:
                cutout.fetch(key, update)
        free = psutil.virtual_memory().available / 2**30
        if free < model["need_gib"] and session.server.alive():
            if ui.confirm(
                tr(
                    "Для {title} нужно около {need} ГБ памяти, свободно {free:.1f} ГБ. Остановить модель чата, чтобы освободить память?",
                    title=model["title"],
                    need=model["need_gib"],
                    free=free,
                ),
                True,
            ):
                session.stop()
                free = psutil.virtual_memory().available / 2**30
        if free < model["need_gib"]:
            say(
                tr(
                    "Памяти мало ({free:.1f} из {need} ГБ): фото будут обрабатываться медленно.",
                    free=free,
                    need=model["need_gib"],
                )
            )
    with ui.spinner(tr("Убираю фон…") if key else tr("Кладу фото на новый фон…")) as update:
        done = cutout.remove(files, key, update, folder=folder, background=background)
    if background:
        return tr("Готово: {n} фото с новым фоном в {folder}", n=len(done), folder=folder)
    return tr("Готово: {n} фото без фона в {folder}", n=len(done), folder=folder)


PHOTO_KEYS = [("↑↓", tr("модель")), ("Enter", tr("выбрать")), ("q", tr("назад"))]


def choose_cutout():
    """The model for photos, with arrows: RMBG 2.0 first, BiRefNet lite for commercial photos and weak computers.
    None to go back."""
    import cutout

    keys = list(cutout.MODELS)
    what = {
        "rmbg": tr("точнее, только для некоммерческого использования"),
        "birefnet": tr("свободная лицензия MIT: для коммерческих фото и слабых ПК"),
    }
    rows = []
    for k in keys:
        m = cutout.MODELS[k]
        row = Text(f"  {m['title']:<15}", style="bold")
        row.append(what[k])
        row.append(
            "   " + (tr("скачана") if cutout.ready(k) else tr("скачать {mb:.0f} МБ", mb=m["size"] / 2**20)),
            style="dim",
        )
        rows.append(row)
    title = Text(tr("Фото без фона · модель"), style="bold cyan")
    action, index = ui.choose(title, rows, PHOTO_KEYS, {"enter": "take", "q": "back"}, keys.index(cutout.DEFAULT))
    return keys[index] if action == "take" else None


def choose_background(transparent=True, blur=True):
    """The background of the result, with arrows: transparent (a PNG, as before), white, a colour typed, the photo's
    own background blurred, or another picture. (kind, value); ("back", None) to go back, ("error", text) for a colour
    or a picture that is not one. transparent, blur: whether those are offered (not for photos cut already)."""
    import cutout

    offered = [
        ("none", tr("прозрачный · PNG"), transparent),
        ("white", tr("белый · JPG"), True),
        ("color", tr("свой цвет · JPG"), True),
        ("blur", tr("размытый фон самого фото · JPG"), blur),
        ("picture", tr("другое фото как фон · JPG"), True),
    ]
    kinds = [k for k, _, on in offered if on]
    rows = [Text("  " + text) for _, text, on in offered if on]
    title = Text(tr("Фото без фона · новый фон"), style="bold cyan")
    keys = [("↑↓", tr("фон")), ("Enter", tr("выбрать")), ("q", tr("назад"))]
    action, index = ui.choose(title, rows, keys, {"enter": "take", "q": "back"})
    if action != "take":
        return "back", None
    kind = kinds[index]
    if kind == "white":
        return "color", (255, 255, 255)
    if kind == "color":
        typed = ask(tr("Цвет: #RRGGBB, R,G,B или имя по-английски (например #F2F2F2, 240,240,240, lightgray): "))
        rgb = cutout.color(typed)
        return ("color", rgb) if rgb else ("error", tr("Не понял цвет: ") + typed.strip())
    if kind == "picture":
        typed = ask(tr("Фото для фона (вставьте путь): ")).strip().strip('"')
        picture = Path(typed).expanduser()
        if not (picture.is_file() and picture.suffix.lower() in cutout.PICTURES):
            return "error", tr("Нет такого фото: ") + typed
        return "picture", picture
    return kind, None


def offer_photos(session):
    """Once per start: the projector of the chosen model, when the catalog has one, for photos in the chat."""
    if session.asked_photos:
        return
    session.asked_photos = True
    entry = provision.photos(session.model)
    if not entry:
        return
    try:
        size = updates.remote(entry.get("mmproj_repo") or entry["repo"], entry["mmproj"])[2]
    except (OSError, ValueError, KeyError):
        # Without the internet the chat opens as before.
        return
    if not ui.confirm(
        tr("Модель может описывать фото, если докачать к ней файл mmproj ({gib:.1f} ГБ). Докачать?", gib=size / 2**30),
        True,
    ):
        return
    try:
        with ui.spinner(tr("Скачиваю {name}…", name=entry["mmproj"])) as update:
            provision.projector(entry, session.model, update)
    except (OSError, ValueError) as e:
        say(tr("Не скачано: ") + str(e))
        return
    # The chat's list gets the entry with the projector: the router starts again with it.
    session.stop()


def remove(session, item):
    if not isinstance(item, Path):
        return tr("Эта модель не скачана — удалять нечего.")
    if item == session.model:
        return tr("Выбранную модель удалить нельзя: сначала выберите другую.")
    gib = storage.freed_bytes(storage.erasable(item)) / 2**30
    if not ui.confirm(tr("Удалить {name} ({gib:.1f} ГБ) с диска?", name=router.short_name(item), gib=gib)):
        return None
    # The checks first: a refused removal leaves the model running. The router serves only the chosen model, so a
    # process found holding this file is someone else's.
    try:
        storage.removable(item)
    except (OSError, ValueError) as e:
        return tr("Не удалено: ") + str(e)
    session.stop()
    try:
        storage.removable(item)
        storage.remove(item)
    except (OSError, ValueError) as e:
        return tr("Не удалено: ") + str(e)
    return tr("Удалено: {name}. Освобождено {gib:.1f} ГБ.", name=router.short_name(item), gib=gib)


def take(session, item):
    """The model of the row: a download first when it is not on the disk yet. Returns a message or None."""
    if not isinstance(item, Path):
        if not ui.confirm(
            tr("Скачать {name} ({gib:.1f} ГБ)?", name=router.short_name(item["file"]), gib=item["gib"]), True
        ):
            return False
        with ui.spinner(tr("Скачиваю {name}…", name=router.short_name(item["file"]))) as update:
            item = provision.model(provision.with_projector(item), update)
    if item != session.model:
        session.use(item)
    return True


KEYS = [
    ("↑↓", tr("модель")),
    ("Enter", tr("код в OpenCode")),
    ("c", tr("чат в браузере")),
    ("r", tr("исследовать")),
    ("t", tr("задача с проверкой")),
    ("f", tr("фото без фона")),
    ("s", tr("настройки")),
    ("d", tr("удалить")),
    ("q", tr("выход")),
]
# The Russian layout works too: ui.choose takes й for q, с for c and so on.
ACTIONS = {
    "enter": "code",
    "c": "chat",
    "r": "research",
    "t": "task",
    "f": "photo",
    "s": "settings",
    "d": "delete",
    "u": "engine",
    "q": "quit",
}
ENGINE_STATE = core.HOME / "engine-update.json"


def check_engine(session):
    """In the background, at most once a day: is there a newer llama.cpp build for this computer."""
    import threading

    def run():
        try:
            session.engine_offer = updates.engine_release(session.exe, session.backend, ENGINE_STATE)
        except (OSError, ValueError, KeyError, TypeError):
            pass  # no network or an odd answer: no offer, the next start asks again

    threading.Thread(target=run, daemon=True).start()


def engine_note(session):
    offer = getattr(session, "engine_offer", None)
    return tr("Есть новая сборка llama.cpp {tag} · обновить — u", tag=offer[0]) if offer else None


def update_engine(session):
    """u: the newer llama.cpp build downloaded beside the current one, then the model started on it; the old build
    stays in use when the new one fails, and is removed only after a yes. Returns a message."""
    offer = session.engine_offer
    if not offer:
        with ui.spinner(tr("Ищу новую сборку llama.cpp…")):
            offer = updates.engine_release(session.exe, session.backend, ENGINE_STATE, fresh=True)
    mine = updates.engine_tag(session.exe)
    if not offer:
        return (
            tr("Новой сборки llama.cpp нет: у вас b{n}.", n=mine)
            if mine
            else tr("Сборку llama.cpp задали в настройках, программа её не обновляет.")
        )
    tag, size, meta = offer
    if not ui.confirm(
        tr(
            "Скачать llama.cpp {tag} ({mb} МБ) рядом с b{n} и запустить на ней модель? Прежняя сборка останется, пока вы не согласитесь её удалить.",
            tag=tag,
            mb=round(size / 2**20),
            n=mine,
        ),
        True,
    ):
        return None
    with ui.spinner(tr("Скачиваю llama.cpp {tag}…", tag=tag)) as update:
        exe = updates.engine(core.ROOT / "versions", update, meta)
    old = session.exe
    session.stop()
    switch_build(session, exe)
    try:
        session.ready()
    except (OSError, ValueError, RuntimeError, TimeoutError) as e:
        session.stop()
        switch_build(session, old)
        return tr("Сборка {tag} не запустила модель, работает прежняя b{n}. ", tag=tag, n=mine) + str(e)
    session.engine_offer = None
    core.save(core.STATE, dict(session.prefs, exe=str(exe), model=str(session.model), profile=PROFILE))
    done = tr("Модель работает на llama.cpp {tag}.", tag=tag)
    folder = old.parent
    # A build named in settings.json stays: the settings would point at nothing.
    named = core.CFG.get("server") and Path(core.CFG["server"]).parent == folder
    if folder.parent != core.ROOT / "versions" or folder == exe.parent or not folder.is_dir() or named:
        return done
    mb = round(sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) / 2**20)
    if ui.confirm(tr("Удалить прежнюю сборку {name} ({mb} МБ)?", name=folder.name, mb=mb), False):
        import shutil

        shutil.rmtree(folder)
        return done + " " + tr("Прежняя сборка удалена.")
    return done + " " + tr("Прежняя сборка осталась: {path}", path=folder)


def switch_build(session, exe):
    session.exe = exe
    session.options = Options(session.hw, exe, session.model, session.backend)


def near(items, at):
    """The downloaded model closest to the row at, the one below first: where the cursor stays after a removal."""
    order = sorted(range(len(items)), key=lambda i: (abs(i - at), i < at))
    return next((i for i in order if isinstance(items[i], Path)), 0)


def start_screen(session):
    note = None
    stay = None
    while True:
        items, rows = model_rows(session.hw, session.backend, session.model)
        index = near(items, stay) if stay is not None else items.index(session.model) if session.model in items else 0
        stay = None
        # The version, its commit and the folder of the program: which copy of imurd runs is seen at once.
        title = Text(f"{core.NAME} {core.VERSION}", style="bold cyan")
        title.append("".join(" · " + x for x in (core.commit(), str(core.ROOT)) if x), style="dim")
        title.append("   " + short_pc(session.hw), style="dim")
        here = launch_folder()
        if here:
            title.append("   " + tr("папка: {name}", name=here.name), style="dim")
        if session.model_id and session.server.alive():
            title.append("   ● " + tr("сервер работает"), style="green")
            use = router.context_use(getattr(session.server, "log", None))
            if use:
                text, style, advice = context_note(use)
                title.append("   " + ("⚠ " if advice else "") + text, style=style)
                if advice and not note:
                    note = advice
        if note:
            say(note)
            note = None
        action, index = ui.choose(title, rows, KEYS, ACTIONS, index, note=engine_note(session))
        item = items[index]
        try:
            if action == "quit":
                return
            if item == MORE and action in ("code", "chat", "research", "task"):
                note = downloads(session)
                continue
            if action == "delete":
                note = remove(session, item)
                stay = index
                continue
            if action == "photo":
                note = photo(session)
                continue
            if action == "engine":
                note = update_engine(session)
                continue
            if action == "settings":
                before = session.options.args()
                settings_screen(session.options)
                session.options.save()
                if session.options.args() != before:
                    session.stop()
                continue
            if not take(session, item):
                continue
            if action == "code":
                note = code(session)
            elif action == "research":
                note = research(session)
            elif action == "chat":
                note = chat(session)
            elif action == "task":
                run_task(session)
        except (OSError, ValueError, RuntimeError, TimeoutError) as e:
            note = tr("Ошибка: ") + str(e)


def offer_demo(session):
    """On the first start: the demo task, so the person sees what imurd adds to the model, a fix checked by tests in a
    copy, before an empty OpenCode. Only after a yes."""
    if session.prefs.get("demo_asked"):
        return
    session.prefs["demo_asked"] = True
    say()
    if not ui.confirm(
        tr(
            "Показать, как работает Искин? Агент исправит ошибку в учебном проекте, программа проверит его работу тестами, около 2 минут."
        ),
        True,
    ):
        return
    source, task = starters.demo()
    say(tr("Учебный проект: ") + str(source))
    say(tr("Задание: ") + task)
    solve(session, source, task, demo=True)
    say()
    say(tr("Так работает клавиша t: задание, проверки, правки после «да». Enter — работа с проектом вместе с моделью."))
    ask(tr("Нажмите Enter, чтобы продолжить."))


def offer_command(prefs):
    """Once, on Windows: the command imurd in any folder, as claude or codex in a terminal. Only after a yes."""
    if os.name != "nt" or prefs.get("command_asked") or launch_folder():
        return
    prefs["command_asked"] = True
    try:
        if userpath.listed():
            return
        if ui.confirm(tr("Добавить команду imurd, чтобы запускать её в папке проекта из любого терминала?"), True):
            userpath.add()
            say(
                tr(
                    "Готово. Закройте окно терминала целиком (Windows Terminal — со всеми вкладками), откройте снова, перейдите в папку проекта и введите: imurd"
                )
            )
    except OSError as e:
        say(tr("Команду не удалось добавить: ") + str(e))


FIRST_KEYS = [("↑↓", tr("модель")), ("Enter", tr("скачать")), ("q", tr("выход"))]
FIRST_ACTIONS = {"enter": "take", "q": "quit"}


def first_model(hw, backend):
    """The first model on a computer without one: the recommended one after a yes; after a no, the list of the models
    that suit this computer, to pick a smaller one, say. None when the person leaves."""
    best = hardware.recommend(hw, backend)[1]
    model = provision.local_model(best) or next(iter(core.models()), None)
    if model is not None:
        return model
    if ui.confirm(
        tr(
            "Скачать рекомендуемую модель {name} ({gib:.0f} ГБ)?", name=router.short_name(best["file"]), gib=best["gib"]
        ),
        True,
    ):
        item = best
    else:
        items, rows = model_rows(hw, backend, None, fold=False)
        title = Text(tr("Выберите модель для скачивания"), style="bold cyan")
        action, index = ui.choose(title, rows, FIRST_KEYS, FIRST_ACTIONS)
        if action == "quit":
            return None
        item = items[index]
        if isinstance(item, Path):
            return item
    with ui.spinner(tr("Скачиваю {name}…", name=router.short_name(item["file"]))) as update:
        return provision.model(provision.with_projector(item), update)


def main(argv=()):
    core.init()
    companions.activate()
    say(f"{core.NAME} {core.VERSION}")
    with ui.spinner(tr("Определяю оборудование…")):
        hw = hardware.detect()
    # The list of ggml-org on Hugging Face for the models: in the background, kept a day.
    shelf.refresh_in_background()
    first = not core.STATE.exists()
    prefs = json.loads(core.STATE.read_text(encoding="utf8")) if not first else {}
    exe = Path(prefs["exe"]) if prefs.get("exe") and Path(prefs["exe"]).is_file() else next(iter(core.servers()), None)
    backend = (hardware.build_backend(exe.parent) if exe else None) or hardware.choose(hw)[0]
    model = Path(prefs["model"]) if prefs.get("model") and Path(prefs["model"]).is_file() else None
    session = None
    try:
        if exe is None:
            with ui.spinner(tr("Скачиваю llama.cpp для этого компьютера…")) as update:
                exe = provision.build(None, backend, update)
            backend = hardware.build_backend(exe.parent) or backend
        if model is None:
            model = first_model(hw, backend)
            if model is None:
                return 0
        session = Session(hw, exe, backend, model, prefs)
        session.use(model)
        check_engine(session)
        offer_command(session.prefs)
        if first:
            offer_demo(session)
        start_screen(session)
        return 0
    except KeyboardInterrupt:
        say()
        return 0
    except (OSError, ValueError, RuntimeError, TimeoutError) as e:
        say()
        say(tr("Ошибка: ") + str(e))
        ask(tr("Нажмите Enter, чтобы закрыть."))
        return 1
    finally:
        if session:
            core.save(core.STATE, dict(session.prefs, exe=str(session.exe), model=str(session.model), profile=PROFILE))
            session.stop()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

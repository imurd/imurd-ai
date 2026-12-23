"""imurd in a plain console: the default start of imurd.exe, start.bat and start.sh. A checklist of the launch
options this computer gains from, llama-server with its chat in the browser, then projects: OpenCode opens in an
isolated copy of a folder in this same console, and its edits go into the folder only after a yes.
Text can be copied and pasted as anywhere in the console. imurd --tui opens the window with tabs."""

import json
import re
import signal
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

import companions
import core
import hardware
import i18n
import provision
import router
import shelf
import storage
import style
import starters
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
            ("web", tr("Агент читает страницы в интернете"), tr("свежая документация; код может уйти в запросе"))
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


def size_of(item, current):
    if isinstance(item, Path):
        return tr("выбрана") if item == current else tr("{gib:.1f} ГБ", gib=core.model_size(item) / 2**30)
    return "↓ " + tr("{gib:.1f} ГБ", gib=item["gib"])


def choose_model(hw, backend, current, before_delete=lambda: None):
    """The models screen: the models on the disk, ranked for this PC, the outdated ones last; then the models to
    download, up to ten rows in all; the recommended one marked. "у 3 5" removes models from the disk.
    Returns a path, an entry to download, or None to keep the current one."""
    while True:
        best, best_path, here, outdated, missing = shelf.offer(hw, backend)
        rows = [*here, *missing]
        names = [router.short_name(p) for p in here] + [router.short_name(e["file"]) for e in missing]
        width = max(len(n) for n in [*names, tr("Модель")])
        say()
        say(tr("Модели для этого компьютера"))
        say(style.dim(f"        {tr('Модель'):<{width}}  {tr('Размер'):<10}  {tr('Знания'):<10}  {tr('Для чего')}"))
        number = 0
        for group, items in ((tr("На диске"), here), (tr("Можно скачать"), missing)):
            if not items:
                continue
            say(style.dim("  " + group))
            for item in items:
                number += 1
                path = item if isinstance(item, Path) else Path(item["file"])
                recommended = item is best or (best_path is not None and item == best_path)
                old = outdated.get(item) if isinstance(item, Path) else None
                what = tr("есть новее: {name}", name=router.short_name(old)) if old else purpose(path)
                star = "★" if recommended else " "
                line = f"  {star} {number:>2}  {names[number - 1]:<{width}}  {size_of(item, current):<10}  {fresh(path):<10}  {what}"
                say(style.good(line) if recommended else style.dim(line) if old else line)
        say()
        keep = tr("оставить выбранную") if current else tr("рекомендуемая ★")
        say(
            style.dim(
                tr("★ — лучшая для этого компьютера · ↓ — скачать · ≤ — дата знаний не указана, не новее выпуска")
            )
        )
        say(
            style.dim(
                tr(
                    "Номер — выбрать · у 6 7 — удалить с диска · путь к файлу .gguf — свой файл · Enter — {keep}",
                    keep=keep,
                )
            )
        )
        answer = ask("> ").strip().strip('"')
        if not answer:
            return None if current else (best_path or best)
        if answer.isdigit() and 1 <= int(answer) <= len(rows):
            return rows[int(answer) - 1]
        words = answer.lower().replace(",", " ").split()
        if words and words[0] in DELETE:
            numbers = words[1:]
            if not numbers or not all(x.isdigit() and 1 <= int(x) <= len(here) for x in numbers):
                say(tr("Удалить можно только модели с диска: у и их номера, например у 6 7."))
                continue
            delete_models([here[int(x) - 1] for x in dict.fromkeys(numbers)], current, before_delete)
            continue
        path = Path(answer).expanduser()
        if path.suffix.lower() == ".gguf" and path.is_file():
            return path
        say(tr("Не понял выбор."))
        return None


def delete_models(paths, current, before_delete):
    """Removes the models after a yes, with the same refusals as the window (a model saved for a project…)."""
    if current in paths:
        say(tr("Выбранную модель удалить нельзя: сначала выберите другую."))
        return
    files = [(p, storage.erasable(p)) for p in paths]
    total = sum(f.stat().st_size for _, fs in files for f in fs) / 2**30
    say()
    for p, fs in files:
        own = tr(" (ваш файл: только уйдёт из списка)") if storage.added(p) else ""
        say(f"  {router.short_name(p)} · " + tr("{n} файл(а)", n=len(fs)) + own)
    if (
        ask(
            tr(
                "Удалить с диска {n} модел(и), {gib:.1f} ГБ? Скачать заново можно с этого же экрана. [д/Н] ",
                n=len(paths),
                gib=total,
            )
        ).lower()
        not in YES
    ):
        say(tr("Ничего не удалено."))
        return
    # The router keeps the models it serves open: it is stopped first, and started again when needed.
    before_delete()
    freed = 0
    for p in paths:
        try:
            storage.removable(p)
            freed += storage.remove(p)
            say(tr("Удалено: ") + router.short_name(p))
        except (OSError, ValueError) as e:
            say(tr("Не удалено {name}: {error}", name=router.short_name(p), error=e))
    say(tr("Освобождено {gib:.1f} ГБ.", gib=freed / 2**30))


def pick(answer, rows, state):
    """Applies an answer of the checklist. Several numbers switch on exactly those options, one number toggles it,
    "64K" sets the window. Returns None when done, "start", "quit", "model", or a message for a wrong answer."""
    answer = answer.strip().lower().replace(",", " ")
    n = len(rows)
    if answer == "":
        return "start"
    if answer in QUIT:
        return "quit"
    window = re.fullmatch(r"(\d+)\s*[k\u043a]", answer)  # 64K, or 64к with the Russian keyboard
    if window:
        ctx = int(window[1]) * 1024
        if not 4096 <= ctx <= 262144:
            return tr("Окно от 4K до 256K.")
        state["ctx"] = ctx
        return None
    numbers = answer.split()
    if not all(x.isdigit() for x in numbers) or not all(1 <= int(x) <= n + 2 for x in numbers):
        return tr("Не понял. Введите номера через пробел, например: 1 2 4. Или Enter, или q.")
    numbers = [int(x) for x in numbers]
    if len(numbers) == 1:
        k = numbers[0]
        if k <= n:
            state[rows[k - 1][0]] = not state[rows[k - 1][0]]
        elif k == n + 1:
            state["ctx"] = next((c for c in CONTEXTS if c > state["ctx"]), CONTEXTS[0])
        else:
            return "model"
        return None
    if any(k > n for k in numbers):
        return tr("Окно и модель выбираются отдельно: одним номером или, для окна, например 64K.")
    for i, (key, _, _) in enumerate(rows, 1):
        state[key] = i in numbers
    return None


def checklist(options):
    """Shows the options until Enter. Returns False to quit, 'model' to pick another model."""
    while True:
        rows = options.rows()
        say()
        say(tr("Модель: {name}", name=router.short_name(options.model)))
        if options.better:
            say(
                style.dim(
                    tr(
                        "Для этого компьютера рекомендуется {name} (↓ {gib:.1f} ГБ): «Сменить модель…»",
                        name=router.short_name(options.better["file"]),
                        gib=options.better["gib"],
                    )
                )
            )
        for i, (key, title, gain) in enumerate(rows, 1):
            say(f" [{'x' if options.state[key] else ' '}] {i}  {title:<46}  {gain}")
        n = len(rows)
        say(f"     {n + 1}  " + tr("Окно контекста: {k}K", k=options.state["ctx"] // 1024))
        say(f"     {n + 2}  " + tr("Сменить модель…"))
        say(
            tr(
                "Enter — готово · номера через пробел включают только их, например 1 2 4 · один номер переключает · 64K — окно"
            )
        )
        result = pick(ask("> "), rows, options.state)
        if result == "start":
            return True
        if result == "quit":
            return False
        if result == "model":
            return "model"
        if result:
            say(result)


def progress(text):
    say("  " + str(text))


def chat_list(options, model):
    """(title, path, arguments) of every model of this program for the chat's list, the chosen one first."""
    paths = [model, *[p for p in core.models() if p != model]]
    entries, seen = [], set()
    for p in paths:
        name = router.model_id(p)
        n = 2
        while name in seen:
            name, n = f"{router.model_id(p)} ({n})", n + 1
        seen.add(name)
        labels = router.tags(p) if "--tags" in options.flags else []
        entries.append(
            (name, p, router.model_args(p, options.args(p)) + (["--tags", ",".join(labels)] if labels else []))
        )
    return entries


def start_router(server, exe, entries, name):
    say(tr("Запускаю сервер…"))
    server.start(exe, entries)
    for _ in range(60):
        if not server.alive():
            raise RuntimeError(tr("Сервер остановился:\n") + tail(server))
        if router.ready():
            break
        time.sleep(0.5)
    say(tr("Загружаю {name}…", name=router.short_name(entries[0][1])))

    def report(s):
        if s and s % 10 == 0:
            say(tr("  загрузка… {s} с", s=s))

    try:
        router.load(name, report=report, alive=server.alive)
    except (RuntimeError, TimeoutError) as e:
        raise RuntimeError(str(e) + "\n" + tail(server)) from None


def tail(server):
    return "\n".join(server.log.read_text(encoding="utf8", errors="replace").splitlines()[-12:]) if server.log else ""


def project(model_id, ctx, web=False):
    """One project: an isolated copy, OpenCode in this console, then the edits into the folder after a yes."""
    say()
    answer = ask(tr("Папка проекта (вставьте путь; Enter — новая страница; q — назад): ")).strip('"')
    if answer.lower() in QUIT:
        return False
    if answer:
        source = Path(answer).expanduser()
        if not source.is_dir():
            say(tr("Нет такой папки: ") + str(source))
            return True
    else:
        source, _ = starters.create(OWN_PAGE, None, i18n.LANG)
        say(tr("Новый проект: ") + str(source))
    if companions.missing():
        say(tr("Для проектов нужны Git и OpenCode. Ставлю их в папку программы…"))
        companions.install(progress)
        companions.activate()
    task = tr(
        "Работа с проектом вместе с человеком. Выполняй его просьбы правками файлов этой папки и объясняй, что сделал."
    )
    folder = work.prepare(source, model_id, core.URL, ctx, "assist", task, progress, web=web)
    if web:
        say(
            tr(
                "Чтение страниц разрешено: OpenCode спросит перед каждой страницей. Не соглашайтесь, если в адресе есть код или данные проекта."
            )
        )
    say(tr("OpenCode открывается в копии проекта. Ваша папка не меняется, пока вы не согласитесь."))
    say(tr("Пишите, что сделать. Выход из OpenCode: Ctrl+C."))
    time.sleep(1)
    # Ctrl+C reaches every program of the console: it closes OpenCode, not imurd.
    old = signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        subprocess.run(work.command(True), cwd=folder, env=work.environment(folder))
    finally:
        signal.signal(signal.SIGINT, old)
    offer_changes(folder, source)
    return True


class Session:
    """The chosen build, model and options, and the router serving them, started when the chat or the agent needs it
    and stopped when the model, the options or the models on the disk change."""

    def __init__(self, hw, exe, backend, model, prefs):
        self.hw, self.exe, self.backend, self.model, self.prefs = hw, exe, backend, model, prefs
        self.options = Options(hw, exe, model, backend)
        self.server = router.Router()
        self.model_id = self.ctx = None

    def status(self):
        if self.model_id and self.server.alive():
            return tr("работает · {url}", url=core.URL)
        return tr("не запущен")

    def ready(self):
        if self.model_id and self.server.alive():
            return
        self.options.save()
        entries = chat_list(self.options, self.model)
        start_router(self.server, self.exe, entries, entries[0][0])
        self.model_id = entries[0][0]
        self.ctx = router.context(self.model_id)

    def stop(self):
        if self.server.alive():
            say(tr("Останавливаю модель…"))
            self.server.stop()
        self.model_id = self.ctx = None

    def use(self, model):
        self.stop()
        self.model = model
        self.options = Options(self.hw, self.exe, model, self.backend)
        self.options.save()
        core.save(core.STATE, dict(self.prefs, exe=str(self.exe), model=str(model), profile=PROFILE))


MENU = [
    ("chat", tr("Чат в браузере"), tr("вопросы, тексты, объяснения; модели меняются в списке над чатом")),
    ("project", tr("Проект"), tr("агент правит папку вместе с вами, правки — после вашего «да»")),
    ("task", tr("Задача с проверкой"), tr("агент делает сам, программа запускает проверки")),
    ("models", tr("Модели"), tr("выбрать, скачать, удалить")),
    ("options", tr("Параметры"), tr("MoE, MTP, кеш, окно контекста, интернет")),
]


def menu(session):
    """Shows the main menu and returns the key of the chosen item, or None to quit."""
    while True:
        say()
        say(
            style.good(core.NAME)
            + "  "
            + router.short_name(session.model)
            + " · "
            + tr("окно {k}K", k=session.options.state["ctx"] // 1024)
            + " · "
            + tr("сервер: ")
            + session.status()
        )
        for i, (_, title, hint) in enumerate(MENU, 1):
            say(f"  {i}  {title:<20}  " + style.dim(hint))
        say(f"  q  {tr('Выход')}")
        answer = ask("> ").strip().lower()
        if answer in QUIT:
            return None
        if answer.isdigit() and 1 <= int(answer) <= len(MENU):
            return MENU[int(answer) - 1][0]
        say(tr("Введите номер пункта или q."))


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
    import threading

    import packages
    import rescue
    import sandbox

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
    if not chosen:
        return
    source, task = chosen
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
    offer_changes(folder, source)


def offer_changes(folder, source):
    stats = work.changes(folder).strip()
    if not stats:
        say(tr("Правок нет. Папка проекта не изменилась."))
        return
    say()
    say(tr("Правки:"))
    say(stats)
    if ask(tr("Перенести правки в {source}? [д/Н] ", source=source)).lower() in YES:
        target, _ = work.apply_patch(folder.parent)
        say(tr("Перенесено в ") + str(target))
        page = Path(target) / "index.html"
        if page.is_file() and ask(tr("Открыть страницу в браузере? [Д/н] ")).lower() not in NO:
            webbrowser.open(page.as_uri())
    else:
        say(tr("Не перенесено. Копия с правками: ") + str(folder))


def get(picked):
    """A path as is; a catalog entry downloaded first."""
    if isinstance(picked, dict):
        say(tr("Готовлю {file}. Один раз, нужен интернет.", file=picked["file"]))
        return provision.model(picked, progress)
    return picked


def main(argv=()):
    core.init()
    companions.activate()
    say(f"{core.NAME} {core.VERSION}")
    say(tr("Определяю оборудование…"))
    hw = hardware.detect()
    say(hardware.describe(hw))
    # The list of ggml-org on Hugging Face for the models screen: in the background, kept a day.
    shelf.refresh_in_background()
    prefs = json.loads(core.STATE.read_text(encoding="utf8")) if core.STATE.exists() else {}
    exe = Path(prefs["exe"]) if prefs.get("exe") and Path(prefs["exe"]).is_file() else next(iter(core.servers()), None)
    backend = (hardware.build_backend(exe.parent) if exe else None) or hardware.choose(hw)[0]
    model = Path(prefs["model"]) if prefs.get("model") and Path(prefs["model"]).is_file() else None
    session = None
    try:
        if exe is None:
            exe = provision.build(None, backend, progress)
            backend = hardware.build_backend(exe.parent) or backend
        while model is None:
            model = get(choose_model(hw, backend, None))
        session = Session(hw, exe, backend, model, prefs)
        session.use(model)
        while True:
            try:
                choice = menu(session)
                if choice is None:
                    return 0
                if choice == "chat":
                    session.ready()
                    say(tr("Чат открыт в браузере: ") + core.URL)
                    say(tr("Модель меняется в списке над чатом: остальные модели загружаются по выбору."))
                    webbrowser.open(core.URL)
                elif choice == "project":
                    session.ready()
                    project(session.model_id, session.ctx, session.options.state["web"])
                elif choice == "task":
                    run_task(session)
                elif choice == "models" or (choice == "options" and options_screen(session) == "model"):
                    picked = get(choose_model(hw, backend, session.model, session.stop))
                    if picked and picked != session.model:
                        session.use(picked)
            except (OSError, ValueError, RuntimeError, TimeoutError) as e:
                say()
                say(tr("Ошибка: ") + str(e))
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
            session.stop()


def options_screen(session):
    """The checklist; the server is started again with the new options only when they changed."""
    before = (dict(session.options.state), session.options.args())
    result = checklist(session.options)
    if result == "model":
        return "model"
    session.options.save()
    if (dict(session.options.state), session.options.args()) != before and session.model_id:
        say(tr("Параметры изменились: сервер запустится с ними при следующем чате или задаче."))
        session.stop()
    return None


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

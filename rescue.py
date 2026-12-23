"""Two helpers for the cases where the program could not tell a wrong result from a right one, or gave up on it.
Acceptance checks: before the agent starts, the model writes short checks of what the task says, by a request of its
own; they go into the baseline of the copy, the agent may read but not change them, and they join the project checks.
Recovery: after three failed attempts the model reads the task, the edits so far and the last output of the checks,
says why it failed and splits what is left into steps; each step gets two attempts in the same copy and the job ends
at the first step after which all checks pass.
Ladder: the rungs from cheap to costly after a failure, under one budget of agent runs and time (docs/escalation.md)."""

from i18n import tr
import ast
import functools
import json
import re
import shutil
import time
from pathlib import Path
import work

ACCEPT_PY, ACCEPT_JS, ACCEPT_CHECK = work.ACCEPT_PY, work.ACCEPT_JS, work.ACCEPT_CHECK
# Written by the acceptance script of a page when a requirement fails; any uncaught error counts too.
ACCEPT_FAIL = "ACCEPT FAIL"
WEB = re.compile(r"html|страниц|сайт|браузер|игр|холст|canvas|кнопк|\bpage\b|website|browser|\bgame\b|button", re.I)


def kind(folder, task):
    """'page' for a static site or a task that asks for one in a folder without Python, 'python' for a Python
    project, None when neither check can be written (npm, other languages)."""
    import preview

    target = preview.target(folder)
    if target and target[0] == "npm":
        return None
    if target:
        return "page"
    if any(folder.rglob("*.py")):
        return "python"
    if (folder / "package.json").is_file():
        return None
    return "page" if WEB.search(task) else None


def fence(text):
    """The code of an answer: inside a fence, also one the model opened and never closed."""
    m = re.search(r"```[a-zA-Z]*\s*\n(.*?)\n```", text, re.S)
    if m:
        return m[1].strip()
    text = re.sub(r"^\s*```[a-zA-Z]*[^\n]*\n", "", text)
    return re.sub(r"\n```\s*$", "", text).strip()


def script_ok(text):
    """A page script that parses: node --check when node is there, else balanced brackets (a cut answer fails)."""
    import subprocess
    import tempfile

    node = shutil.which("node")
    if node:
        with tempfile.TemporaryDirectory(prefix="imurd-accept-") as d:
            f = Path(d) / "a.js"
            f.write_text(text, encoding="utf8")
            try:
                return subprocess.run([node, "--check", str(f)], capture_output=True, timeout=30).returncode == 0
            except (OSError, subprocess.SubprocessError):
                pass
    bare = re.sub(r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|`(?:\\.|[^`\\])*`|//[^\n]*', "", text)
    return all(bare.count(a) == bare.count(b) for a, b in ("{}", "()", "[]"))


def requirements(task, ask, limit=12):
    """Every requirement of the task that can be checked on the result, one short phrase each; [] when the answer is
    not a list. The bench showed why: a check written straight from the task left out «the form hides»."""
    prompt = tr(
        "Выпиши все требования задачи, которые можно проверить у готового результата, по одному на строку: что должно быть "
        "и как оно должно себя вести, включая то, что должно исчезнуть, скрыться или не происходить. Каждое требование — одна короткая фраза "
        "словами задачи. Не пропускай ни одного и не добавляй того, чего в задаче нет. Ответь только JSON-массивом строк."
    )
    text = ask([{"role": "user", "content": prompt + "\n\n# " + tr("Задача") + "\n" + task}], 800, 0.1)
    m = re.search(r"\[.*\]", text, re.S)
    try:
        items = json.loads(m[0]) if m else []
    except ValueError:
        items = []
    return (
        [str(x).strip()[:200] for x in items if isinstance(x, str) and x.strip()][:limit]
        if isinstance(items, list)
        else []
    )


def write_accept(folder, task, ask=None):
    """Writes the acceptance check into the copy and returns its file name, or '' when none fits or the model's
    answer is not usable. ask: the chat call, brief.ask unless a test replaces it."""
    import brief

    ask = ask or brief.ask
    which = kind(folder, task)
    if which is None:
        return ""
    context = brief.digest(folder, 6000)
    listed = requirements(task, ask)
    # Kept beside the copy, for the job card: what the work is judged by.
    (folder.parent / "requirements.json").write_text(json.dumps(listed, ensure_ascii=False), encoding="utf8")
    if which == "python":
        prompt = tr(
            "Ниже обзор проекта и задача для ИИ-агента. Агент ещё не начал работу. Напиши файл {name} на unittest: "
            "от 2 до 6 коротких тестов, которые проверяют только то, что прямо сказано в задаче (имена функций и файлов, "
            "возвращаемые значения, ошибки на неверном вводе). Не проверяй то, чего в задаче нет: точные тексты сообщений, "
            "порядок, форматирование, если задача их не называет. Импортируй модули проекта внутри тестов, а не в начале файла, "
            "чтобы каждый тест падал отдельно. Только стандартная библиотека. Не длиннее 60 строк. Ответь только кодом.",
            name=ACCEPT_PY,
        )
    else:
        prompt = tr(
            "Ниже обзор проекта и задача для ИИ-агента: страница для браузера. Агент ещё не начал работу. Напиши скрипт {name}, "
            "который программа добавит в конец страницы. Он ждёт событие load и ещё 500 мс, затем проверяет по DOM и холсту "
            "только то, что прямо сказано в задаче: есть ли нужные элементы, текст, реакция на клик или клавишу. "
            'Каждую проверку оберни в try; при несоответствии вызывай console.error("{fail}: что не так"). '
            "Не проверяй цвета, размеры и тексты, которых нет в задаче. Без внешних библиотек. Не длиннее 60 строк. Ответь только кодом.",
            name=ACCEPT_JS,
            fail=ACCEPT_FAIL,
        )
    if listed:
        prompt += tr(
            " Проверь каждое требование из списка ниже, ни одного не пропусти: это важнее ограничения на число тестов, "
            "можно до 100 строк. Сообщение об ошибке начинай с номера требования."
        )
    block = (
        ("\n\n# " + tr("Требования") + "\n" + "\n".join(f"{i}. {r}" for i, r in enumerate(listed, 1))) if listed else ""
    )
    text = fence(
        ask(
            [
                {
                    "role": "user",
                    "content": prompt
                    + "\n\n# "
                    + tr("Проект")
                    + "\n"
                    + context
                    + "\n\n# "
                    + tr("Задача")
                    + "\n"
                    + task
                    + block,
                }
            ],
            3000,
        )
    )
    if which == "python":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return ""
        tests = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test")]
        if "unittest" not in text or not tests:
            return ""
        name = ACCEPT_PY
    else:
        if ACCEPT_FAIL not in text or len(text) > 16000 or not script_ok(text):
            return ""
        name = ACCEPT_JS
    (folder / name).write_text(text.rstrip() + "\n", encoding="utf8")
    return name


def summary(folder):
    """One line for the job status: which acceptance checks the agent works against."""
    try:
        listed = json.loads((folder.parent / "requirements.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        listed = []
    name = ACCEPT_PY if (folder / ACCEPT_PY).is_file() else ACCEPT_JS if (folder / ACCEPT_JS).is_file() else ""
    if name and listed:
        return tr("Приёмочная проверка {name} · требований {n}: ", name=name, n=len(listed)) + " · ".join(
            f"{i}) {r}" for i, r in enumerate(listed, 1)
        )
    if (folder / ACCEPT_PY).is_file():
        names = re.findall(r"def (test\w+)", (folder / ACCEPT_PY).read_text(encoding="utf8", errors="replace"))
        return tr("Приёмочные тесты {name}: ", name=ACCEPT_PY) + ", ".join(names)
    if (folder / ACCEPT_JS).is_file():
        found = re.findall(
            ACCEPT_FAIL + r':\s*([^"\'`]+)', (folder / ACCEPT_JS).read_text(encoding="utf8", errors="replace")
        )
        return tr("Приёмочная проверка страницы {name}: ", name=ACCEPT_JS) + "; ".join(f.strip() for f in found[:6])
    return ""


def analyse(task, folder, output, ask=None, limit=4):
    """(why it failed, steps of what is left). The steps are [] when the answer is not usable."""
    import brief

    ask = ask or brief.ask
    try:
        diff = work.git(folder, "diff", "HEAD", "--", ".", *work.NOPATCH).decode("utf8", errors="replace")
    except ValueError:
        diff = ""
    diff = diff[:6000] + ("\n…" if len(diff) > 6000 else "")
    prompt = tr(
        "ИИ-агент три раза пытался выполнить задачу, и проверки не прошли. Ниже задача, его правки и вывод последней проверки. "
        "Найди причину неудачи и раздели то, что осталось сделать, на шаги (от 1 до {limit}). Каждый шаг — одно законченное изменение "
        "с именами файлов и функций. Не повторяй шаги, которые уже сделаны правильно. Проверки менять нельзя. "
        'Ответь только JSON вида {{"why":"причина в одной-двух фразах","steps":["шаг 1","шаг 2"]}}.\n\n'
        "# Задача\n{task}\n\n# Правки агента\n{diff}\n\n# Вывод проверки\n{output}",
        limit=limit,
        task=task,
        diff=diff or tr("(правок нет)"),
        output=output[-3000:],
    )
    text = ask([{"role": "user", "content": prompt}], 1200, 0.1)
    m = re.search(r"\{.*\}", text, re.S)
    try:
        data = json.loads(m[0]) if m else {}
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    steps = data.get("steps")
    steps = [str(s).strip() for s in steps if str(s).strip()][:limit] if isinstance(steps, list) else []
    return str(data.get("why", "")).strip()[:600], steps


def split(folder, task, output, mode, test, abort, report, stats, ask=None, depth=1, stop=None, why_first=None):
    """The analysis of a failure and its steps, two attempts each, in the same copy. A step that fails its checks is
    analysed and split once more while depth allows. Returns the result of the first step after which all checks pass,
    or None. stats gets attempts, tests, why and the steps of the first analysis."""
    report(tr("Разбираю причину неудачи"))
    why, steps = analyse(task, folder, output, ask)
    if not steps:
        return None
    if why_first is None:
        stats.update(why=why, rescue=steps)
    plan = "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    for i, step in enumerate(steps, 1):
        report(tr("Разбор · шаг {i}/{n} · {step}", i=i, n=len(steps), step=step[:80]))
        message = tr(
            "Общая задача:\n{task}\n\nПрошлые попытки не прошли проверки. Причина: {why}\n\nПлан исправления:\n{plan}\n\n"
            "Сейчас выполни шаг {i}: {step}\nПравки прошлых попыток и шагов уже есть в коде.",
            task=task,
            why=why or "—",
            plan=plan,
            i=i,
            step=step,
        )
        one = {}
        try:
            result = work.run_job(folder, message, 10 * depth + i, mode, test, abort, report, one, tries=2, stop=stop)
        except ValueError:
            stats["attempts"] = stats.get("attempts", 0) + one.get("attempts", 0)
            if one.get("halt") or one.get("tests") is not False:
                raise
            stats["output"] = one.get("output", stats.get("output"))
            if depth > 1:
                deeper = split(
                    folder, message, one.get("output", ""), mode, test, abort, report, stats, ask, depth - 1, stop, why
                )
                if deeper is not None:
                    return tr("подшаг шага {i} · ", i=i) + deeper
            continue
        stats["attempts"] = stats.get("attempts", 0) + one.get("attempts", 0)
        stats["tests"] = one.get("tests", stats.get("tests"))
        return tr("шаг {i} из {n} · ", i=i, n=len(steps)) + result
    return None


def recover(folder, task, mode, test, abort, report, stats=None, ask=None):
    """run_job, and after three failed attempts the analysis and the steps. Raises the error of the first run when
    there is nothing to analyse or every step failed."""
    stats = {} if stats is None else stats
    try:
        return work.run_job(folder, task, 1, mode, test, abort, report, stats)
    except ValueError as first:
        output = stats.get("output")
        if mode != "dev" or stats.get("tests") is not False or not output:
            raise
        result = split(folder, task, output, mode, test, abort, report, stats, ask)
        if result is None and "rescue" not in stats:
            raise
        if result is None:
            raise ValueError(str(first) + tr(" Разбор неудачи не помог: {why}", why=stats["why"] or "—")) from first
        return tr("После разбора неудачи (") + result.replace(" · ", ") · ", 1)


# Agent runs and time of the whole ladder; the time is 3 first attempts, at least 10 minutes.
RUNS, MINUTES, TIMES = 10, 10, 3
RUNGS = {"retry": tr("повтор"), "clean": tr("чистая копия"), "split": tr("разбор и шаги"), "agent": tr("другой агент")}
NOISE = [
    re.compile(p, re.I)
    for p in (
        r'[A-Za-z]:[\\/][^\s\'"]*',
        r'(?:/tmp|/var/folders|/private)[^\s\'"]*',
        r"0x[0-9a-f]+",
        r'https?://[^\s\'"/]+',
        r":\d{2,5}\b",
        r"\b\d+(?:\.\d+)?\s*(?:ms|s|sec|seconds?)\b",
        r"\b\d\d:\d\d:\d\d\b",
        r"line \d+",
    )
]


def same(a, b):
    """Two outputs of the checks that differ only in times, ports, addresses and temporary paths."""
    if not a or not b:
        return False
    norm = lambda t: re.sub(r"\s+", " ", functools.reduce(lambda x, r: r.sub("#", x), NOISE, t)).strip()
    return norm(a) == norm(b)


def other_harness(root):
    """The agent to try instead of the one that failed, if it is installed and the window of the model fits it."""
    now = work.harness_of(root)
    other = "opencode" if now == "pi" else "pi"
    if other == "pi" and not work.PI.is_file():
        return None
    if other == "opencode" and not shutil.which("opencode"):
        return None
    try:
        config = json.loads((root / "opencode.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return None
    provider = config["providers"]["localllm"]
    (model,) = provider["models"]
    ctx = provider["models"][model]["limit"]["context"]
    if ctx < work.MIN_CTX[other]:
        return None
    return other, model, provider["settings"]["baseURL"].removesuffix("/v1"), ctx


def stronger_hint():
    return tr(
        " Если на компьютере помещается модель сильнее, попробуйте её: вкладка «Модель». Перезагрузку модели программа сама не делает."
    )


def ladder(folder, task, mode, test, abort, report, stats=None, ask=None, clock=time.monotonic):
    """The rungs after a failure, cheap ones first, each only where it applies:
    retry (run_job, 3 attempts with the output of the checks), clean copy (edits undone, 2 attempts with the last
    output and «another way»), split (analysis and steps, a failed step split once more), the other agent (pi or
    OpenCode, 2 attempts from the current copy). One budget for all: RUNS agent runs and max(MINUTES, TIMES × the
    first attempt). A rung ends early when an attempt gives the same output of the checks as the run before it, also
    the last run of the rung before: the next rung changes the approach. stats: rung (the one that solved), rungs (reached),
    runs, why, rescue, halt."""
    stats = {} if stats is None else stats
    if mode != "dev" or test == "no":
        return work.run_job(folder, task, 1, mode, test, abort, report, stats)
    root = folder.parent
    start = clock()
    state = dict(runs=0, limit=None, kind="")

    def stop(failed):
        if state["runs"] == 1 and state["limit"] is None:
            state["limit"] = max(MINUTES * 60, TIMES * (clock() - start))
        if state["runs"] >= RUNS:
            state["kind"] = "budget"
            return tr("Исчерпан бюджет: {n} запусков агента.", n=RUNS)
        if state["limit"] is not None and clock() - start > state["limit"]:
            state["kind"] = "budget"
            return tr("Исчерпан бюджет времени: {m} мин.", m=round(state["limit"] / 60))
        if failed is not None and state.get("last") is not None and same(failed, state["last"]):
            state["kind"] = "loop"
            return tr("Вывод проверок не изменился: агент ходит по кругу.")
        if failed is not None:
            state["last"] = failed
        state["runs"] += 1
        return ""

    head = work.git(folder, "rev-parse", "HEAD").decode().strip()
    rungs = stats["rungs"] = []

    def climb(name, run):
        """Runs one rung: (result or None, the error that ended it)."""
        rungs.append(name)
        state["kind"] = ""
        one = {}
        try:
            result = run(one)
        except ValueError as e:
            stats["attempts"] = stats.get("attempts", 0) + one.get("attempts", 0)
            for k in ("why", "rescue"):
                if k in one:
                    stats[k] = one[k]
            if one.get("output"):
                stats["output"] = one["output"]
            state["error"] = e
            if state["kind"] == "budget":
                finish(e)
            if not state["kind"] and one.get("tests") is not False:
                raise
            return None, e
        stats["attempts"] = stats.get("attempts", 0) + one.get("attempts", 0)
        for k in ("why", "rescue", "tests", "isolated", "output"):
            if k in one:
                stats[k] = one[k]
        if result is None:
            return None, None
        stats["rung"] = name
        return tr("Решено на ступени «{name}» · ", name=RUNGS[name]) + result, None

    def finish(error):
        stats["runs"] = state["runs"]
        stats["tests"] = False
        reached = RUNGS[rungs[-1]] if rungs else "—"
        raise ValueError(
            tr("Лестница пройдена до ступени «{name}», проверки не прошли. ", name=reached)
            + str(error or state.get("error") or "")
            + stronger_hint()
        )

    try:
        result, error = climb(
            "retry", lambda one: work.run_job(folder, task, 1, mode, test, abort, report, one, stop=stop)
        )
        if result:
            return result
        if not stats.get("output"):
            finish(error)
        report(tr("Ступень «{name}»: правки отменены, задание заново", name=RUNGS["clean"]))
        work.git(folder, "reset", "-q", "--hard", head)
        work.git(folder, "clean", "-qfd")
        hint = tr(
            "\n\nПрошлый подход не прошёл проверки, его правки отменены: код снова исходный. Попробуй другой подход. Последний вывод проверок:\n"
        )
        result, error = climb(
            "clean",
            lambda one: work.run_job(
                folder, task + hint + stats["output"][-1500:], 2, mode, test, abort, report, one, tries=2, stop=stop
            ),
        )
        if result:
            return result
        result, error = climb(
            "split", lambda one: split(folder, task, stats["output"], mode, test, abort, report, one, ask, 2, stop)
        )
        if result:
            return result
        other = other_harness(root)
        if other:
            name, model, url, ctx = other
            before = work.harness_of(root)
            report(tr("Ступень «{name}»: {agent}", name=RUNGS["agent"], agent=work.HARNESSES[name]))
            if name == "pi":
                work.pi_config(root, model, url, ctx)
            (root / "harness.txt").write_bytes(name.encode())
            try:
                result, error = climb(
                    "agent",
                    lambda one: work.run_job(
                        folder,
                        task
                        + tr("\n\nДругой агент уже пытался, его правки есть в коде. Последний вывод проверок:\n")
                        + stats["output"][-1500:],
                        30,
                        mode,
                        test,
                        abort,
                        report,
                        one,
                        tries=2,
                        stop=stop,
                    ),
                )
            finally:
                (root / "harness.txt").write_bytes(before.encode())
            if result:
                return result
        finish(error)
    finally:
        stats["runs"] = state["runs"]

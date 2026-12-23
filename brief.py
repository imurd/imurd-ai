"""Task wizard: AGENTS.md from a project digest, clarifying questions, a structured task.
The model is called directly through the chat API, without the agent loop."""

from i18n import tr
import hashlib
import json
import os
import re
from pathlib import Path
import core
import work

BRIEFS = core.ROOT / "briefs"
# (name, text with <placeholders>, mode). A filled template gives the agent goal, limits and a check.
TEMPLATES = [
    (
        tr("Найти и исправить ошибку"),
        tr(
            "Найди и исправь ошибку: <что происходит> при <как воспроизвести>.\nОжидается: <что должно быть>.\n"
            "Не меняй остальное поведение. Добавь тест, который ловит эту ошибку, рядом с существующими тестами."
        ),
        "dev",
    ),
    (
        tr("Добавить функцию"),
        tr(
            "Добавь в <файл или модуль> функцию <имя>(<аргументы>), которая <что делает>.\n"
            "Крайние случаи: <пустой ввод, неверные данные — что вернуть или какую ошибку бросить>.\nДобавь тесты в стиле существующих."
        ),
        "dev",
    ),
    (
        tr("Покрыть тестами"),
        tr(
            "Напиши тесты для <модуль или функция> в стиле существующих тестов проекта.\n"
            "Покрой обычные случаи и крайние: <какие>. Код проекта не меняй."
        ),
        "dev",
    ),
    (
        tr("Упростить код"),
        tr(
            "Упрости <функция или файл> без изменения поведения: <что мешает — длина, повторы, вложенность>.\n"
            "Существующие тесты должны проходить без изменений."
        ),
        "dev",
    ),
    (
        tr("Объяснить код"),
        tr(
            "Объясни, как устроен <модуль или сценарий>: основные функции, кто кого вызывает, где хранятся данные, "
            "какие есть слабые места. Код не меняй."
        ),
        "read",
    ),
    (
        tr("Обновить README"),
        tr(
            "Обнови README: назначение, как установить, запустить и проверить проект. "
            "Пиши только то, что видно в коде, ничего не придумывай."
        ),
        "dev",
    ),
]
KEY_FILES = (
    "readme.md",
    "readme.txt",
    "readme",
    "requirements.txt",
    "pyproject.toml",
    "setup.cfg",
    "setup.py",
    "package.json",
    "cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "makefile",
    "dockerfile",
    "docker-compose.yml",
    "tsconfig.json",
)
CODE = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".cs",
    ".cpp",
    ".c",
    ".h",
    ".rb",
    ".php",
    ".sql",
    ".sh",
    ".ps1",
    ".html",
    ".css",
    ".vue",
}


def brief_path(source):
    return BRIEFS / (hashlib.sha1(str(Path(source).resolve()).lower().encode()).hexdigest()[:16] + ".md")


def load_brief(source):
    try:
        return brief_path(source).read_text(encoding="utf8")
    except OSError:
        return ""


def save_brief(source, text):
    BRIEFS.mkdir(exist_ok=True)
    path = brief_path(source)
    if text.strip():
        path.write_text(text.strip() + "\n", encoding="utf8")
    else:
        path.unlink(missing_ok=True)


def digest(src, limit=14000):
    """Compact view of a project: file tree, key files and the start of source files. Same filter as the copy."""
    src = Path(src).resolve()
    files = []
    for folder, dirs, names in os.walk(src):
        path = Path(folder)
        dirs[:] = sorted(
            d
            for d in dirs
            if d.lower() not in work.SKIP
            and not (path == src and d.lower() in work.ROOT_SKIP)
            and not (path / d).is_symlink()
        )
        for name in sorted(names):
            f = path / name
            if name.lower() in work.EXCLUDE or name.lower().startswith(".env") or f.is_symlink():
                continue
            files.append(f)
            if len(files) > 400:
                break
    rel = lambda f: f.relative_to(src).as_posix()
    parts = [tr("Файлы проекта:\n") + "\n".join(rel(f) for f in files[:200]) + ("\n…" if len(files) > 200 else "")]
    budget = limit - len(parts[0])
    key = [f for f in files if f.name.lower() in KEY_FILES]
    code = [f for f in files if f.suffix.lower() in CODE and f not in key]
    # Tests first: they show conventions and how the project is checked.
    code.sort(key=lambda f: (not f.name.lower().startswith("test"), len(f.parts), f.name))
    for f, lines in [(f, 60) for f in key] + [(f, 40) for f in code]:
        if budget < 300:
            break
        try:
            text = f.read_text(encoding="utf8", errors="replace")
        except OSError:
            continue
        head = "\n".join(text.splitlines()[:lines])[: min(budget - 100, 2500)]
        block = f"\n--- {rel(f)} ---\n{head}"
        parts.append(block)
        budget -= len(block)
    return "\n".join(parts)


def ask(messages, max_tokens=1500, temperature=0.2):
    data = core.api(
        "/v1/chat/completions",
        dict(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            chat_template_kwargs={"enable_thinking": False},
        ),
        300,
    )
    return (data["choices"][0]["message"].get("content") or "").strip()


def strip_fence(text):
    m = re.fullmatch(r"\s*```(?:markdown|md)?\s*\n(.*?)\n```\s*", text, re.S)
    return m[1] if m else text


def describe(src):
    """AGENTS.md: what a coding agent must know about this project, in at most ~60 lines."""
    prompt = tr(
        "Ниже обзор проекта. Напиши файл AGENTS.md для ИИ-агента, который будет менять этот код. "
        "Только факты, которые видны в обзоре; если чего-то не видно, не придумывай. Разделы: "
        "## Назначение (1–2 строки), ## Стек и зависимости, ## Структура (ключевые файлы и за что отвечают), "
        "## Соглашения (стиль, именование, как устроены существующие функции и тесты), ## Проверка (точная команда запуска тестов, если они есть), "
        "## Нельзя (что не трогать: каждый путь или маску пиши в обратных кавычках, например `migrations/` или `*.lock`; "
        "это станет запретом на правку). Не больше 60 строк. Ответь только содержимым файла.\n\n"
    ) + digest(src)
    return with_checks(strip_fence(ask([{"role": "user", "content": prompt}], 1500)), src)


def with_checks(agents, src):
    """The 'Проверка' section holds the commands found in the project files, not the model's guess:
    «проверки проекта» runs exactly these commands."""
    found = work.project_checks(Path(src), "")
    lines = agents.splitlines()
    out = []
    skip = False
    for line in lines:
        if line.startswith("#"):
            skip = bool(re.match(r"#+\s*(Проверк|Checks?\b)", line, re.I))
            if skip:
                continue
        if not skip:
            out.append(line)
    block = (
        [tr("## Проверка"), *(f"- `{c}`" for c in found)]
        if found
        else [
            tr("## Проверка"),
            tr("Проверок в проекте не найдено. Впишите сюда команды в обратных кавычках, по одной в строке."),
        ]
    )
    # Before 'Нельзя' when it exists, else at the end.
    at = next((i for i, l in enumerate(out) if re.match(r"#+\s*(Нельзя|Do not)", l)), len(out))
    return "\n".join(out[:at] + block + [""] + out[at:]).strip() + "\n"


def plan(task, agents, src, limit=6):
    """The task as 1 to limit steps for a small model: each step a finished change that can be checked by itself.
    A task that is small already stays one step."""
    context = agents or digest(src, 8000)
    prompt = (
        tr(
            "Ниже описание проекта и задача для ИИ-агента с небольшим окном контекста. Раздели задачу на последовательные шаги "
            "(от 1 до {limit}). Каждый шаг — законченное изменение кода, после которого проект работает и проверки проходят; "
            "шаг называет файлы и функции, которые меняет. Если задача небольшая, оставь один шаг. Не добавляй шагов, которых нет в задаче: "
            "без рефакторинга, документации и «проверь», если об этом не просили. "
            "Ответь только JSON-массивом строк.\n\n# Проект\n",
            limit=limit,
        )
        + context
        + tr("\n\n# Задача\n")
        + task
    )
    text = ask([{"role": "user", "content": prompt}], 1200, 0.1)
    m = re.search(r"\[.*\]", text, re.S)
    try:
        steps = json.loads(m[0]) if m else []
    except ValueError:
        steps = []
    steps = [imperative(str(s).strip()) for s in steps if str(s).strip()][:limit]
    return steps or [task]


def parse_questions(text):
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        raise ValueError(tr("Модель не вернула список вопросов"))
    try:
        items = json.loads(m[0])
    except ValueError:
        # Models put regular expressions like \d into strings: escape lone backslashes and retry.
        try:
            items = json.loads(re.sub(r'\\(?![\\/"bfnrtu])', r"\\\\", m[0]))
        except ValueError as e:
            raise ValueError(tr("Не удалось разобрать вопросы модели")) from e
    out = []
    for x in items:
        if isinstance(x, dict) and str(x.get("q", "")).strip():
            out.append((str(x["q"]).strip()[:300], str(x.get("default", "")).strip()[:300]))
    return out[:5]


def questions(task, agents, src):
    """Up to five questions that change the implementation, each with a proposed answer."""
    context = agents or digest(src, 8000)
    prompt = tr(
        "Ты помогаешь поставить задачу ИИ-агенту для кода. Ниже описание проекта и задача от пользователя. "
        "Задай от 0 до 5 уточняющих вопросов, ответы на которые меняют реализацию: имена функций и файлов, формат данных, "
        "поведение в крайних случаях, что считать готовым. Не спрашивай то, что видно из проекта. К каждому вопросу предложи разумный ответ, "
        'согласованный с кодом проекта и выбирающий вариант, который полнее выполняет задачу, а не сужает её. Ответь только JSON-массивом вида [{{"q":"вопрос","default":"ответ"}}].\n\n'
        "# Проект\n{context}\n\n# Задача\n{task}",
        context=context,
        task=task,
    )
    return parse_questions(ask([{"role": "user", "content": prompt}], 1200))


def compose(task, answers, agents, src):
    """Structured task the agent cannot misread: goal, files, constraints, done criteria, check."""
    # An unanswered question stays open: the model's own guess locked in a narrower task in the A/B bench.
    qa = "\n".join(
        f"- {q} — "
        + (a.strip() or tr("на усмотрение агента: выбери вариант, который полнее выполняет исходную задачу"))
        for q, a in answers
    ) or tr("- (уточнений нет)")
    context = agents or digest(src, 8000)
    prompt = tr(
        "Составь задание для ИИ-агента, который правит код этого проекта. Используй исходную формулировку, ответы на уточнения и описание проекта. "
        "Разделы: ## Цель, ## Что сделать (нумерованные шаги, с точными именами функций, файлов и форматов), ## Ограничения, "
        "## Готово, когда (проверяемые критерии), ## Проверка (команда тестов, если она есть в проекте). "
        "Исходная задача главнее уточнений: если ответ сужает её цель или противоречит ей, следуй задаче. "
        "Каждый шаг начинается с глагола действия: добавь, измени, исправь, удали, напиши. Не делай шагами «убедись» и «проверь». "
        "В разделе «Готово, когда» перечисли проверяемое поведение кода: что вернуть и какую ошибку бросить на каком входе. "
        "Не добавляй требований, которых нет в задаче и ответах. Пиши кратко, по-русски. Ответь только текстом задания.\n\n"
        "# Проект\n{context}\n\n# Исходная задача\n{task}\n\n# Уточнения\n{qa}",
        context=context,
        task=task,
        qa=qa,
    )
    return imperative(strip_fence(ask([{"role": "user", "content": prompt}], 1500)))


def imperative(text):
    """'Убедись, что X' as a step made the agent look and change nothing: turn it into an action."""
    return re.sub(
        r"(?m)^(\s*(?:\d+[.)]|[-*])?\s*)(?:(?:Убедись|Убедитесь|Проверь|Проверьте),?\s+что|(?:Make sure|Ensure|Verify|Check)\s+that)\s+",
        tr(r"\1Сделай так: "),
        text,
    )


from textual.widgets import Static, Button, Input, TextArea, Collapsible
from textual.containers import Horizontal, Vertical
import asyncio


def view():
    with Collapsible(title=tr("Подготовить задание с моделью · AGENTS.md и уточнения"), id="briefbox"):
        yield Static(
            tr(
                "1. «Описать проект» создаёт AGENTS.md по коду проекта. 2. «Уточнить задание» задаёт до 5 вопросов к тексту задания. "
                "3. «Собрать задание» заменяет текст в редакторе на подробное задание. Исходный проект не меняется: AGENTS.md кладётся только в копию.\n"
                "Замер на 5 задачах со скрытыми тестами (Qwen3.8-35B): без мастера решено 11 из 15, с собранным заданием 3 из 15. "
                "Для небольших задач надёжнее короткое задание своими словами."
            ),
            classes="dim",
        )
        with Horizontal():
            yield Button(tr("Описать проект"), id="describe")
            yield Button(tr("Уточнить задание"), id="clarify")
            yield Button(tr("Собрать задание"), id="compose", variant="success")
        with Vertical(id="qa"):
            yield Static(
                tr("Ответьте своими словами. Пустое поле — на усмотрение агента. Подсказка модели видна серым в поле."),
                classes="dim",
            )
            for i in range(5):
                yield Static(id=f"q{i}", markup=False)
                yield Input(id=f"a{i}")
            yield Button(tr("Взять подсказки модели"), id="acceptqa")
        yield Static(tr("AGENTS.md для этого проекта · можно править"), classes="heading")
        yield TextArea("", id="brief", soft_wrap=True)
        yield Button(tr("Сохранить AGENTS.md"), id="savebrief")


class Brief:
    def brief_source(self):
        return self.srcpath()

    def refresh_brief(self):
        """Show the saved AGENTS.md of the selected project and drop questions of another task."""
        self.qa_items = []
        self.w("qa").display = False
        try:
            text = load_brief(self.brief_source())
        except ValueError:
            text = ""
        if self.w("brief").text != text:
            self.w("brief").load_text(text)

    def show_questions(self, items):
        self.qa_items = items
        for i in range(5):
            has = i < len(items)
            self.w(f"q{i}").display = self.w(f"a{i}").display = has
            if has:
                self.w(f"q{i}").update(f"{i + 1}. {items[i][0]}")
                self.w(f"a{i}").value = ""
                self.w(f"a{i}").placeholder = tr("Подсказка модели: ") + items[i][1] if items[i][1] else tr("Ваш ответ")
        self.w("qa").display = bool(items)

    async def brief_action(self, key):
        w = self.w
        src = self.brief_source()
        if key == "acceptqa":
            for i, (_, hint) in enumerate(self.qa_items):
                if not w(f"a{i}").value.strip():
                    w(f"a{i}").value = hint
            self.note(tr("Подсказки подставлены в пустые поля · поправьте, если нужно"))
            return
        if key == "savebrief":
            save_brief(src, w("brief").text)
            self.note(
                tr("AGENTS.md сохранён для ") + str(src)
                if w("brief").text.strip()
                else tr("AGENTS.md для проекта удалён")
            )
            return
        if key == "describe":
            self.note(tr("Модель читает проект…"))
            text = await asyncio.to_thread(describe, src)
            w("brief").load_text(text)
            save_brief(src, text)
            self.note(
                tr(
                    "AGENTS.md готов · {text} строк · проверьте и при необходимости поправьте",
                    text=len(text.splitlines()),
                )
            )
            return
        task = w("jobtext").text.strip()
        if key == "clarify":
            if not task:
                raise ValueError(tr("Сначала опишите задание в редакторе"))
            self.brief_task = task
            self.note(tr("Модель формулирует вопросы…"))
            items = await asyncio.to_thread(questions, task, w("brief").text, src)
            self.show_questions(items)
            self.note(
                tr("Вопросов {items} · поправьте ответы и нажмите «Собрать задание»", items=len(items))
                if items
                else tr("Уточнений не нужно · можно собирать задание")
            )
            return
        base = getattr(self, "brief_task", "") if self.qa_items else task
        if not base:
            raise ValueError(tr("Сначала опишите задание в редакторе"))
        answers = [(q, w(f"a{i}").value) for i, (q, _) in enumerate(self.qa_items)]
        self.note(tr("Модель собирает задание…"))
        text = await asyncio.to_thread(compose, base, answers, w("brief").text, src)
        w("jobtext").load_text(text)
        self.show_questions([])
        self.note(tr("Задание собрано в редакторе · проверьте его и запускайте"))

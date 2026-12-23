"""Typed editor for the profile allowlist."""

from i18n import tr
import shlex
from textual.widgets import Static, Select, Input, Button, Checkbox, Collapsible, TabbedContent
from textual.containers import VerticalScroll, Horizontal
import core
import lab
import experiments as exp

CACHE = "f32 f16 bf16 q8_0 q4_0 q4_1 q5_0 q5_1 iq4_nl".split()
# option, id, label, description, choices (None means an integer)
FIELDS = [
    (
        "-c",
        "ctx",
        tr("Контекст, токенов"),
        tr("Вопрос, история и ответ делят это окно. 32768 = 32K. Большое окно требует больше памяти."),
        None,
    ),
    ("-t", "threads", tr("Потоки CPU"), tr("Число потоков при генерации. Начните с 16 и сравните скорость."), None),
    (
        "-ngl",
        "layers",
        tr("Слои GPU"),
        tr("0 оставляет слои на CPU. Чем больше слоёв на GPU, тем выше расход VRAM. Можно ввести auto или all."),
        None,
    ),
    (
        "--fit",
        "fit",
        tr("Автоподбор памяти"),
        tr("Подбирает незаданные параметры под свободную видеопамять. Явно заданные значения ограничивают подбор."),
        ["on", "off"],
    ),
    (
        "--fit-target",
        "reserve",
        tr("Резерв VRAM, МиБ"),
        tr("Запас видеопамяти для Windows и других приложений при автоподборе. Например, 1024."),
        None,
    ),
    (
        "--cpu-moe",
        "experts",
        tr("Все эксперты MoE на CPU"),
        tr("Экономит VRAM за счёт оперативной памяти. Для MoE-моделей."),
        True,
    ),
    (
        "--n-cpu-moe",
        "nexperts",
        tr("Эксперты первых N слоёв на CPU"),
        tr("Частичный перенос экспертов в RAM. Не совмещайте с переносом всех экспертов."),
        None,
    ),
    (
        "-fa",
        "flash",
        "Flash Attention",
        tr("Ускорение внимания. auto оставляет выбор серверу. Доступность зависит от сборки и GPU."),
        ["auto", "on", "off"],
    ),
    (
        "-ctk",
        "cachek",
        tr("Кеш ключей K"),
        tr("f16 сохраняет точность. Квантизация экономит память, но может повлиять на качество."),
        CACHE,
    ),
    (
        "-ctv",
        "cachev",
        tr("Кеш значений V"),
        tr("Для квантованных значений V может потребоваться Flash Attention. При ошибках верните f16."),
        CACHE,
    ),
    (
        "-b",
        "batch",
        tr("Логический пакет, токенов"),
        tr("Верхний предел числа токенов при обработке входа. Увеличение может ускорить длинный запрос."),
        None,
    ),
    (
        "-ub",
        "micro",
        tr("Физический пакет, токенов"),
        tr("Часть пакета за один шаг вычислений. Уменьшайте при нехватке памяти."),
        None,
    ),
    (
        "-tb",
        "batchthreads",
        tr("Потоки CPU для входа"),
        tr("Используются при обработке запроса. Потоки генерации задаются отдельно."),
        None,
    ),
    (
        "--load-mode",
        "loadmode",
        tr("Загрузка весов"),
        tr("none отключает отображение файла в память в используемой сборке. Сравните расход RAM и время запуска."),
        ["none", "mmap"],
    ),
    (
        "--verbose",
        "verbose",
        tr("Подробный журнал"),
        tr("Включите на время диагностики. Лог может быстро расти."),
        True,
    ),
    (
        "--verbosity",
        "level",
        tr("Уровень журнала"),
        tr("Чем выше порог, тем больше сообщений. Для обычной работы оставьте пустым."),
        None,
    ),
]
ALIASES = {"--ctx-size": "-c", "--threads": "-t", "--gpu-layers": "-ngl", "--flash-attn": "-fa"}
SPECS = {k: spec for k, *spec in FIELDS}


def view():
    yield Static(
        tr("Меняйте значения ниже. Пустое поле оставляет выбор серверу. Чтобы создать копию, укажите другое имя.")
    )
    yield Input(id="name", placeholder=tr("Имя профиля"))
    yield Static(id="draftinfo", markup=False)
    with Horizontal():
        yield Button(tr("Применить · F5"), id="applyprofile", variant="success")
        yield Button(tr("Только сохранить"), id="save")
        yield Button(tr("Отменить правки"), id="load")
    with VerticalScroll(id="fields"):
        yield Static(
            tr(
                "F5 запускает сервер или перезапускает его с очисткой чата. Сохранение без запуска не меняет работающий сервер."
            ),
            classes="dim",
        )
        for group, start, end in [
            (tr("Контекст и процессор"), 0, 2),
            (tr("Видеопамять и эксперты MoE"), 2, 7),
            (tr("Внимание и кеш"), 7, 10),
            (tr("Обработка входа"), 10, 13),
            (tr("Загрузка и журнал"), 13, 16),
        ]:
            with Collapsible(title=group, collapsed=start > 0):
                for key, ident, title, helptext, choices in FIELDS[start:end]:
                    options = {"id": "opt_" + ident}
                    label = title + "  ·  " + key
                    if choices is True:
                        yield Checkbox(label, **options)
                    else:
                        yield Static(label, classes="heading")
                        if choices:
                            names = {"on": tr("Включено"), "off": tr("Выключено"), "auto": tr("Автоматически")}
                            yield Select([(names.get(a, a), a) for a in choices], prompt=tr("По умолчанию"), **options)
                        else:
                            yield Input(placeholder=tr("По умолчанию"), **options)
                    yield Static(helptext, classes="dim")
        with Collapsible(title=tr("Аргументы и команда сервера")):
            yield Static(
                tr(
                    "Список аргументов профиля. Для ручной правки включите режим ниже. При выключении вернутся значения формы."
                )
            )
            yield Checkbox(tr("Ввести аргументы вручную"), id="rawmode")
            yield Input(id="args", disabled=True)
            yield Static(tr("После запуска здесь появится команда сервера."), id="cmd", markup=False)


def parse(tokens):
    out = {}
    it = iter(tokens)
    for arg in it:
        k = ALIASES.get(arg, arg)
        if k not in SPECS or k in out:
            raise ValueError(tr("Неизвестный или повторный параметр ") + arg)
        choices = SPECS[k][-1]
        if choices is True:
            out[k] = True
        else:
            val = next(it, None)
            if not val:
                raise ValueError(tr("Нет значения ") + arg)
            if choices and val not in choices:
                raise ValueError(tr("Проверьте значение ") + arg)
            if not choices and not (k == "-ngl" and val in ("auto", "all")):
                low = 0 if k in ("-ngl", "--fit-target", "--n-cpu-moe", "--verbosity", "-c") else 1
                if not val.isascii() or not val.isdigit() or len(val) > 9 or int(val) < low:
                    raise ValueError(tr("{v} · целое число от {low}", v=SPECS[k][1], low=low))
            out[k] = val
    for a, b in [("--cpu-moe", "--n-cpu-moe"), ("--verbose", "--verbosity")]:
        if a in out and b in out:
            raise ValueError(tr("Выберите один параметр из ") + a + tr(" и ") + b)
    if "-ub" in out and "-b" in out and int(out["-ub"]) > int(out["-b"]):
        raise ValueError(tr("Физический пакет не должен превышать логический."))
    if out.get("--fit") == "off" and "--fit-target" in out:
        raise ValueError(tr("Очистите резерв VRAM или включите автоподбор."))
    return out


class Editor:
    def load(self):
        name = self.val("profile")
        self.editor_name = name
        self.w("name").value = name
        tokens = core.PROFILES[name]
        self.w("args").value = shlex.join(tokens)
        try:
            data = parse(tokens)
            self.w("rawmode").value = False
        except ValueError:
            data = {}
            self.w("rawmode").value = True
        for k, i, _, _, opts in FIELDS:
            widget = self.w("opt_" + i)
            if opts is True:
                widget.value = k in data
            elif opts and k not in data:
                widget.clear()
            else:
                widget.value = data.get(k, "")
        self.preview()

    def candidate(self):
        name = self.w("name").value.strip()
        if not name:
            raise ValueError(tr("Укажите имя профиля."))
        if self.w("rawmode").value:
            tokens = shlex.split(self.w("args").value)
        else:
            tokens = []
            for k, i, _, _, opts in FIELDS:
                value = self.w("opt_" + i).value
                if opts is True:
                    if value:
                        tokens.append(k)
                elif isinstance(value, str) and value.strip():
                    tokens.extend([k, value.strip()])
        data = parse(tokens)
        if not data:
            raise ValueError(tr("Задайте хотя бы один параметр."))
        try:
            unchanged = name in core.PROFILES and parse(core.PROFILES[name]) == data
        except ValueError:
            unchanged = False
        if unchanged:
            tokens = list(core.PROFILES[name])
        elif name in exp.TUNING or name in core.TUNE or name in lab.plans["Все серии"]:
            raise ValueError(tr("Шаблон теста защищён. Введите новое имя профиля."))
        return name, tokens

    def preview(self):
        if not self.is_running:
            return
        if not hasattr(self, "editor_name"):
            return
        w = self.w
        raw = w("rawmode").value
        w("args").disabled = not raw
        for _, i, *_ in FIELDS:
            w("opt_" + i).disabled = raw
        try:
            name, args = self.candidate()
            if not raw and w("args").value != shlex.join(args):
                w("args").value = shlex.join(args)
            same = core.PROFILES.get(name) == args
            active = self.s.alive() and self.s.active == (*self.selection()[:2], name) and self.running_args == args
            info = (
                tr("Параметры применены")
                if active
                else tr("Сохранено · F5 для запуска")
                if same
                else tr("Есть изменения · F5 для применения")
            )
        except ValueError as e:
            info = str(e)
        w("draftinfo").update(tr("Профиль · {editor_name}   /   {info}", editor_name=self.editor_name, info=info))

    def commit_profile(self, name, args):
        old = core.PROFILES.get(name)
        core.PROFILES[name] = args
        try:
            core.save_settings()
        except Exception:
            if old is None:
                core.PROFILES.pop(name, None)
            else:
                core.PROFILES[name] = old
            raise
        box = self.w("profile")
        box.set_options([(tr("Профиль  ·  ") + tr(a), a) for a in core.PROFILES])
        box.value = name
        self.editor_name = name
        self.preview()

    def edit(self):
        self.commit_profile(*self.candidate())
        self.note(tr("Профиль сохранён. Для применения нажмите F5."))

    def action_apply_settings(self):
        tabs = self.query_one(TabbedContent)
        if self.busy:
            self.notify(tr("Дождитесь завершения операции или нажмите F8."))
            return
        if tabs.active != "more" or self.w("section").value != "profiles":
            tabs.active = "more"
            self.w("section").value = "profiles"
            self.notify(tr("Проверьте параметры и нажмите F5 для применения."))
            return
        self.run_worker(self.dispatch("applyprofile"))

    async def apply_profile(self):
        name, args = self.candidate()
        exe, model, _ = self.selection()
        if not exe.is_file() or not model.is_file():
            raise ValueError(tr("Сначала выберите модель и сборку."))
        if self.interactive is not None:
            raise ValueError(tr("Закройте интерактивный OpenCode."))
        sel = (exe, model, name)
        previous = self.s.active if self.s.alive() else None
        prior_args = list(self.running_args) if previous else None
        if previous == sel and prior_args == args:
            self.commit_profile(name, args)
            self.note(tr("Параметры уже применены. Чат сохранён."))
            return

        def start(selection, tokens):
            key = selection[2]
            saved = core.PROFILES.get(key)
            core.PROFILES[key] = tokens
            try:
                self.launch(selection)
            finally:
                if saved is None:
                    core.PROFILES.pop(key, None)
                else:
                    core.PROFILES[key] = saved

        self.note(tr("Проверяю запуск с новыми параметрами…"))
        if previous:
            self.s.stop()
        try:
            start(sel, args)
            await self.wait_ready()
            if self.abort.is_set():
                raise InterruptedError(tr("Отменено"))
            self.commit_profile(name, args)
        except Exception as exc:
            self.s.stop()
            if previous and not getattr(self, "closing_app", False):
                start(previous, prior_args)
                if not self.abort.is_set():
                    await self.wait_ready()
                    raise ValueError(str(exc) + tr(" · предыдущий запуск восстановлен")) from exc
            raise
        core.save(core.STATE, self.prefs())
        self.note(tr("Применён профиль ") + name + tr(" · сервер готов"))

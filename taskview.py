from i18n import tr
import projects
import brief
import desktop
import jobs
import starters
from textual.widgets import (
    Button,
    Static,
    Select,
    Input,
    TextArea,
    Checkbox,
    Collapsible,
    TabbedContent,
)
from textual.containers import Vertical, VerticalScroll, Horizontal
from pathlib import Path
import asyncio
import subprocess
import shutil
import work
import core
import system
import hardware
import companions
from actions import Extras, buttons

SECTIONS = [
    (tr("Параметры запуска"), "profiles"),
    (tr("Порт, CUDA и экспорт настроек"), "tools"),
    (tr("Лаборатория · контекст, кеш и сравнение моделей"), "laboratory"),
    (tr("Подбор профиля для кода"), "code"),
    (tr("Короткий тест скорости"), "tests"),
]
# Shown only in the mode for experienced users (settings.json "advanced": true).
ADVANCED_SECTIONS = {"laboratory", "code"}


def sections(advanced):
    return [s for s in SECTIONS if advanced or s[1] not in ADVANCED_SECTIONS]


MODES = [
    (tr("Изменить копию проекта"), "dev"),
    (tr("Только проанализировать"), "read"),
    (tr("Открыть интерактивный OpenCode"), "assist"),
]


def text(s="", **kw):
    return Static(s, markup=False, **kw)


def task_view():
    with VerticalScroll(id="flow"):
        with Vertical(id="form"):
            yield text(tr("1   Выберите проект"), classes="heading")
            with Vertical(id="custom"):
                yield Select([], id="projects", prompt=tr("Сохранённые проекты"))
                yield Select(
                    [(name, str(i)) for i, (name, _, _) in enumerate(starters.STARTERS)],
                    id="starter",
                    prompt=tr("Новый проект из заготовки"),
                )
                with Horizontal():
                    yield Input(id="src", placeholder=tr("Полный путь к папке проекта"))
                    yield Button(tr("Обзор…"), id="browse")
                    yield Button(tr("Сохранить"), id="remember")
                    yield Button(tr("Очистить"), id="forget")
                yield from projects.confirmation()
                yield text(
                    tr("Сохраняются путь, модель и профиль. Выбирайте доверенный проект без секретов."), classes="dim"
                )
            yield text(tr("2   Задание для OpenCode"), classes="heading")
            yield Select(
                [(name, str(i)) for i, (name, _, _) in enumerate(brief.TEMPLATES)],
                id="template",
                prompt=tr("Шаблон задания"),
            )
            yield TextArea("", id="jobtext", soft_wrap=True)
            yield Checkbox(tr("Продолжить с прошлого запуска"), id="continuejob")
            yield Checkbox(
                tr("По шагам: модель разобьёт задачу на 2–6 шагов (по замеру пока хуже: 2 из 6 против 4 из 6)"),
                id="stepwise",
            )
            yield from brief.view()
            with Collapsible(title=tr("Режим и тесты"), id="advanced"):
                yield text(tr("Как работать с копией"))
                yield Select(MODES, allow_blank=False, id="access")
                yield text(tr("Проверка после правок"), id="testcaption")
                yield Select(
                    [
                        (tr("Без тестов"), "no"),
                        ("Docker · unittest", "docker"),
                        (tr("На компьютере · unittest"), "unit"),
                        (tr("На компьютере · pytest"), "pytest"),
                        (tr("На компьютере · проверки проекта"), "project"),
                    ],
                    allow_blank=False,
                    id="checks",
                )
                yield Checkbox(
                    tr(
                        "Разрешаю запуск тестов на этом компьютере. Тесты и код пишет агент: на Windows и Linux они идут в изоляции, где система позволяет, иначе — с моими правами и доступом к сети"
                    ),
                    id="localok",
                )
                yield buttons(("taskfile", tr("Прочитать TASK.md")))
        yield from jobs.view()
        with Collapsible(title=tr("Предыдущие запуски"), id="past"):
            yield from projects.history()
    with Vertical(id="goarea"):
        yield text(tr("3   Запустите задачу"), classes="heading")
        yield text(id="planhelp")
        yield text(id="nextstep")
        with Horizontal():
            yield Button(tr("Выполнить задание"), variant="success", id="runjobs")
            yield Button(tr("Настроить модель"), id="fixmodel")
            yield Button(tr("Сменить проверку"), id="fixcheck")
            yield Button(tr("Установить Git и OpenCode"), variant="success", id="fixtools")


class Layout(jobs.Jobs, Extras):
    def init_layout(self):
        self.init_actions()
        self.operation = None
        self.tabready = True
        self.w("jobtext").show_line_numbers = False
        self.init_projects()
        self.w("projects").display = bool(self.projectdb)
        self.w("access").value = "dev"
        self.w("checks").value = "no"
        self.w("taskfile").tooltip = tr("Чтобы загрузить TASK.md, очистите редактор.")
        self.w("note").display = False
        self.w("activity").display = False
        if not self.dialog:
            self.w("messages").write(tr("Напишите сообщение. Модель загрузится при первой отправке."))
        self.w("engine").display = self.w("update").display = False
        self.w("abortupdate").display = False
        self.w("progress").display = False
        self.w("updateinfo").update(tr("Сначала проверьте версию. Скачивание начнётся только по вашей команде."))
        self.pending_apply = None
        self.init_jobs()
        self.refresh_brief()
        self.set_interval(0.6, self.hints)
        self.hints()

    def hints(self):
        if not self.is_running:
            return
        if not getattr(self, "tabready", False):
            return
        w = self.w
        self.project_hints()
        w("projects").display = bool(self.projectdb)
        mode = w("access").value
        test = w("checks").value if mode == "dev" else "no"
        local = test in work.LOCAL_TESTS
        w("localok").display = local
        w("checks").display = w("testcaption").display = mode == "dev"
        ready = False
        ahead = len(self.jobq) + (self.job is not None)
        w("runjobs").label = tr("Выполнить задание")
        if mode == "assist":
            w("runjobs").label = tr("Открыть OpenCode")
        elif mode == "read":
            w("runjobs").label = tr("Начать анализ")
        if ahead and mode != "assist":
            w("runjobs").label = tr("В очередь · впереди {ahead}", ahead=ahead)
        # Offered while the last run of this project has edits that were not applied to it.
        previous = None
        if Path(w("src").value.strip().strip(chr(34))).is_absolute():
            try:
                previous = work.last_run(Path(w("src").value.strip().strip(chr(34))))
            except OSError:
                pass
        queued_same = any(
            j.source == Path(w("src").value.strip().strip(chr(34)))
            for j in [*self.jobq, *([self.job] if self.job else [])]
        )
        w("continuejob").display = (previous is not None or queued_same) and mode != "assist"
        w("stepwise").display = mode == "dev"
        if not w("continuejob").display:
            w("continuejob").value = False
        elif queued_same:
            w("continuejob").label = tr(
                "Продолжить с результата задания этого проекта, которое идёт или стоит в очереди перед ним"
            )
        else:
            w("continuejob").label = tr(
                "Продолжить с прошлого запуска {v}.{v2} {v3}:{v4} · его правки ещё не перенесены в проект",
                v=previous.name[6:8],
                v2=previous.name[4:6],
                v3=previous.name[9:11],
                v4=previous.name[11:13],
            )
        w("taskfile").disabled = bool(w("jobtext").text.strip())
        w("localok").disabled = not local
        w("stop").display = self.s.alive()
        w("start").display = not self.s.alive()
        w("restart").display = self.s.alive()
        w("quick").display = w("web").display = self.s.alive()
        w("external").display = w("confirm").display = self.foreign is not None
        w("external").disabled = not w("confirm").value
        w("fav").disabled = w("report").disabled = not self.lab_rows
        w("othermodel").display = w("mode").value == "compare"
        w("labstop").display = self.operation == "experiment"
        w("cancel").display = self.operation in ("bench", "tune")
        w("halt").display = self.operation == "series"
        w("toolsout").disabled = not self.s.alive()
        w("toolsout").tooltip = tr("Сначала запустите сервер на вкладке «Модель».")
        w("stop").disabled = self.busy or self.jobs_active()
        w("checkmodel").disabled = self.busy or not isinstance(w("model").value, str)
        w("repo").disabled = not isinstance(w("model").value, str)
        w("save").disabled = self.busy
        w("csv").disabled = not self.grid_rows
        w("recommend").disabled = not self.grid_rows
        w("speed").display = self.query_one(TabbedContent).active in (
            "main",
            "laboratory",
            "code",
            "tests",
            "chat",
        ) or (self.query_one(TabbedContent).active == "more" and w("section").value in ("laboratory", "code", "tests"))
        try:
            sel = self.selection()
            valid = sel[0].is_file() and sel[1].is_file()
        except ValueError:
            sel = None
            valid = False
        different = self.s.alive() and (
            self.s.active != sel or self.running_args != core.PROFILES.get(sel[2] if sel else None)
        )
        w("start").disabled = w("restart").disabled = not valid or self.jobs_active()
        if not valid:
            model = tr("Проверьте путь к llama-server.exe и каталог GGUF в settings.json. Затем нажмите F6.")
        elif different:
            model = tr("Выбор изменён. На вкладке «Модель» нажмите «Применить и перезапустить».")
        else:
            model = f"{sel[1].stem}  ·  {sel[2]}"
        w("selected").update(model)
        w("restart").label = tr("Применить и перезапустить") if different else tr("Перезапустить")
        suits = hardware.suits(sel[1].stem) if valid else None
        w("planhelp").update(
            model
            + (tr("\nПодходит: {suits}. Не стоит: {suits2}.", suits=suits[0], suits2=suits[1]) if suits else "")
            + "\n"
            + {
                "dev": tr("OpenCode изменит только рабочую копию. "),
                "read": tr("Анализ копии без правок. "),
                "assist": tr("Работа в отдельном окне. "),
            }.get(mode, "")
            + {
                "docker": tr("Тесты unittest в Docker."),
                "unit": tr("Локальный unittest."),
                "pytest": tr("Локальный pytest."),
                "no": tr("Без автотестов."),
            }.get(test, "")
            + self.checks_hint(test)
        )
        reason = ""
        primary = "runjobs"
        gone = companions.missing()
        if not valid or different:
            primary = "fixmodel"
        elif gone:
            reason = self.tools_text()
            primary = "fixtools"
        elif not w("src").value.strip():
            reason = tr("Сначала выберите папку проекта.")
        elif not Path(w("src").value.strip().strip(chr(34))).is_absolute():
            reason = tr("Вставьте полный путь к папке или нажмите «Обзор…».")
        elif not w("jobtext").text.strip():
            reason = tr("Опишите задачу, выберите шаблон или загрузите TASK.md в настройках режима.")
        elif local and not w("localok").value:
            reason = tr("Подтвердите локальные тесты в настройках или выберите Docker.")
            primary = "fixcheck"
        elif test == "docker" and not shutil.which("docker"):
            primary = "fixcheck"
            reason = tr("Docker не найден. Выберите другой способ проверки.")
        elif mode == "assist" and self.interactive is not None:
            reason = tr("Окно OpenCode уже открыто. Закройте его, чтобы открыть новое.")
        else:
            ready = True
            reason = (
                tr("Задание встанет в очередь. Пока оно идёт, можно готовить следующие.")
                if ahead and mode != "assist"
                else tr("Можно запускать. Сервер запустится автоматически.")
            )
        w("nextstep").update(reason)
        w("nextstep").display = bool(reason)
        w("fixcheck").label = tr("Настроить проверку")
        for k in ("runjobs", "fixmodel", "fixcheck", "fixtools"):
            w(k).display = k == primary
        w("runjobs").disabled = self.busy or not ready
        w("wiztools").display = w("installtools").display = bool(gone)
        if gone:
            able = companions.offer()[0]
            w("wiztools").update(self.tools_text())
            w("fixtools").label = w("installtools").label = tr("Установить ") + tr(" и ").join(
                companions.NAMES[n] for n in able or gone
            )
            w("fixtools").disabled = w("installtools").disabled = self.busy or not able

    def pulse(self):
        if not self.is_running:
            return
        super().pulse()
        if self.activity:
            self.w("activity").display = True
            self.w("note").display = False

    def my_select(self, event):
        if not getattr(self, "tabready", False):
            return
        k = event.select.id
        val = event.value
        if not isinstance(val, str):
            return
        if k == "starter":
            self.w("starter").clear()
            self.run_worker(self.new_from_starter(int(val)), group="starter", exclusive=True)
        if k == "template":
            name, body, mode = brief.TEMPLATES[int(val)]
            editor = self.w("jobtext")
            editor.load_text(body if not editor.text.strip() else editor.text.rstrip() + "\n\n" + body)
            self.w("access").value = mode
            self.w("template").clear()
            self.note(
                tr("Шаблон «{name}» · замените <в угловых скобках> на свои детали", name=name)
                + (tr(" · режим «Только проанализировать»") if mode == "read" else "")
            )
        if k == "section":
            self.w("morepages").current = val
            self.w("note").display = False
        if k in ("exe", "backend"):
            self.w("engine").display = False
        if k == "model":
            self.w("update").display = False
            if not self.busy and not getattr(self, "just_updated", False):
                self.w("progress").display = False
                self.w("updateinfo").update(tr("Проверьте версию выбранного файла."))
            self.w("target").update(tr("Модель для проверки · ") + Path(val).name)
        if k == "profile" and not self.busy:
            self.load()
        self.call_after_refresh(self.hints)

    async def run_flow(self):
        """Put the task from the form into the job queue. The interactive mode opens OpenCode at once."""
        mode = self.val("access")
        test = self.val("checks") if mode == "dev" else "no"
        task = self.w("jobtext").text.strip()
        if not task:
            raise ValueError(tr("Введите задание"))
        if mode == "dev" and test in work.LOCAL_TESTS and not self.w("localok").value:
            raise ValueError(tr("Для локальных тестов нужно отметить разрешение или выбрать Docker"))
        src = self.srcpath()
        agents = self.w("brief").text
        if mode == "assist":
            return await self.open_interactive(src, task, agents)
        self.enqueue(
            jobs.Job(
                source=src,
                task=task,
                mode=mode,
                test=test,
                agents=agents,
                cont=bool(self.w("continuejob").value and self.w("continuejob").display),
                steps=bool(self.w("stepwise").value and mode == "dev"),
            )
        )
        self.w("jobtext").load_text("")
        self.w("continuejob").value = False
        self.note(
            tr("Задание в очереди · его состояние в таблице «Задания»")
            if len(self.jobq) > 1 or self.job
            else tr("Задание запущено · состояние в таблице «Задания»")
        )

    async def open_interactive(self, src, task, agents):
        if self.interactive is not None:
            raise ValueError(tr("Закройте интерактивный OpenCode"))
        if self.jobs_active():
            raise ValueError(tr("Идут задания из очереди: интерактивный OpenCode откроется после них"))
        model, ctx, url = await self.server_for_jobs()
        folder = await asyncio.to_thread(
            work.prepare, src, model, url, ctx, "assist", task, self.feedback_thread, "no", agents
        )
        jobs.write_status(folder.parent, state="interactive", source=str(src), task=task, mode="assist")
        self.interactive = subprocess.Popen(**system.terminal(work.command(True), folder, work.environment(folder)))
        self.selected_job = folder.parent.name
        self.refresh_jobs()
        self.note(
            tr("В новом окне введите «Выполни LOCALAI_JOB.md». Затем закройте OpenCode и нажмите «Посмотреть правки».")
        )

    def feedback_thread(self, msg):
        self.call_from_thread(self.note, msg)

    async def apply_action(self, key):
        w = self.w
        token = self.pending_apply
        self.pending_apply = None
        w("applyconfirm").display = False
        if key == "cancelapply":
            self.note(tr("Отмена. Исходный проект не изменён."))
            return
        if self.interactive is not None:
            raise ValueError(tr("Сначала закройте окно OpenCode."))
        undo = key == "undojob" or (key == "confirmapply" and token and token[2])
        # Undo works without the copy, which is removed a week after the edits were applied.
        root = (
            self.current.parent
            if self.current
            else work.RUNS / self.selected_job
            if undo and self.selected_job
            else None
        )
        if root is None:
            raise ValueError(tr("Выберите задание в таблице."))
        if self.job and self.job.root == root:
            raise ValueError(tr("Задание ещё выполняется."))
        if key == "undojob":
            source = await asyncio.to_thread(work.undo_patch, root, True)
            self.pending_apply = (root, work.applied_patch(root).read_bytes(), True)
            w("applywarning").update(
                tr(
                    "Вернуть файлы в {source} к состоянию до переноса?\nПравки этого задания будут убраны из проекта. В истории задания они останутся, их можно перенести снова, пока цела копия.",
                    source=source,
                )
            )
            w("confirmapply").label = tr("Отменить перенос")
            w("applyconfirm").display = True
            self.call_after_refresh(w("cancelapply").focus)
            self.note(tr("Проверка прошла. Подтвердите отмену переноса."))
            return
        if key == "applyjob":
            source, stats = await asyncio.to_thread(work.apply_patch, root, True)
            self.pending_apply = (root, (root / "changes.patch").read_bytes(), False)
            s = jobs.read_status(root)
            risk = (
                tr("Тесты этого задания не прошли: правки, вероятно, неполные или с ошибками.\n")
                if s.get("tests_passed") is False
                else tr("Задание завершилось с ошибкой или было остановлено: правки могут быть неполными.\n")
                if s.get("state") in ("failed", "stopped")
                else ""
            )
            w("applywarning").update(
                tr(
                    "{risk}Изменить файлы в {source}?\n{stats}\nПотом можно вернуть как было кнопкой «Отменить перенос…», пока вы не изменили эти файлы.",
                    risk=risk,
                    source=source,
                    stats=stats.strip(),
                )
            )
            w("confirmapply").label = tr("Перенести правки")
            w("applyconfirm").display = True
            self.call_after_refresh(w("cancelapply").focus)
            self.note(tr("Проверка прошла. Подтвердите перенос."))
            return
        if not token or token[0] != root:
            raise ValueError(tr("Запуск изменился. Повторите перенос."))
        if undo:
            if work.applied_patch(root).read_bytes() != token[1]:
                raise ValueError(tr("Запуск изменился. Повторите отмену."))
            source = await asyncio.to_thread(work.undo_patch, root)
            jobs.write_status(
                root,
                hint=tr("Перенос отменён: файлы в ") + str(source) + tr(" вернулись к прежнему виду."),
                applied=False,
            )
            self.refresh_jobs()
            self.note(tr("Перенос отменён: ") + str(source))
            return
        await asyncio.to_thread(work.changes, self.current)
        if (root / "changes.patch").read_bytes() != token[1]:
            raise ValueError(tr("Правки в копии изменились. Повторите перенос."))
        source, _ = await asyncio.to_thread(work.apply_patch, root)
        jobs.write_status(
            root, hint=tr("Правки перенесены в ") + str(source) + tr(". Следующее задание начнётся с них.")
        )
        self.refresh_jobs()
        self.note(tr("Правки перенесены в ") + str(source))

    def checks_hint(self, test):
        """The commands 'проверки проекта' would run for the chosen folder."""
        if test != "project":
            return ""
        src = Path(self.w("src").value.strip().strip(chr(34)))
        if not src.is_absolute() or not src.is_dir():
            return tr(" Проверки проекта: выберите папку.")
        try:
            checks = work.project_checks(src)
        except OSError:
            checks = []
        return (
            (tr(" Проверки проекта: ") + "; ".join(checks) + ".")
            if checks
            else tr(" В проекте не найдено проверок: задайте их разделом «Проверка» в AGENTS.md.")
        )

    async def new_from_starter(self, index):
        """A new project folder whose page already works in part, with the starter's task, ready to run with the page check."""
        import i18n

        try:
            folder, task = await asyncio.to_thread(starters.create, index, None, i18n.LANG)
        except OSError as e:
            self.note(tr("Не удалось создать проект: ") + str(e))
            return
        self.w("src").value = str(folder)
        self.w("jobtext").load_text(task)
        self.w("access").value = "dev"
        self.w("checks").value = "project"
        self.note(
            tr(
                "Создан проект {folder}. В его index.html уже работает часть задания, модель достраивает остальное. "
                "Допишите задание и поставьте галочку «Разрешаю запуск тестов»: программа откроет страницу в браузере без окна и проверит её.",
                folder=folder,
            )
        )

    async def browse_folder(self):
        path = await asyncio.to_thread(desktop.pick_folder, tr("Выберите папку проекта"), self.w("src").value.strip())
        if path:
            self.w("src").value = str(Path(path))
            projects.remember_last(Path(path))
        self.note(tr("Выбрана папка ") + path if path else tr("Выбор отменён"))

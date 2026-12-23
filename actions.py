from i18n import tr
import projects
import replace
import asyncio, json, time, os, subprocess, re
from pathlib import Path
from textual.widgets import Static, Button, Input, Select, TextArea, Checkbox, RichLog
from textual.containers import Horizontal, VerticalScroll
import work, core, updates, lab, hardware, desktop, system, preview, packages


def buttons(*rows):
    return Horizontal(*(Button(txt, id=k, variant="success" if k == "runjobs" else "default") for k, txt in rows))


class Extras:
    def init_actions(self):
        self.activity = ""
        self.started = 0
        self.lastmsg = ""
        self.projectdb = json.loads(work.PREF.read_text(encoding="utf8")) if work.PREF.exists() else {}
        self.current = next(iter(sorted(work.RUNS.glob("*/project"), reverse=True)), None)
        self.interactive = None
        self.w("projects").set_options([(k, k) for k in self.projectdb])
        self.set_interval(0.25, self.pulse)

    def pulse(self):
        if self.activity:
            secs = int(time.monotonic() - self.started)
            self.w("activity").update(
                f"{'◐◓◑◒'[int(time.monotonic() * 4) % 4]}  {self.activity} · {secs // 60:02}:{secs % 60:02}  ·  {self.lastmsg}"
            )
        if self.interactive is not None and self.interactive.poll() != None:
            self.interactive = None
            self.note(tr("Окно OpenCode закрыто · нажмите «Посмотреть правки» для проверки"))

    def feedback(self, msg):
        self.note(tr("OpenCode работает") if tr(" · журнал ") in msg else msg)
        if tr(" · журнал ") not in msg:
            self.w("jobstatus").write(msg)

    def show_projects(self, path):
        projects.remember_last(path)
        self.projectdb[str(path)] = self.prefs()
        core.save(work.PREF, self.projectdb)
        self.w("projects").set_options([(k, k) for k in self.projectdb])
        self.w("projects").value = str(path)

    def srcpath(self):
        path = Path(self.w("src").value.strip().strip('"')).expanduser()
        if not path.is_absolute() or not path.is_dir():
            raise ValueError(tr("Укажите полный путь к папке проекта"))
        return path.resolve()

    async def manage(self, key):
        if key == "remember":
            self.show_projects(self.srcpath())
            self.note(tr("Путь, сборка, модель и профиль сохранены"))
        elif key == "taskfile":
            text = (self.srcpath() / "TASK.md").read_text(encoding="utf-8-sig")
            self.w("jobtext").load_text(text)
            self.note(tr("TASK.md загружен в редактор"))
        elif key == "runs":
            work.RUNS.mkdir(exist_ok=True)
            system.open_path(work.RUNS)
        elif key == "previewjob":
            await self.show_preview()
        elif key in ("jobdir", "joblog", "diffjob"):
            if not self.current:
                raise ValueError(tr("Ещё нет запусков"))
            if key == "jobdir":
                system.open_path(self.current)
            elif key == "joblog":
                logs = list(self.current.parent.glob("*-agent.log"))
                if not logs:
                    raise ValueError(tr("Нет журнала автоматических заданий"))
                system.open_path(max(logs, key=lambda p: p.stat().st_mtime))
            else:
                self.feedback(await asyncio.to_thread(work.changes, self.current) or tr("Нет изменений"))
                if desktop.open_in_vscode(self.current):
                    self.note(tr("Копия открыта в VS Code · правки во вкладке Source Control"))
                else:
                    system.open_path(self.current.parent / "changes.patch")

    async def show_preview(self):
        """Screenshots of the selected job copy. The project's dev server runs only while they are taken."""
        if not self.current:
            raise ValueError(tr("Выберите задание в таблице."))
        root = self.current.parent
        if self.job and self.job.root == root:
            raise ValueError(tr("Задание ещё выполняется."))
        try:
            result = await asyncio.to_thread(preview.run, root, self.feedback_thread)
        finally:
            await asyncio.to_thread(packages.drop, root)
        log = self.w("jobstatus")
        self.w("jobdetails").collapsed = False
        log.clear()
        log.write(tr("Снимки: ") + ", ".join(str(p) for p in result["images"]))
        log.write(
            tr("Консоль страницы: ")
            + ("\n" + "\n".join(result["console"]) if result["console"] else tr("сообщений нет"))
        )
        system.open_path(result["images"][0])
        self.note(
            tr(
                "Предпросмотр {url} · снимков {images} · сообщений консоли {console}",
                url=result["url"],
                images=len(result["images"]),
                console=len(result["console"]),
            )
        )

    def update_event(self, text):
        self.note(text)
        self.w("updateinfo").update(text)
        m = re.match(r"([0-9.]+)%", text)
        if m:
            self.w("progress").update(total=100, progress=float(m[1]))

    async def run_update(self, key):
        w = self.w
        for k in ("checkmodel", "checkengine", "model", "exe", "profile", "backend"):
            w(k).disabled = True
        w("progress").display = w("abortupdate").display = True
        w("update").display = w("engine").display = False
        try:
            await self.transfer(key)
        except Exception:
            w("progress").display = w("update").display = w("engine").display = False
            raise
        finally:
            for k in ("checkmodel", "checkengine", "model", "exe", "profile", "backend"):
                w(k).disabled = False
            w("abortupdate").display = False

    async def transfer(self, key):
        self.w("progress").update(total=None, progress=0)
        self.update_event(tr("Запрос метаданных…"))

        def report(text):
            if self.abort.is_set():
                raise InterruptedError(tr("Загрузка отменена"))
            self.call_from_thread(self.update_event, text)

        if key == "checkmodel":
            name, snap, rel, rev, digest, size = await asyncio.to_thread(updates.model_meta, Path(self.val("model")))
            self.model_offer = (name, snap, rel, rev, digest, size)
            self.update_event(
                f"{name} · {snap.name[:9]} → {rev[:9]} · {size / 2**30:.2f} GiB · "
                + (
                    tr("обновление не требуется")
                    if snap.name == rev
                    else tr("после проверки запуска прежний GGUF будет удалён")
                )
            )
            self.w("update").label = (
                tr("Проверить SHA-256")
                if snap.name == rev
                else tr("Заменить модель · {size:.2f} GiB", size=size / 2**30)
            )
            self.w("update").display = True
        elif key == "checkengine":
            if self.hw is None:
                self.hw = await asyncio.to_thread(hardware.detect)
            backend = self.val("backend")
            if backend == "auto":
                backend = hardware.choose(self.hw)[0]
            tag, assets, binary, runtime = await asyncio.to_thread(updates.engine_meta, backend)
            self.engine_offer = (tag, assets, binary, runtime)
            exe = Path(self.w("exe").value) if isinstance(self.w("exe").value, str) else core.ROOT / "none"
            current = hardware.build_backend(exe.parent)
            # Another backend goes to its own folder: DLLs of different backends must not mix.
            self.engine_mode = "replace" if current == backend else "install"
            # Marks written before 2.7 hold only the tag of a CUDA 12 build.
            marks = {f"{tag}-{backend}"} | ({tag} if backend == "cuda-12.4" else set())
            target = core.ROOT / "versions" / f"{tag}-{backend}"
            if self.engine_mode == "replace":
                installed = replace.tag_for(exe) in marks
            else:
                installed = exe == target / system.SERVER
            self.w("engine").label = tr("Заменить сборку") if self.engine_mode == "replace" else tr("Установить сборку")
            self.w("engine").display = not installed
            size = sum(assets[k]["size"] for k in (binary, runtime) if k)
            where = (
                tr("замена в ") + str(exe.parent) if self.engine_mode == "replace" else tr("установка в ") + str(target)
            )
            self.update_event(
                f"{tag} · {hardware.BACKENDS[backend]} · {size / 2**20:.1f} MiB · "
                + (tr("уже установлено") if installed else where)
            )
        else:
            await replace.apply(self, key, report)
        if self.abort.is_set() and key.startswith("check"):
            raise InterruptedError(tr("Отменено"))
        self.w("progress").update(total=100, progress=100)
        self.w("progress").display = False

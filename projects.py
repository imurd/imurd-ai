"""Project preferences are separate from disposable job folders."""

from i18n import tr
import asyncio
import os
import json
import re
import shutil
import subprocess
from pathlib import Path
from textual.widgets import Select, Button, Static
from textual.containers import Horizontal, Vertical
import work
import core
import system


def state_path():
    return work.PREF.with_name("last-project.json")


def remember_last(path):
    core.save(state_path(), {"path": str(path) if path else ""})


def restore():
    try:
        s = json.loads(state_path().read_text(encoding="utf8")).get("path", "")
        if s and Path(s).is_absolute() and Path(s).is_dir():
            return s
    except (AttributeError, TypeError, OSError, ValueError):
        pass
    return ""


def confirmation():
    with Vertical(id="projectconfirm"):
        yield Static(id="projectwarning", markup=False)
        with Horizontal():
            yield Button(tr("Отмена"), id="cancelproject")
            yield Button(tr("Подтвердить"), id="confirmproject", variant="error")


def history():
    yield Static(tr("Запуск содержит отдельную копию, журналы и правки. Сначала сохраните нужные изменения."))
    yield Select([], id="runlist", prompt=tr("Выберите запуск"))
    with Horizontal():
        yield Button(tr("Открыть историю"), id="runs")
        yield Button(tr("Открыть запуск"), id="inspectrun")
        yield Button(tr("Удалить запуск…"), id="droprun")
    with Vertical(id="runconfirm"):
        yield Static(id="runwarning", markup=False)
        with Horizontal():
            yield Button(tr("Отмена"), id="cancelrun")
            yield Button(tr("В корзину"), id="confirmrun", variant="error")


def linked(p):
    return p.is_symlink() or getattr(p, "is_junction", lambda: False)()


def check_run(key):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{6}-[0-9]{6}", key):
        raise ValueError(tr("Неизвестный формат запуска."))
    root = work.RUNS / key
    if (
        any(linked(p) for p in (work.RUNS, root, root / "project", root / "source.txt"))
        or not (root / "project").is_dir()
    ):
        raise ValueError(tr("Нет обычной рабочей копии."))
    source = (root / "source.txt").read_text(encoding="utf8").strip()
    if not Path(source).is_absolute() or Path(source).resolve().is_relative_to(root.resolve()):
        raise ValueError(tr("Небезопасный путь исходного проекта."))
    return key, source, root.stat().st_ino, root.stat().st_mtime_ns


def recycle(root):
    if os.name != "nt":
        # The freedesktop trash, as the file manager does it.
        gio = shutil.which("gio")
        if not gio:
            raise ValueError(tr("Нет gio для перемещения в корзину. Удалите папку запуска вручную: ") + str(root))
        result = subprocess.run([gio, "trash", "--", str(root)], capture_output=True)
        if result.returncode or root.exists():
            raise ValueError(tr("Не удалось переместить запуск в корзину."))
        return
    code = """$ErrorActionPreference='Stop'
Add-Type -AssemblyName Microsoft.VisualBasic
[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteDirectory($env:LOCALAI_TRASH_PATH,'OnlyErrorDialogs','SendToRecycleBin','ThrowException')"""
    binary = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(binary), "-NoProfile", "-NonInteractive", "-Command", code],
        env=dict(os.environ, LOCALAI_TRASH_PATH=str(root)),
        capture_output=True,
    )
    if result.returncode or root.exists():
        raise ValueError(tr("Не удалось переместить запуск в корзину. Закройте файлы копии и проверьте доступ."))


class Projects:
    def reset_confirmation(self):
        self.pending_project = None
        self.w("projectconfirm").display = False
        self.w("runconfirm").display = False

    def list_runs(self):
        rows = []
        for p in sorted(work.RUNS.glob("*/source.txt"), reverse=True):
            k = p.parent.name
            try:
                _, src, *_ = check_run(k)
            except (ValueError, OSError):
                continue
            rows.append((f"{k[:4]}-{k[4:6]}-{k[6:8]}  {k[9:11]}:{k[11:13]}:{k[13:15]} · {src}", k))
        self.w("runlist").set_options(rows)
        self.w("runlist").display = bool(rows)
        for key in ("inspectrun", "droprun"):
            self.w(key).display = bool(rows)

    def init_projects(self):
        self.reset_confirmation()
        self.list_runs()
        path = restore()
        self.w("src").value = path
        if path in self.projectdb:
            self.w("projects").value = path

    def project_hints(self):
        w = self.w
        path = w("src").value.strip()
        w("forget").display = bool(path)
        w("forget").label = tr("Из списка…") if path in self.projectdb else tr("Очистить")
        w("forget").disabled = w("remember").disabled = self.busy
        w("inspectrun").disabled = w("droprun").disabled = not isinstance(w("runlist").value, str)

    async def project_action(self, key):
        w = self.w
        token = self.pending_project
        self.reset_confirmation()
        if key.startswith("cancel"):
            self.note(tr("Отменено. Изменений нет."))
            return
        if key in ("forget", "confirmproject"):
            path = w("src").value.strip()
            if not path:
                raise ValueError(tr("Проверьте выбранный проект."))
            if path in self.projectdb:
                if key == "forget":
                    self.pending_project = ("project", path)
                    w("projectwarning").update(
                        tr("Убрать из сохранённых проектов? Исходники и запуски останутся.\n") + path
                    )
                    w("projectconfirm").display = True
                    self.call_after_refresh(w("cancelproject").focus)
                    self.note(tr("Подтвердите удаление из списка."))
                    return
                if token != ("project", path):
                    raise ValueError(tr("Выбор изменился."))
                db = {k: v for k, v in self.projectdb.items() if k != path}
                core.save(work.PREF, db)
                self.projectdb = db
                w("projects").set_options([(k, k) for k in db])
            if restore() == path:
                remember_last(None)
            w("projects").clear()
            w("src").value = ""
            w("localok").value = False
            self.note(tr("Выбор очищен. Исходники и запуски сохранены."))
            return
        value = w("runlist").value
        if not isinstance(value, str):
            raise ValueError(tr("Сначала выберите запуск."))
        checked = check_run(value)
        root = work.RUNS / value
        if key == "inspectrun":
            system.open_path(root)
            return
        if self.interactive is not None:
            raise ValueError(tr("Сначала закройте интерактивный OpenCode."))
        if self.job and self.job.root == root:
            raise ValueError(tr("Этот запуск ещё выполняется."))
        for raw in [*self.projectdb, w("src").value, restore()]:
            if raw and Path(raw).resolve().is_relative_to(root.resolve()):
                raise ValueError(tr("Эта копия выбрана или сохранена как проект. Сначала уберите её из списка."))
        if key == "droprun":
            self.pending_project = checked
            w("runwarning").update(
                tr(
                    "В корзину уйдут копия, правки и журналы запуска {value}.\nИсходники останутся в {checked}",
                    value=value,
                    checked=checked[1],
                )
            )
            w("runconfirm").display = True
            self.call_after_refresh(w("cancelrun").focus)
            self.note(tr("Проверьте дату запуска и сохраните нужные правки."))
            return
        if checked != token:
            raise ValueError(tr("Выбор изменился. Повторите подтверждение."))
        await asyncio.to_thread(recycle, root)
        if self.current == root / "project":
            self.current = None
        self.refresh_jobs()
        self.list_runs()
        self.note(tr("Запуск перемещён в корзину. Исходники сохранены."))

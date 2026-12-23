"""Local disk inventory and single-file removal."""

from i18n import tr
import asyncio
import hashlib
import json
import shutil
from pathlib import Path
from collections import defaultdict
import psutil
from textual.widgets import Static, Button, Collapsible
from textual.containers import Horizontal, Vertical
import core
import updates
import share


def view():
    yield Static(id="disk", markup=False, classes="dim")
    with Collapsible(title=tr("Хранилище · по умолчанию, дубликаты и удаление"), id="storage"):
        yield Static(id="pinned", markup=False)
        yield Static(tr("Действия относятся к модели, выбранной выше."))
        with Horizontal():
            yield Button(tr("По умолчанию"), id="pin")
            yield Button(tr("Сверить с HF"), id="revisions")
            yield Button(tr("Найти дубликаты"), id="duplicates")
            yield Button(tr("Удалить…"), id="remove")
            yield Button(tr("Показать в LM Studio"), id="tolmstudio")
        yield Static(id="inventory", markup=False)
        with Vertical(id="confirmation"):
            yield Static(id="warning", markup=False)
            with Horizontal():
                yield Button(tr("Отмена"), id="keep")
                yield Button(tr("Удалить файл навсегда"), id="erase", variant="error")


def default():
    try:
        return json.loads((core.ROOT / "default.json").read_text("utf8"))
    except (ValueError, OSError):
        return {}


def startup(prefs):
    d = default()
    if d.get("model") in map(str, core.models()):
        return dict(prefs, **d)
    return prefs


def identity(path):
    s = path.stat()
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)


def summary(paths):
    sizes = {}
    disks = {}
    revisions = defaultdict(list)
    for p in paths:
        try:
            device, inode, size, _ = identity(p)
            sizes[device, inode or str(p.resolve())] = size
            if device not in disks:
                disks[device] = tr(
                    "{anchor} свободно {free:.1f} ГиБ",
                    anchor=p.resolve().anchor,
                    free=shutil.disk_usage(p.resolve().parent).free / 2**30,
                )
            snap = updates.snapshot(p)
            revisions[updates.repo(p), str(p.relative_to(snap))].append(snap)
        except (OSError, ValueError, StopIteration):
            continue
    if not disks:
        disks[0] = tr(
            "{anchor} свободно {free:.1f} ГиБ", anchor=core.ROOT.anchor, free=shutil.disk_usage(core.ROOT).free / 2**30
        )
    notes = []
    for (repo, name), snaps in revisions.items():
        if len(snaps) < 2:
            continue
        known = set()
        for s in snaps:
            try:
                known.add((s.parent.parent / "refs/main").read_text().strip())
            except OSError:
                pass
        ids = ", ".join(s.name[:9] for s in snaps)
        notes.append(f"{repo} / {name} · {ids}")
        if len(known) == 1 and any(s.name in known for s in snaps):
            others = [s.name[:9] for s in snaps if s.name not in known]
            if others:
                notes.append(tr("Отличаются от локальной refs/main · ") + ", ".join(others))
    return "   ·   ".join(
        [
            tr("Моделей {paths}  /  {sizes:.2f} ГиБ", paths=len(paths), sizes=sum(sizes.values()) / 2**30),
            *disks.values(),
        ]
    ), notes


def duplicates(paths, cancel, report):
    groups = defaultdict(list)
    for p in paths:
        groups[p.stat().st_size].append(p)
    candidates = [p for items in groups.values() if len(items) > 1 for p in items]
    total = sum(p.stat().st_size for p in candidates)
    done = 0
    hashes = defaultdict(list)
    for p in candidates:
        before = identity(p)
        h = hashlib.sha256()
        with p.open("rb") as f:
            while chunk := f.read(8 * 1024**2):
                if cancel.is_set():
                    raise InterruptedError(tr("Поиск остановлен"))
                h.update(chunk)
                done += len(chunk)
                report(f"SHA-256 · {done / max(1, total):.0%} · {p.name}")
        if before != identity(p):
            raise ValueError(tr("Файл изменился. Повторите поиск."))
        hashes[h.hexdigest()].append(p)
    return [
        tr("Одинаковое содержимое · ") + key[:10] + "\n" + "\n".join(map(str, items))
        for key, items in hashes.items()
        if len(items) > 1
    ]


def guard(app, p):
    running = app.s.active[1] if app.s.alive() else None
    return removable(p, running, app.projectdb)


def removable(p, running=None, projectdb=None):
    """Refuses (ValueError) to remove a model that is in use; returns a token that changes when the file does.
    running: the model the program's own server has loaded. projectdb: the models saved for projects (work.PREF)."""
    if projectdb is None:
        import work

        projectdb = json.loads(work.PREF.read_text(encoding="utf8")) if work.PREF.exists() else {}
    if p not in core.models():
        raise ValueError(tr("Файл отсутствует. Нажмите F6."))
    if share.owner(p):
        raise ValueError(tr("Файл принадлежит {share}. Удалите модель в этой программе.", share=share.owner(p)))
    m = core.PART.search(p.name)
    if m and m[1] != "00001":
        raise ValueError(tr("Удаление отдельной части модели отключено: удаляйте модель целиком, по первой части."))
    if running and Path(running).samefile(p):
        raise ValueError(tr("Модель работает. Сначала остановите сервер."))
    if default().get("model") == str(p):
        raise ValueError(tr("Сначала снимите выбор по умолчанию или назначьте другую модель."))
    if any(v.get("model") == str(p) for v in projectdb.values()):
        raise ValueError(tr("Модель сохранена для проекта. Сначала сохраните проект с другой моделью."))
    for proc in psutil.process_iter(["name"]):
        if (proc.info["name"] or "").lower() not in ("llama-server.exe", "llama-server", "llama-cli.exe", "llama-cli"):
            continue
        try:
            args = proc.cmdline()
            models = [args[i + 1] for i, x in enumerate(args[:-1]) if x in ("-m", "--model")]
            # A router (several models) runs each model as a child llama-server with --model: those are checked.
            if not models and {"--models-preset", "--models-dir"} & set(args):
                continue
            if not models:
                raise ValueError(tr("Неизвестная активная модель. Закройте внешний llama.cpp."))
            for m in models:
                other = Path(m)
                if not other.is_absolute():
                    other = Path(proc.cwd()) / other
                if p.samefile(other):
                    raise ValueError(tr("Файл используется внешним процессом llama.cpp."))
        except psutil.NoSuchProcess:
            continue
        except (psutil.AccessDenied, OSError):
            raise ValueError(tr("Не удалось проверить внешний llama.cpp. Закройте его.")) from None
    for parent in p.parents:
        if parent.is_symlink() or getattr(parent, "is_junction", lambda: False)():
            raise ValueError(tr("Для удаления откройте настоящий каталог без ссылок."))
    return p, identity(p), p.lstat().st_ino


class Storage:
    def close_remove(self):
        self.pending_remove = None
        self.w("confirmation").display = False

    def inventory(self, paths):
        self.close_remove()
        disk, self.revisions = summary(paths)
        self.w("disk").update(disk)
        self.w("inventory").update("\n".join(self.revisions) or tr("Других локальных ревизий тех же файлов нет."))
        self.show_default()

    def show_default(self):
        d = default()
        self.pin_choice = d
        self.pin_label()
        self.w("pinned").update(
            tr("При запуске · ")
            + (
                Path(d["model"]).name + " · " + d.get("profile", "")
                if d.get("model")
                else tr("последний сохранённый выбор")
            )
        )

    def pin_label(self):
        d = getattr(self, "pin_choice", {})
        self.w("pin").label = (
            tr("Снять выбор")
            if d.get("model") == self.w("model").value and d.get("profile") == self.w("profile").value
            else tr("По умолчанию")
        )

    async def storage_action(self, key):
        w = self.w
        if key == "keep":
            self.close_remove()
            self.note(tr("Файл сохранён"))
            return
        if key == "revisions":
            self.close_remove()
            paths = core.models()
            lines = []
            for i, path in enumerate(paths, 1):
                if self.abort.is_set():
                    raise InterruptedError(tr("Проверка остановлена"))
                self.note(f"Hugging Face · {i}/{len(paths)} · {path.name}")
                try:
                    _, snap, _, rev, _, _ = await asyncio.to_thread(updates.model_meta, path)
                    state = (
                        tr("актуальная ревизия") if snap.name == rev else tr("другая ревизия · в HF {rev}", rev=rev[:9])
                    )
                    lines.append(f"{path.name} · {snap.name[:9]} · {state}")
                except Exception as error:
                    lines.append(tr("{name} · не проверено · {error}", name=path.name, error=error))
                w("inventory").update("\n".join(lines))
            self.note(tr("Сверка завершена. Файлы не изменены."))
            return
        if key == "duplicates":
            self.close_remove()
            found = await asyncio.to_thread(
                duplicates, core.models(), self.abort, lambda m: self.call_from_thread(self.note, m)
            )
            result = tr("Групп одинаковых файлов · {found}", found=len(found))
            w("inventory").update("\n".join(self.revisions + [result] + found))
            self.note(result)
            return
        p = Path(self.val("model"))
        if key == "tolmstudio":
            self.close_remove()
            user_repo = await asyncio.to_thread(share.to_lmstudio, p, updates.repo(p))
            self.note(
                tr(
                    "Модель видна в LM Studio как {user_repo}. Это жёсткая ссылка: место на диске не занято, удаление в одной программе не трогает другую.",
                    user_repo=user_repo,
                )
            )
            return
        if key == "pin":
            self.close_remove()
            if not p.is_file():
                raise ValueError(tr("Файл не найден"))
            d = dict(model=str(p), profile=self.val("profile"))
            reset = default() == d
            core.save(core.ROOT / "default.json", {} if reset else d)
            self.show_default()
            self.note(tr("Выбор снят") if reset else tr("Выбор сохранён для следующего открытия ") + core.NAME + ".")
            return
        if key == "remove":
            self.close_remove()
            self.pending_remove = guard(self, p)
            detail = (
                tr("Файл добавлен вами: он только уйдёт из списка, на диске останется.")
                if added(p)
                else tr("Будет удалена только ссылка. Данные могут остаться на диске.")
                if p.is_symlink() or p.stat().st_nlink > 1
                else tr("Восстановление потребует повторного скачивания.")
            )
            files = erasable(p)
            what = (
                tr("этот файл")
                if len(files) == 1
                else tr("эту модель: {files} файла(ов), части и mmproj", files=len(files))
            )
            w("warning").update(
                tr(
                    "Удалить только {what} ({v:.2f} ГиБ)?\n{p}\n{detail}",
                    what=what,
                    v=sum(f.stat().st_size for f in files) / 2**30,
                    p=p,
                    detail=detail,
                )
            )
            w("confirmation").display = True
            self.call_after_refresh(w("keep").focus)
            self.note(tr("Проверьте путь и подтвердите удаление."))
            return
        token = self.pending_remove
        self.close_remove()
        if not token or token != guard(self, p):
            raise ValueError(tr("Выбор или файл изменился. Повторите подтверждение."))
        if added(p):
            # The person's own file: forget it, never delete it.
            core.CFG["models"] = [m for m in core.CFG.get("models", []) if Path(m) != p]
            core.save_settings()
            self.scan(startup(self.prefs()))
            self.note(tr("Убрано из списка, файл на месте · ") + p.name)
            return
        files = erasable(p)
        for f in files:
            f.unlink()
        self.scan(startup(self.prefs()))
        self.note(
            tr("Удалено · ")
            + p.name
            + (tr(" и ещё {files} файл(а): части модели и mmproj", files=len(files) - 1) if len(files) > 1 else "")
        )


def remove(p):
    """Removes the model p with its parts and, when no other model uses it, its projector. A file the person added
    by path is only taken off the list. Returns the bytes freed."""
    if added(p):
        core.CFG["models"] = [m for m in core.CFG.get("models", []) if Path(m) != p]
        core.save_settings()
        return 0
    files = erasable(p)
    freed = sum(f.stat().st_size for f in files)
    for f in files:
        f.unlink()
    return freed


def erasable(p):
    """Files that go with the model p: its parts, and its projector when no other model is left to use it."""
    files = core.parts(p)
    proj = core.projector(p)
    if proj:
        others = [
            q
            for q in core.models()
            if q not in files and q.parent in (proj.parent, *[c for c in proj.parent.iterdir() if c.is_dir()])
        ]
        if not others:
            files = [*files, proj]
    return files


def added(p):
    """Whether p was added by path in «Другие модели…» rather than downloaded by the program."""
    return any(Path(m) == Path(p) for m in core.CFG.get("models", []))

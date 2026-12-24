"""Removal of a model with its parts, refused while the model is in use."""

from i18n import tr
import json
import shutil
from pathlib import Path
from collections import defaultdict
import psutil
import core
import updates
import share


def default():
    try:
        return json.loads((core.ROOT / "default.json").read_text("utf8"))
    except (ValueError, OSError):
        return {}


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

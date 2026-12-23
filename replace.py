from i18n import tr
import storage

"""Install one checked update. No recursive cleanup of user directories."""
import asyncio
import contextlib
import hashlib
import json
import shutil
import tempfile
from pathlib import Path
import core
import updates
import work
import system


def tag_for(exe):
    try:
        mark = json.loads((exe.parent / ".localai-build.json").read_text("utf8"))
        if mark["sha"] == hashlib.sha256(exe.read_bytes()).hexdigest():
            return mark["tag"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return ""


@contextlib.contextmanager
def swap_build(exe, staged, tag):
    if not system.WINDOWS:
        # Linux builds carry symlinked libraries; they are always installed as a new folder in versions/.
        raise ValueError(tr("В Linux сборка обновляется установкой в versions/: выберите «Установить сборку»."))
    if exe.name.lower() != "llama-server.exe" or exe.is_symlink():
        raise ValueError(tr("Требуется обычный llama-server.exe"))
    base = exe.parent
    files = [p for p in staged.parent.iterdir() if p.suffix.lower() in (".dll", ".exe") and p.is_file()]
    mark = staged.parent / ".localai-build.json"
    mark.write_text(json.dumps(dict(tag=tag, sha=hashlib.sha256(staged.read_bytes()).hexdigest())), encoding="utf8")
    files.append(mark)
    backup = Path(tempfile.mkdtemp(prefix=".localai-rollback-", dir=base))
    placed = []
    try:
        for src in files:
            dst = base / src.name
            if dst.is_symlink() or (dst.exists() and not dst.is_file()):
                raise ValueError(tr("Нельзя заменить ") + str(dst))
            existed = dst.exists()
            if existed:
                dst.replace(backup / src.name)
            placed.append((dst, existed))
            src.replace(dst)
        yield
    except BaseException:
        for dst, existed in reversed(placed):
            if existed:
                (backup / dst.name).replace(dst)
            else:
                dst.unlink(missing_ok=True)
        backup.rmdir()
        raise
    else:
        shutil.rmtree(backup)


def stamp(path):
    s = path.lstat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns


async def install_build(app, report):
    """Install a build into versions/<tag>-<backend>. Used for a first build or a different backend."""
    tag, assets, binary, runtime = app.engine_offer
    backend = updates.backend_of(binary)
    if app.interactive is not None:
        raise ValueError(tr("Сначала закройте окно OpenCode."))
    versions = core.ROOT / "versions"
    dest = versions / f"{tag}-{backend}"
    created = not dest.exists()
    new = await asyncio.to_thread(updates.engine, versions, report, app.engine_offer)
    try:
        _, model, profile = app.selection()
    except ValueError:
        model = profile = None
    running = app.s.alive()
    previous = app.s.active
    if model is not None and model.is_file():
        if not running and core.owner():
            raise ValueError(tr("Порт занят. Проверьте владельца в настройках."))
        app.update_event(tr("Проверяю запуск новой сборки с выбранной моделью…"))
        if running:
            app.s.stop()
        try:
            app.launch((new, model, profile))
            await app.wait_ready()
            if app.abort.is_set():
                raise InterruptedError(tr("Отменено"))
        except BaseException:
            app.s.stop()
            if created:
                shutil.rmtree(dest, ignore_errors=True)
            if running and not getattr(app, "closing_app", False):
                app.launch(previous)
            raise
        if not running:
            app.s.stop()
    prefs = dict(app.prefs(), exe=str(new))
    core.save(core.STATE, prefs)
    app.scan(prefs)
    app.update_event(
        tr("Установлена сборка {tag} · {backend} · {parent}", tag=tag, backend=backend, parent=new.parent)
        + (tr(" · сервер готов") if running else "")
    )


async def apply(app, kind, report):
    if kind == "engine" and getattr(app, "engine_mode", "replace") == "install":
        return await install_build(app, report)
    exe, old, profile = previous = app.selection()
    if not old.is_file() or not exe.is_file():
        raise ValueError(tr("Выберите рабочую модель и сборку."))
    running = app.s.alive()
    if app.interactive is not None:
        raise ValueError(tr("Сначала закройте окно OpenCode."))
    if running and (app.s.active != previous or core.PROFILES[profile] != app.running_args):
        raise ValueError(tr("Сначала примените выбор на вкладке «Модель»."))
    if not running and core.owner():
        raise ValueError(tr("Порт занят. Проверьте владельца в настройках."))

    def cancelled():
        if app.abort.is_set():
            raise InterruptedError(tr("Отменено"))

    with contextlib.ExitStack() as stack:
        new = old
        swap = contextlib.nullcontext()
        created = False
        if kind == "engine":
            tag = app.engine_offer[0] + "-" + updates.backend_of(app.engine_offer[2])
            stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=exe.parent, prefix=".localai-stage-")))
            staged = await asyncio.to_thread(updates.engine, stage, report, app.engine_offer)
            swap = swap_build(exe, staged, tag)
        else:
            name, snap, rel, rev, digest, size = app.model_offer
            if old != snap / rel or updates.repo(old) != name:
                raise ValueError(tr("Модель изменилась. Повторите проверку."))
            if snap.name == rev:
                await asyncio.to_thread(updates.verify_file, old, digest, size, report)
                app.update_event(tr("SHA-256 совпадает. Файл не изменён. Перезапуск не нужен."))
                return
            before = stamp(old)
            dest = core.ROOT / "models" / ("models--" + name.replace("/", "--")) / "snapshots" / rev / rel
            # Compare link by link: resolve() also expands 8.3 short names, which are not links.
            if any(p.is_symlink() or p.is_junction() for p in (dest, *dest.parents) if p.exists() or p.is_symlink()):
                raise ValueError(tr("В каталоге назначения обнаружена ссылка."))
            created = not dest.exists()
            new = await asyncio.to_thread(updates.model, core.ROOT / "models", old, report, app.model_offer)
        pinned = storage.default()
        selected = (exe, new, profile)
        stopped = False
        committed = False
        try:
            cancelled()
            if app.selection() != previous:
                raise ValueError(tr("Выбор изменился. Повторите проверку."))
            app.update_event(tr("Проверяю запуск и ответ API…"))
            if running:
                app.s.stop()
            stopped = True
            with swap:
                try:
                    app.launch(selected)
                    await app.wait_ready()
                    data = await asyncio.to_thread(core.api, "/v1/models", None, 10)
                    if not app.s.alive() or not any(
                        m.get("id") in {str(new), new.as_posix(), new.name, new.stem} for m in data.get("data", [])
                    ):
                        raise ValueError(tr("Сервер не подтвердил загрузку."))
                    cancelled()
                    if not running:
                        app.s.stop()
                    prefs = dict(exe=str(exe), model=str(new), profile=profile)
                    if new != old:
                        if stamp(old) != before or old.samefile(new):
                            raise ValueError(tr("Исходный файл изменился."))
                        saved = {
                            k: dict(v, model=str(new)) if v.get("model") == str(old) else v
                            for k, v in app.projectdb.items()
                        }
                        if saved != app.projectdb:
                            core.save(work.PREF, saved)
                        core.save(core.STATE, prefs)
                        if pinned.get("model") == str(old):
                            core.save(core.ROOT / "default.json", dict(pinned, model=str(new)))
                        old.unlink()
                        app.projectdb = saved
                    committed = True
                except BaseException:
                    app.s.stop()
                    raise
        except BaseException as error:
            if committed:
                raise RuntimeError(tr("Версия установлена. Проверьте резервную папку в ") + str(exe.parent)) from error
            if stopped and new != old:
                if pinned.get("model") == str(old):
                    core.save(core.ROOT / "default.json", pinned)
                core.save(core.STATE, dict(exe=str(exe), model=str(old), profile=profile))
                if work.PREF.exists():
                    core.save(work.PREF, app.projectdb)
            if created and new != old:
                new.unlink(missing_ok=True)
            if stopped and running and not getattr(app, "closing_app", False):
                app.launch(previous)
                if not app.abort.is_set():
                    await app.wait_ready()
            raise
        app.just_updated = True
        app.scan(prefs)
        app.set_timer(0.5, lambda: setattr(app, "just_updated", False))
        app.update_event(
            (tr("Модель заменена · ") + rev[:9] if new != old else tr("Сборка заменена · ") + tag)
            + (tr(" · сервер готов") if running else tr(" · проверка прошла, сервер остановлен"))
        )

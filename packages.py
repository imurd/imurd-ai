"""A job's own copy of the source's node_modules. Checks and the preview run code the agent wrote: through a link it
could change the packages of the real project. The copy is made once per job, waits next to the job's folder, where the
agent does not see it, and is inside the folder only while the program runs npm."""

from i18n import tr
import os, shutil, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

NAME = "node_modules"
SPARE = 2**30


def long(path):
    """Nested packages pass the 260 characters of Windows; this form has no such limit."""
    path = os.path.abspath(path)
    return "\\\\?\\" + path if os.name == "nt" and not path.startswith("\\\\") else path


def is_link(path):
    return os.path.islink(path) or getattr(os.path, "isjunction", lambda _: False)(path)


def target_of(path):
    real = os.path.realpath(path)
    return real[4:] if real.startswith("\\\\?\\") and real[4:5] != "U" else real


def scan(source, target):
    """Folders, files and links of the packages. Links inside the project (pnpm, workspaces) lead to the same place of
    the copy: links are made for target, the folder where the packages are used."""
    project = target_of(source.parent)
    folders = []
    files = []
    links = []
    size = 0
    stack = [""]
    while stack:
        rel = stack.pop()
        folders.append(rel)
        with os.scandir(long(source / rel)) as entries:
            for e in entries:
                name = os.path.join(rel, e.name)
                if is_link(e.path):
                    real = target_of(e.path)
                    try:
                        inside = os.path.commonpath(
                            [os.path.normcase(real), os.path.normcase(project)]
                        ) == os.path.normcase(project)
                    except ValueError:
                        inside = False
                    if not os.path.exists(real):
                        continue
                    if os.path.isfile(real):
                        files.append((real, name)) if os.name == "nt" or not inside else links.append(
                            (name, os.path.join(target.parent, os.path.relpath(real, project)))
                        )
                    elif inside:
                        links.append((name, os.path.join(target.parent, os.path.relpath(real, project))))
                    else:
                        raise ValueError(
                            tr("Пакет ")
                            + name
                            + tr(" лежит вне проекта: ")
                            + real
                            + tr(". Программа не подключает такие папки: код агента мог бы их изменить.")
                        )
                elif e.is_dir(follow_symlinks=False):
                    stack.append(name)
                else:
                    files.append((e.path, name))
                    size += e.stat(follow_symlinks=False).st_size
    return folders, files, links, size


def copy(source, store, target, report, abort=None):
    report(tr("Копирую пакеты проекта для проверок…"))
    folders, files, links, size = scan(source, target)
    free = shutil.disk_usage(store.parent).free
    if free < size + SPARE:
        raise ValueError(
            tr(
                "Для копии пакетов нужно {size:.1f} ГиБ и запас 1 ГиБ, на диске свободно {free:.1f} ГиБ.",
                size=size / 2**30,
                free=free / 2**30,
            )
        )
    # An unfinished copy has another name: a later attempt never takes it for a whole one.
    part = store.with_name(store.name + ".part")
    remove(part)
    for rel in folders:
        os.makedirs(long(part / rel), exist_ok=True)

    def one(item):
        if abort is not None and abort.is_set():
            return
        shutil.copy2(item[0] if item[0].startswith("\\\\") else long(item[0]), long(part / item[1]))

    try:
        with ThreadPoolExecutor(8) as pool:
            for n, _ in enumerate(pool.map(one, files), 1):
                if n % 2000 == 0:
                    report(tr("Копирую пакеты проекта · {n} из {files} файлов", n=n, files=len(files)))
        if abort is not None and abort.is_set():
            raise InterruptedError(tr("Остановлено"))
        # Windows makes a link only to a folder that exists, so the copy goes to its place first.
        move(part, target)
        for name, to in links:
            if not os.path.exists(to):
                continue
            if os.name == "nt":
                import _winapi

                _winapi.CreateJunction(to, str(target / name))
            else:
                os.symlink(to, target / name)
    except BaseException:
        remove(part)
        remove(target)
        raise


def remove(path):
    """Deletes a copy. Links in it are removed as links, what they lead to stays."""
    if is_link(path):
        os.rmdir(path) if os.name == "nt" else os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(long(path), onexc=lambda f, p, e: (os.chmod(p, 0o666), f(p)))


def attach(source, folder, root, report, abort=None):
    """Puts the copy into the job's folder; None when the source has no packages or the folder has its own."""
    source = source / NAME
    target = folder / NAME
    store = root / NAME
    if not source.is_dir() or os.path.lexists(target):
        return None
    if store.is_dir():
        move(store, target)
    else:
        copy(source, store, target, report, abort)
    return target


def detach(target):
    if target is not None and target.is_dir():
        move(target, target.parent.parent / NAME)


def drop(root):
    """The job is over: hundreds of megabytes are not kept. What is still in use is removed at the next start."""
    try:
        remove(root / NAME)
    except OSError:
        pass


def move(a, b):
    # A process of the check that is still closing keeps its files open for a moment.
    for left in range(20, -1, -1):
        try:
            return os.rename(a, b)
        except PermissionError:
            if not left:
                raise ValueError(tr("Папка пакетов занята другой программой: ") + str(a))
            time.sleep(0.25)

"""Checks run code the agent wrote. Here it runs without network and without the user's files: on Windows in an
AppContainer (the sandbox of Store apps, no administrator rights needed), on Linux in its own user, network and mount
namespaces with the home folder hidden. The copy of the project, the job's temporary folder and the tools the check
needs stay reachable; elsewhere the code gets "access denied". macOS: not isolated yet.
A folder gets access for the time of the job (grant/release); release also cleans up after a crash (prune)."""

from i18n import tr
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

NAME = "imurd.checks"
GRANTS = "sandbox-grants.json"
WINDOWS = os.name == "nt"


class Unavailable(Exception):
    pass


def _win():
    import ctypes
    import ctypes.wintypes as W

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    ue = ctypes.WinDLL("userenv")
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    ue.CreateAppContainerProfile.argtypes = [
        W.LPCWSTR,
        W.LPCWSTR,
        W.LPCWSTR,
        ctypes.c_void_p,
        W.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    ue.DeriveAppContainerSidFromAppContainerName.argtypes = [W.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p, ctypes.POINTER(W.LPWSTR)]
    k.InitializeProcThreadAttributeList.argtypes = [ctypes.c_void_p, W.DWORD, W.DWORD, ctypes.POINTER(ctypes.c_size_t)]
    k.UpdateProcThreadAttribute.argtypes = [
        ctypes.c_void_p,
        W.DWORD,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    k.CreateProcessW.argtypes = [
        W.LPCWSTR,
        W.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        W.BOOL,
        W.DWORD,
        ctypes.c_void_p,
        W.LPCWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    k.CreateJobObjectW.restype = W.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, W.LPCWSTR]
    k.SetInformationJobObject.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD]
    k.AssignProcessToJobObject.argtypes = [W.HANDLE, W.HANDLE]
    k.TerminateJobObject.argtypes = [W.HANDLE, W.UINT]
    k.ResumeThread.argtypes = [W.HANDLE]
    k.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
    k.GetExitCodeProcess.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD)]
    k.CloseHandle.argtypes = [W.HANDLE]
    return ctypes, W, k, ue, adv


_sid = None


def sid():
    """String SID of the program's AppContainer; the profile is made once and kept."""
    global _sid
    if _sid:
        return _sid
    ctypes, W, k, ue, adv = _win()
    p = ctypes.c_void_p()
    hr = ue.CreateAppContainerProfile(
        NAME,
        "imurd AI checks",
        "Project checks of imurd AI without network and personal files",
        None,
        0,
        ctypes.byref(p),
    )
    if hr:
        hr = ue.DeriveAppContainerSidFromAppContainerName(NAME, ctypes.byref(p))
        if hr:
            raise Unavailable(tr("AppContainer недоступен (код {hr:#x})", hr=hr & 0xFFFFFFFF))
    text = W.LPWSTR()
    if not adv.ConvertSidToStringSidW(p, ctypes.byref(text)):
        raise Unavailable(tr("Не удалось получить SID контейнера"))
    _sid = text.value
    return _sid


def available():
    if WINDOWS:
        try:
            return bool(sid())
        except (Unavailable, OSError, AttributeError):
            return False
    if sys.platform.startswith("linux"):
        try:
            return (
                subprocess.run(
                    ["unshare", "--map-root-user", "--net", "--mount", "true"], capture_output=True, timeout=20
                ).returncode
                == 0
            )
        except (OSError, subprocess.SubprocessError):
            return False
    return False


_seen = {}


def readable(path):
    """Whether the container can read path. Program Files usually allows it, but an installer may set its own rights
    (Node.js does): so it is asked from inside the container, once per folder."""
    path = os.path.normcase(os.path.abspath(path))
    if not WINDOWS:
        return True
    if path not in _seen:
        if True:
            # Reading a file: dir needs the right to list the folder and is refused even where programs run.
            inside = (
                next((str(p) for p in sorted(Path(path).iterdir()) if p.is_file()), None)
                if os.path.isdir(path)
                else path
            )
            if inside is None:
                return False
            probe = _start_windows(
                f'copy /b "{inside}" NUL', os.environ.get("SystemRoot", "C:\\Windows"), None, dict(os.environ)
            )
            deadline = time.monotonic() + 20
            while probe.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            probe.kill()
            _seen[path] = probe.returncode == 0
    return _seen[path]


def mirror(path):
    """A copy of a tool folder the container may not read and the user may not open to it (Program Files): made once
    in the program's folder, where the program sets the rights itself. A new version of the tool gets a new copy."""
    import core
    import hashlib

    path = Path(path)
    stamp = max((p.stat().st_mtime_ns for p in path.iterdir() if p.is_file()), default=0)
    base = core.ROOT / "companions" / "mirrors"
    target = base / f"{path.name}-{hashlib.sha256(f'{path}|{stamp}'.encode()).hexdigest()[:12]}"
    if not target.is_dir():
        base.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        shutil.rmtree(part, ignore_errors=True)
        shutil.copytree(path, part, symlinks=False, ignore_dangling_symlinks=True)
        part.rename(target)
        # Copies of older versions of the same folder are left over: each is the size of the tool (Node.js ~100 MB).
        # A copy names its folder in a file beside it; copies of other folders with the same name stay.
        for old in base.glob(path.name + "-*.source"):
            stale = old.with_suffix("")
            if stale != target and old.read_text(encoding="utf8") == str(path) and not stale.is_symlink():
                shutil.rmtree(stale, ignore_errors=True)
                if not stale.exists():
                    old.unlink(missing_ok=True)
        target.with_name(target.name + ".source").write_text(str(path), encoding="utf8")
    if not readable(base):
        _icacls(base, "/grant", f"*{sid()}:(OI)(CI)RX")
    return target


def _icacls(path, *args):
    # Without /C: with it icacls reports success when access is denied.
    r = subprocess.run(["icacls", str(path), *args, "/Q"], capture_output=True, timeout=600)
    if r.returncode:
        raise Unavailable("icacls: " + (r.stdout + r.stderr).decode(errors="replace").strip()[-300:])


def grant(root, paths, write=()):
    """Access for the job in root: read and run for paths, change for write. Recorded so that release() finds them.
    Returns {folder: copy} for tool folders that could not be opened and were copied (mirror)."""
    record = root / GRANTS
    done = json.loads(record.read_text(encoding="utf8")) if record.exists() else []
    # A folder copied once in this job is copied for every later command of it too.
    copies = {e[0]: e[2] for e in done if len(e) > 2 and os.path.isdir(e[2])}
    for path, rights in [*((p, "RX") for p in paths), *((p, "M") for p in write)]:
        path = str(Path(path))
        if not os.path.exists(path) or any(e[:2] == [path, rights] for e in done):
            continue
        if WINDOWS:
            if rights == "RX" and readable(path):
                continue
            # The record comes first: a crash between the two still leaves a trace for release().
            done.append([path, rights])
            record.write_text(json.dumps(done), encoding="utf8")
            try:
                _icacls(path, "/grant", f"*{sid()}:" + ("(OI)(CI)" if os.path.isdir(path) else "") + rights)
            except Unavailable:
                if rights != "RX" or not os.path.isdir(path):
                    raise
                copies[path] = str(mirror(path))
                done[-1].append(copies[path])
                record.write_text(json.dumps(done), encoding="utf8")
        else:
            done.append([path, rights])
            record.write_text(json.dumps(done), encoding="utf8")
    return copies


def forget(root, path):
    """Drops the record of a folder the job deleted: its rights went with it, and a new folder of the same name would
    otherwise be taken for granted (the probe makes and deletes one each time)."""
    record = root / GRANTS
    if record.exists():
        done = json.loads(record.read_text(encoding="utf8"))
        record.write_text(json.dumps([e for e in done if e[0] != str(Path(path))]), encoding="utf8")


def release(root):
    """Takes the access of the job back. Errors are ignored: a folder may be gone already."""
    record = root / GRANTS
    if not record.exists():
        return
    if WINDOWS:
        try:
            who = sid()
        except Unavailable:
            return
        for path, *_ in json.loads(record.read_text(encoding="utf8")):
            if os.path.exists(path):
                try:
                    _icacls(path, "/remove:g", f"*{who}")
                except (Unavailable, OSError, subprocess.SubprocessError):
                    pass
    record.unlink(missing_ok=True)


def home(root):
    """Temporary folder and home of the checks: caches and settings of the tools go there, not to the user's."""
    path = root / "sandbox-home"
    # Windows points TEMP of an AppContainer to this folder under LOCALAPPDATA, whatever the environment says.
    for sub in ("tmp", "AppData/Roaming", "AppData/Local/Packages/" + NAME + "/AC/Temp", ".cache"):
        (path / sub).mkdir(parents=True, exist_ok=True)
    return path


# Python 3.12.4 and later make a folder with mode 0o700 (tempfile.mkdtemp, TemporaryDirectory) with rights for the
# owner, SYSTEM and administrators only, inherited by nothing: the container that made it may not write in it, and
# every test with a temporary folder fails whatever the agent changes. Mode is otherwise ignored on Windows, so the
# folder is made with the rights of its parent. A sitecustomize of the project's own is loaded after this one; when
# there is none, this one stays in sys.modules, where the import machinery expects it.
SITE = """import os,sys
_mkdir=os.mkdir
def mkdir(path,mode=0o777,*,dir_fd=None):
    return _mkdir(path,0o777 if mode==0o700 else mode,dir_fd=dir_fd)
os.mkdir=mkdir
here=os.path.dirname(os.path.abspath(__file__))
sys.path[:]=[p for p in sys.path if os.path.normcase(os.path.abspath(p or '.'))!=os.path.normcase(here)]
ours=sys.modules.pop('sitecustomize')
try:import sitecustomize
except ImportError:sys.modules['sitecustomize']=ours
"""


def environment(env, root):
    h = home(root)
    env = dict(env)
    temp = h / "AppData" / "Local" / "Packages" / NAME / "AC" / "Temp" if WINDOWS else h / "tmp"
    for key in ("TEMP", "TMP", "TMPDIR"):
        env[key] = str(temp)
    if WINDOWS:
        site = h / "python"
        site.mkdir(exist_ok=True)
        (site / "sitecustomize.py").write_text(SITE, encoding="utf8")
        env["PYTHONPATH"] = os.pathsep.join([str(site), *([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])])
    env.update(
        HOME=str(h),
        USERPROFILE=str(h),
        APPDATA=str(h / "AppData" / "Roaming"),
        LOCALAPPDATA=str(h / "AppData" / "Local"),
        XDG_CACHE_HOME=str(h / ".cache"),
        npm_config_cache=str(h / ".cache" / "npm"),
        PIP_NO_INDEX="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
    )
    if WINDOWS and node_version(env) >= NODE_MIN:
        env["NODE_OPTIONS"] = " ".join([*NODE_FLAGS, *([env["NODE_OPTIONS"]] if env.get("NODE_OPTIONS") else [])])
    return env


NODE = ("node", "npm", "npx", "pnpm", "yarn", "bun", "deno", "corepack")
# Node resolves the real path of every module from the drive root, and an AppContainer may not read C:\ (EPERM on
# lstat 'C:\'). With these flags it keeps the paths it was given; node --test runs its files in its own process
# instead of one child per file, which hung in the container. --test-isolation came in Node 22.8.
NODE_FLAGS = ("--preserve-symlinks", "--preserve-symlinks-main", "--test-isolation=none")
NODE_MIN = (22, 8)
_node = {}


def node_version(env=None):
    """(major, minor) of node in PATH, (0, 0) without one."""
    found = shutil.which("node", path=(env or os.environ).get("PATH"))
    if found not in _node:
        try:
            text = subprocess.run([found, "--version"], capture_output=True, text=True, timeout=10).stdout
            _node[found] = tuple(int(x) for x in text.strip().lstrip("v").split(".")[:2])
        except (TypeError, OSError, ValueError, subprocess.SubprocessError):
            _node[found] = (0, 0)
    return _node[found]


def suits(command, folder=None):
    r"""Whether this check can run isolated here. On Windows, Node 22.8 and later runs isolated with NODE_FLAGS: node
    itself, and npm scripts of package.json in folder that only run node (node --test). Jest, Vite, esbuild and other
    runners resolve real paths themselves and stop at C:\: such checks run as before, and the job says so."""
    if not WINDOWS:
        return True
    words = _argv(command if isinstance(command, str) else subprocess.list2cmdline(command))
    stems = [Path(w).stem.lower() for w in words]
    if not any(s in NODE for s in stems[:1]):
        return True
    if node_version() < NODE_MIN or not stems:
        return False
    if stems[0] == "node":
        return not any(s in NODE for s in stems[1:])
    return stems[0] == "npm" and node_script(words[1:], folder)


def node_script(args, folder):
    """Whether npm test, npm run NAME or npm run-script NAME runs a script of folder/package.json that is one node
    command and nothing else."""
    name = (
        "test"
        if args[:1] in (["test"], ["t"])
        else args[1]
        if args[:1] in (["run"], ["run-script"]) and len(args) > 1
        else None
    )
    if not name or folder is None:
        return False
    try:
        script = json.loads((Path(folder) / "package.json").read_text(encoding="utf8"))["scripts"][name]
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if not isinstance(script, str) or any(c in script for c in "&|;<>`$"):
        return False
    stems = [Path(w).stem.lower() for w in _argv(script)]
    return stems[:1] == ["node"] and not any(s in NODE for s in stems[1:])


def tools(command, env):
    """Folders a check command needs besides the copy: the program it starts and, for a virtual environment, the
    Python it was made from. Commands of a shell line are not resolved one by one; the shell itself is readable."""
    first = command[0] if isinstance(command, list) else command
    out = []
    # A shell line (sh -c on Linux and macOS) names its program inside the line.
    shell = isinstance(command, list) and command[:2] == ["sh", "-c"] and len(command) > 2
    for word in _words(command[2]) if shell else [first] if isinstance(command, list) else _words(first):
        found = shutil.which(word, path=env.get("PATH")) if not os.path.isabs(word) else word
        if not found or not os.path.exists(found):
            continue
        folder = Path(found).resolve().parent
        out.append(folder)
        if not WINDOWS:
            # A tool unpacked in the home folder (node, npm in ~/node/bin) needs its whole folder: npm is a link
            # into ../lib. The unresolved folder is kept too, since PATH names it.
            for f in (Path(found).parent, folder):
                if f.name == "bin":
                    out.append(f.parent)
                out.append(f)
        # A virtual environment: Scripts or bin, its packages next to it and the Python it was made from.
        venv = folder.parent
        cfg = venv / "pyvenv.cfg"
        if cfg.exists():
            out.append(venv)
            for line in cfg.read_text(encoding="utf8", errors="replace").splitlines():
                key, _, value = line.partition("=")
                if key.strip() == "home" and value.strip():
                    out.append(Path(value.strip()))
        # npm, pnpm and yarn installed for the user keep their code next to the command.
        if (folder / "node_modules").is_dir():
            out.append(folder)
    return list(dict.fromkeys(out))


def _words(line):
    """The program of a command line: its first word, past cmd.exe /d /s /c."""
    return _argv(line)[:1]


def _argv(line):
    import shlex

    try:
        words = shlex.split(line, posix=not WINDOWS)
    except ValueError:
        return []
    if WINDOWS and words[:4] == ["cmd.exe", "/d", "/s", "/c"]:
        words = shlex.split(words[4].strip('"'), posix=False) if len(words) > 4 else []
    return [w.strip('"') for w in words]


def start(command, cwd, log, env, root, folder):
    """Starts command isolated; its output goes to log. Returns an object with poll(), kill() and returncode."""
    log.write_bytes(b"")
    copies = grant(root, tools(command, env), [folder, home(root), log])
    env = environment(env, root)
    if copies:
        # The copies come first in PATH and replace the folders in the command line.
        norm = {os.path.normcase(a): b for a, b in copies.items()}
        parts = [p for p in env.get("PATH", "").split(os.pathsep) if os.path.normcase(p.rstrip("\\")) not in norm]
        env["PATH"] = os.pathsep.join([*copies.values(), *parts])
        if isinstance(command, list):
            command = [
                next(
                    (
                        b + c[len(a) :]
                        for a, b in copies.items()
                        if os.path.normcase(c).startswith(os.path.normcase(a) + os.sep)
                    ),
                    c,
                )
                for c in command
            ]
    return _start_windows(command, cwd, log, env) if WINDOWS else _start_linux(command, cwd, log, env, folder, root)


class _Process:
    returncode = None

    def __init__(self, handle, job, pid):
        self.handle = handle
        self.job = job
        self.pid = pid

    def poll(self):
        ctypes, W, k, _, _ = _win()
        if self.returncode is None and k.WaitForSingleObject(self.handle, 0) == 0:
            code = W.DWORD()
            k.GetExitCodeProcess(self.handle, ctypes.byref(code))
            self.returncode = code.value
            # What the check left running must not outlive it.
            k.TerminateJobObject(self.job, 1)
            k.CloseHandle(self.job)
            k.CloseHandle(self.handle)
        return self.returncode

    def kill(self):
        if self.returncode is None:
            _, _, k, _, _ = _win()
            k.TerminateJobObject(self.job, 1)
            deadline = time.monotonic() + 5
            while self.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)


def _start_windows(command, cwd, log, env):
    ctypes, W, k, _, _ = _win()
    import children

    line = command if isinstance(command, str) else subprocess.list2cmdline(command)
    # cmd writes the output: the container may write the log, and no handle of this program reaches it.
    line = f'cmd.exe /d /s /c "{line} > "{log}" 2>&1 < NUL"' if log else f'cmd.exe /d /s /c "{line} > NUL 2>&1 < NUL"'

    class SC(ctypes.Structure):
        _fields_ = [("sid", ctypes.c_void_p), ("caps", ctypes.c_void_p), ("count", W.DWORD), ("reserved", W.DWORD)]

    class SI(ctypes.Structure):
        _fields_ = [
            ("cb", W.DWORD),
            ("r", W.LPWSTR),
            ("d", W.LPWSTR),
            ("t", W.LPWSTR),
            ("x", W.DWORD * 7),
            ("f", W.DWORD),
            ("w", W.WORD),
            ("c", W.WORD),
            ("p", ctypes.c_void_p),
            ("i", W.HANDLE),
            ("o", W.HANDLE),
            ("e", W.HANDLE),
        ]

    class SIX(ctypes.Structure):
        _fields_ = [("si", SI), ("attrs", ctypes.c_void_p)]

    class PI(ctypes.Structure):
        _fields_ = [("process", W.HANDLE), ("thread", W.HANDLE), ("pid", W.DWORD), ("tid", W.DWORD)]

    p = ctypes.c_void_p()
    _, _, _, ue, _ = _win()
    if ue.DeriveAppContainerSidFromAppContainerName(NAME, ctypes.byref(p)):
        raise Unavailable(tr("Нет контейнера ") + NAME)
    size = ctypes.c_size_t()
    k.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
    attrs = ctypes.create_string_buffer(size.value)
    if not k.InitializeProcThreadAttributeList(attrs, 1, 0, ctypes.byref(size)):
        raise Unavailable("InitializeProcThreadAttributeList")
    caps = SC(p.value, None, 0, 0)
    if not k.UpdateProcThreadAttribute(attrs, 0, 0x00020009, ctypes.byref(caps), ctypes.sizeof(caps), None, None):
        raise Unavailable(f"UpdateProcThreadAttribute {ctypes.get_last_error()}")
    six = SIX()
    six.si.cb = ctypes.sizeof(SIX)
    six.attrs = ctypes.cast(attrs, ctypes.c_void_p)
    block = ctypes.create_unicode_buffer("".join(f"{a}={b}\0" for a, b in sorted(env.items())) + "\0")
    info = PI()
    # Suspended until it is in the job: a child it starts at once must not escape.
    flags = 0x00080000 | 0x08000000 | 0x00000400 | 0x00000004
    if not k.CreateProcessW(
        None,
        ctypes.create_unicode_buffer(line),
        None,
        None,
        False,
        flags,
        block,
        str(cwd),
        ctypes.byref(six),
        ctypes.byref(info),
    ):
        raise Unavailable(tr("CreateProcess в контейнере: ошибка {ctypes}", ctypes=ctypes.get_last_error()))
    job = k.CreateJobObjectW(None, None)
    limits = children.Extended()
    limits.BasicLimitInformation.LimitFlags = children.KILL_ON_JOB_CLOSE
    k.SetInformationJobObject(job, children.EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits))
    if not k.AssignProcessToJobObject(job, info.process):
        k.TerminateProcess(info.process, 1) if hasattr(k, "TerminateProcess") else None
        raise Unavailable(tr("Процесс проверки не помещается в объект задания"))
    k.ResumeThread(info.thread)
    k.CloseHandle(info.thread)
    return _Process(info.process, job, info.pid)


LINUX_SCRIPT = r"""
set -e
# Outside every kept folder: a folder kept later would cover it.
keep=$(mktemp -d -p /tmp imurd-sandbox.XXXXXX)
n=0
for dir in "$@"; do mkdir -p "$keep/$n"; mount --rbind "$dir" "$keep/$n"; n=$((n+1)); done
for top in /home /root /run/user /mnt /media; do [ -d "$top" ] && mount -t tmpfs -o mode=755 none "$top" || true; done
n=0
for dir in "$@"; do mkdir -p "$dir"; mount --rbind "$keep/$n" "$dir"; n=$((n+1)); done
ip link set lo up 2>/dev/null || true
cd "$IMURD_CWD"
exec "$IMURD_SHELL" -c "$IMURD_LINE" > "$IMURD_LOG" 2>&1 < /dev/null
"""


def _start_linux(command, cwd, log, env, folder, root):
    import shlex
    import children

    line = command if isinstance(command, str) else shlex.join(command)
    if isinstance(command, list) and command[:2] == ["sh", "-c"]:
        line = command[2]
    # Parents first: a folder inside one kept later would be covered by it.
    keep = [
        str(log.parent),
        str(folder),
        str(home(root)),
        *[str(p) for p in tools(command, env) if str(p).startswith(("/home", "/root", "/mnt", "/media", "/run/user"))],
    ]
    env = dict(env, IMURD_CWD=str(cwd), IMURD_LOG=str(log), IMURD_LINE=line, IMURD_SHELL="/bin/sh")
    proc = subprocess.Popen(
        [
            "unshare",
            "--map-root-user",
            "--net",
            "--mount",
            "--pid",
            "--fork",
            "--kill-child",
            "sh",
            "-c",
            LINUX_SCRIPT,
            "sandbox",
            *dict.fromkeys(keep),
        ],
        cwd="/",
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        **children.options(),
    )
    return proc

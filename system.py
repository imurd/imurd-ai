"""What differs between Windows and Linux: names of executables, the layout of a virtual environment, opening a file
or folder with the desktop's program, and the llama.cpp release assets of this platform."""

from i18n import tr
import os
import shutil
import subprocess
import sys
from pathlib import Path

WINDOWS = os.name == "nt"
# macOS: Apple Silicon only, llama.cpp publishes no Intel Mac build.
MAC = sys.platform == "darwin"
EXE = ".exe" if WINDOWS else ""
SERVER = "llama-server" + EXE
# Release asset names: llama-<tag>-bin-<PLATFORM>-<backend>-x64.zip on Windows, .tar.gz on Linux.
PLATFORM = "win" if WINDOWS else "macos" if MAC else "ubuntu"
ARCHIVE = ".zip" if WINDOWS else ".tar.gz"
# CUDA builds published for each platform, newest first, with the lowest driver CUDA version they need.
CUDA = (
    [("cuda-13.5", (13, 0)), ("cuda-12.4", (12, 4))]
    if WINDOWS
    else []
    if MAC
    else [("cuda-13.5", (13, 0)), ("cuda-12.8", (12, 8))]
)


def venv_python(folder):
    """Interpreter of a virtual environment folder (.venv, venv, env)."""
    return folder / ("Scripts/python.exe" if WINDOWS else "bin/python")


def venv_tool(python, name):
    """A console script installed next to an interpreter of a virtual environment, e.g. ruff."""
    return Path(python).parent / (name + EXE)


def open_path(path):
    """Opens a file or folder with the program the desktop associates with it."""
    if WINDOWS:
        os.startfile(str(path))
        return
    if MAC:
        subprocess.Popen(
            ["open", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return
    opener = shutil.which("xdg-open") or shutil.which("gio")
    if not opener:
        raise ValueError(tr("Не найден xdg-open: откройте вручную ") + str(path))
    args = [opener, str(path)] if opener.endswith("xdg-open") else [opener, "open", str(path)]
    subprocess.Popen(
        args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
    )


def terminal(args, cwd, env):
    """Popen arguments that show args in a new terminal window, in cwd with env. Windows opens a console by itself."""
    if WINDOWS:
        return dict(args=args, cwd=cwd, env=env, creationflags=subprocess.CREATE_NEW_CONSOLE)
    if MAC:
        # Terminal.app starts a script file in its own environment: the folder and the variables that isolate
        # OpenCode are written into the script.
        import shlex
        import tempfile

        keep = {k: v for k, v in env.items() if k.startswith(("OPENCODE_", "XDG_", "PYTHON")) or k == "PWD"}
        script = Path(tempfile.mkdtemp(prefix="imurd-")) / "opencode.command"
        script.write_text(
            "#!/bin/sh\n"
            + "".join(f"export {k}={shlex.quote(v)}\n" for k, v in keep.items())
            + "cd "
            + shlex.quote(str(cwd))
            + " || exit 1\nexec "
            + shlex.join(args)
            + "\n",
            encoding="utf8",
        )
        script.chmod(0o755)
        return dict(args=["open", "-W", "-a", "Terminal", str(script)])
    for name, prefix in [
        ("x-terminal-emulator", ["-e"]),
        ("gnome-terminal", ["--wait", "--"]),
        ("konsole", ["-e"]),
        ("xfce4-terminal", ["-x"]),
        ("xterm", ["-e"]),
    ]:
        found = shutil.which(name)
        if found:
            return dict(args=[found, *prefix, *args], cwd=cwd, env=env)
    raise ValueError(
        tr("Не найден эмулятор терминала (gnome-terminal, konsole, xterm). Запустите OpenCode в папке копии вручную.")
    )


def shell(command):
    """argv or command line that runs one shell command of a project check."""
    # A string, not a list: list2cmdline would escape the quotes inside the command, and cmd does not undo that.
    # /s makes cmd strip only the outer pair of quotes.
    return f'cmd.exe /d /s /c "{command}"' if WINDOWS else ["sh", "-c", command]

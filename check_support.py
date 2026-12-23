"""Mock servers and CLIs of the self-checks are Python scripts with a shebang. Windows cannot execute them
directly, so on Windows they are started through the base interpreter."""

import os
import sys
import subprocess

# The checks compare Russian texts; the interface language of the computer must not matter.
os.environ.setdefault("IMURD_LANG", "ru")
# Settings, logs and results of the checks go to a folder of their own: the checks start from settings.example.json
# on every computer and never touch the settings of the person.
if not os.environ.get("IMURD_HOME"):
    import tempfile

    os.environ["IMURD_HOME"] = tempfile.mkdtemp(prefix="imurd-home-")

SCRIPTS = set()
_Popen = subprocess.Popen
# In a venv python.exe is a launcher with the real interpreter as a child: terminating it would leave the
# mock server running. Mocks need only the standard library, so the base interpreter runs them.
PYTHON = getattr(sys, "_base_executable", sys.executable)


class Popen(_Popen):
    def __init__(self, args, *a, **k):
        if isinstance(args, (list, tuple)) and args and str(args[0]) in SCRIPTS:
            args = [PYTHON, *map(str, args)]
        super().__init__(args, *a, **k)


def script(path, source, command=None):
    """Write an executable mock. command: name under which it is found in PATH."""
    if os.name != "nt" and source.startswith("#!/usr/bin/env python3"):
        # The interpreter of the checks, not whatever python3 comes first in PATH (on macOS often an older one).
        source = "#!" + PYTHON + source[len("#!/usr/bin/env python3") :]
    path.write_text(source, encoding="utf8")
    path.chmod(0o755)
    if os.name == "nt":
        SCRIPTS.add(str(path))
        subprocess.Popen = Popen
        if command:
            path.with_name(command + ".cmd").write_text(f'@"{PYTHON}" "{path}" %*\r\n', encoding="utf8")
    elif command and path.name != command:
        # A script already named like the command runs by its shebang.
        wrapper = path.with_name(command)
        wrapper.write_text(f'#!/bin/sh\nexec "{PYTHON}" "{path}" "$@"\n', encoding="utf8")
        wrapper.chmod(0o755)
    return path


def isolate():
    """Checks must not see models of the real LM Studio and Ollama on this computer."""
    import share
    from pathlib import Path

    share.lmstudio_dirs = lambda: []
    share.ollama_dir = lambda: Path(os.devnull)
    share._cache = (0.0, {})
    # The program asks GitHub for a newer release at start; checks must not depend on the network or its limits.
    import updates

    def no_network(*a, **k):
        raise OSError("no network in checks")

    updates.app_release = no_network
    # The chat of the checks must not land in the chat of the person.
    import chatlog
    import tempfile

    chatlog.PATH = Path(tempfile.mkdtemp(prefix="imurd-chat-")) / "chat.json"
    # WSL appends the Windows PATH: a real opencode.exe or git.exe of the host would stand in for the mocks.
    if os.name != "nt":
        os.environ["PATH"] = os.pathsep.join(
            p for p in os.environ.get("PATH", "").split(os.pathsep) if not p.startswith("/mnt/")
        )

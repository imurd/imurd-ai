"""The command imurd in any folder: the program folder in the PATH of this Windows user (HKCU\\Environment), added
only after a yes. Other users, the system PATH and other systems are left alone."""

import os
from pathlib import Path

import core

KEY = "Environment"


def _read():
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            return "", winreg.REG_EXPAND_SZ
    return value, kind


def _write(value, kind):
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "Path", 0, kind, value)
    # Windows Explorer and new terminals read the new PATH after this message; open terminals keep the old one.
    import ctypes

    result = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 3000, ctypes.byref(result))


def same(a, b):
    return os.path.normcase(os.path.normpath(os.path.expandvars(a))) == os.path.normcase(os.path.normpath(str(b)))


def listed(folder=None, read=None):
    """Whether the folder (the program's) is in the user's PATH."""
    if os.name != "nt":
        return True
    folder = folder or core.ROOT
    value, _ = (read or _read)()
    return any(same(p, folder) for p in value.split(";") if p.strip())


def add(folder=None, read=None, write=None):
    """Appends the folder to the user's PATH, keeping the rest and its type (REG_EXPAND_SZ keeps %VARIABLES%)."""
    folder = Path(folder or core.ROOT)
    value, kind = (read or _read)()
    if any(same(p, folder) for p in value.split(";") if p.strip()):
        return False
    parts = [p for p in value.split(";") if p.strip()]
    (write or _write)(";".join([*parts, str(folder)]), kind)
    return True

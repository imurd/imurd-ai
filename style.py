"""Colour in the console where it can show it: a recommended choice in green, hints dimmed. Plain text when the
output is not a console, when NO_COLOR is set (no-color.org), or when the console cannot show colour."""

import os
import sys


def _enabled():
    if os.environ.get("NO_COLOR") or not hasattr(sys.stdout, "isatty") or not sys.stdout.isatty():
        return False
    if os.name != "nt":
        return os.environ.get("TERM") != "dumb"
    # Windows 10 and later show colour once the console is asked to read escape sequences.
    try:
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel.SetConsoleMode(handle, mode.value | 0x0004))
    except (AttributeError, OSError):
        return False


ON = _enabled()


def _wrap(code, text):
    return f"\033[{code}m{text}\033[0m" if ON else text


def good(text):
    return _wrap("1;32", text)


def dim(text):
    return _wrap("2", text)

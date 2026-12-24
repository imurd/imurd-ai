"""Choosing with the arrow keys in the console, as in Claude Code: a list with the chosen row highlighted, keys named
in one line under it, a spinner while something runs. rich draws; keys are read from the console directly.

Without a console (tests, a pipe) read_key falls back to a line of input: a number chooses a row, a letter a key."""

import os
import sys
import time
from contextlib import contextmanager

from rich.console import Console, Group
from rich.live import Live
from rich.text import Text

from i18n import tr

console = Console(highlight=False)
ACCENT = "bold cyan"


def interactive():
    return sys.stdin.isatty() and sys.stdout.isatty()


def read_key():
    """One key: "up", "down", "enter", "space", "esc", "backspace" or the character."""
    if os.name == "nt":
        import msvcrt

        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            return {"H": "up", "P": "down", "K": "left", "M": "right"}.get(msvcrt.getwch(), "")
        if ch == "\x03":
            raise KeyboardInterrupt
        return {"\r": "enter", " ": "space", "\x1b": "esc", "\x08": "backspace"}.get(ch, ch)
    import termios
    import tty

    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == "\x1b":
            import select

            if select.select([sys.stdin], [], [], 0.05)[0]:
                seq = sys.stdin.read(2)
                return {"[A": "up", "[B": "down", "[C": "right", "[D": "left"}.get(seq, "esc")
            return "esc"
        if ch == "\x03":
            raise KeyboardInterrupt
        return {"\r": "enter", "\n": "enter", " ": "space", "\x7f": "backspace"}.get(ch, ch)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def footer(keys):
    """'↑↓ выбрать · Enter — …' from [(key, what)], the keys bright, the words dim."""
    text = Text()
    for i, (key, what) in enumerate(keys):
        if i:
            text.append("  ·  ", style="dim")
        text.append(key, style="bold")
        text.append(" " + what, style="dim")
    return text


def view(title, rows, index, keys, note=None, marks=None):
    lines = [title, Text()]
    for i, row in enumerate(rows):
        mark = marks[i] if marks is not None else None
        box = "" if mark is None else "[x] " if mark else "[ ] "
        line = Text("❯ " if i == index else "  ", style=ACCENT)
        line.append(box, style=ACCENT if i == index else "")
        line.append_text(row if isinstance(row, Text) else Text(row))
        if i == index:
            line.stylize("bold")
        # One row a line: a long one ends with "…" at the edge of the window instead of wrapping.
        line.no_wrap, line.overflow = True, "ellipsis"
        lines.append(line)
    lines.append(Text())
    if note:
        lines.append(Text(note, style="yellow"))
    lines.append(footer(keys))
    return Group(*lines)


def choose(title, rows, keys, actions, index=0, marks=None, key=None):
    """Shows rows until a key of actions is pressed (Enter is "enter"); returns (action, index).
    marks: a list of booleans for a checklist, toggled with Space in place. key: read_key, replaced in tests."""
    key = key or (read_key if interactive() else line_key)
    note = None
    with Live(view(title, rows, index, keys, note, marks), console=console, auto_refresh=False, transient=True) as live:
        while True:
            k = key()
            note = None
            if k == "up":
                index = (index - 1) % len(rows)
            elif k == "down":
                index = (index + 1) % len(rows)
            elif isinstance(k, int):
                # A number typed without a console: that row, as if chosen with Enter.
                index = max(0, min(len(rows) - 1, k))
                if "enter" in actions:
                    return actions["enter"], index
            elif k == "space" and marks is not None and marks[index] is not None:
                marks[index] = not marks[index]
            elif k.lower() in actions or k in actions:
                return actions.get(k.lower(), actions.get(k)), index
            elif k == "esc" and "q" in actions:
                return actions["q"], index
            live.update(view(title, rows, index, keys, note, marks), refresh=True)


def line_key():
    """Keys from a line of input when there is no console: "3" goes to row 3, then Enter; a letter is that key."""
    answer = input("> ").strip().lower()
    if answer.isdigit():
        return int(answer) - 1
    return answer or "enter"


def ask(prompt, default=""):
    """A line of text, with the default shown dim; Enter gives the default."""
    hint = f" [dim]({default})[/dim]" if default else ""
    try:
        answer = console.input(f"[bold]{prompt}[/bold]{hint} ").strip().strip('"')
    except EOFError:
        return ""
    return answer or default


def confirm(prompt, default=False):
    yes, no = tr("д"), tr("н")
    hint = f"{yes.upper()}/{no}" if default else f"{yes}/{no.upper()}"
    try:
        answer = console.input(f"[bold]{prompt}[/bold] [dim][{hint}][/dim] ").strip().lower()
    except EOFError:
        return default
    if not answer:
        return default
    return answer in ("y", "yes", yes, tr("да"))


@contextmanager
def spinner(text):
    """A spinner with text and seconds while a step runs; update(text) changes the text."""
    start = time.monotonic()
    with console.status(text, spinner="dots") as status:

        def update(new):
            status.update(f"{new} [dim]" + tr("{s} с", s=int(time.monotonic() - start)) + "[/dim]")

        yield update

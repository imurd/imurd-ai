"""What a finished job shows to a person: the result, the changed files, the agent's answer and the next step, without
the technical log. Also the problem report: a text file the user reads and sends."""

from i18n import tr
import platform
import re
import sys
from datetime import datetime
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# How OpenCode marks tool calls, refusals and its own header lines.
CALL = re.compile(r"^(?:[→⚙←✗✱$%] ?\S|> build\b|Error: )")
DIFF = re.compile(r"^(?:Index: |={5,}|--- |\+\+\+ |@@ |\\ No newline|[ +\-])|^$")


def clean(text):
    return ANSI.sub("", text).replace("\r", "")


def answer(text):
    """The agent's last words: what follows the last tool call and the diff printed for an edit."""
    lines = clean(text).split("\n")
    last = max((i for i, l in enumerate(lines) if CALL.match(l)), default=-1)
    rest = lines[last + 1 :]
    if any(l.startswith(("Index: ", "@@ ", "--- ")) for l in rest[:4]):
        # The body of the diff ends at the first line that cannot belong to it.
        start = next(i for i, l in enumerate(rest) if l.startswith(("Index: ", "@@ ", "--- ")))
        end = next((i for i in range(start, len(rest)) if not DIFF.match(rest[i])), len(rest))
        rest = rest[end:]
    return "\n".join(rest).strip()


def plain(text):
    """The agent's Markdown as plain text for the terminal: no ** or __ around words, no # before headings."""
    text = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", text)
    return re.sub(r"^#{1,6}\s+", "", text, flags=re.M)


def shorten(text, lines=10, chars=900):
    out = "\n".join([l for l in text.split("\n") if l.strip()][:lines])[:chars].rstrip()
    return out + " …" if len(out) < len("\n".join(l for l in text.split("\n") if l.strip())) else out


def files(root, limit=8):
    """Changed files from the saved diff statistics."""
    try:
        text = (root / "changes.txt").read_text(encoding="utf8", errors="replace")
    except OSError:
        return []
    names = [l.rsplit("|", 1)[0].strip() for l in text.splitlines() if "|" in l]
    return names[:limit] + ([tr("и ещё {names}", names=len(names) - limit)] if len(names) > limit else [])


def last_answer(root):
    logs = sorted(root.glob("*-agent.log"), key=lambda p: p.stat().st_mtime)
    return answer(logs[-1].read_text(encoding="utf8", errors="replace")) if logs else ""


def describe(root, s):
    """Lines for a job that is over."""
    state = s.get("state")
    if state == "failed":
        lines = [tr("Не получилось.")]
    elif state == "stopped":
        lines = [tr("Остановлено.")]
    elif state == "nochange":
        lines = [tr("Агент ничего не изменил.")]
    elif s.get("mode") == "read":
        lines = [tr("Анализ готов.")]
    elif s.get("tests_passed"):
        lines = [tr("Готово, проверки прошли. Они находят не все ошибки: просмотрите правки перед переносом.")]
    elif state == "done":
        lines = [tr("Готово, но правки никто не проверял. Просмотрите их перед переносом.")]
    else:
        lines = []
    if s.get("error"):
        lines.append(tr("Причина: ") + s["error"])
    if s.get("isolated") is False:
        lines.append(
            tr(
                "Проверки шли без изоляции, с вашими правами и доступом к сети: изоляция выключена, недоступна или не подходит для них (проверки Node.js на Windows)."
            )
        )
    elif s.get("isolated"):
        lines.append(tr("Проверки шли в изоляции: без сети и без доступа к вашим файлам."))
    changed = files(root)
    if changed:
        lines.append(tr("Изменены файлы: ") + ", ".join(changed))
    if s.get("result") and state != "nochange":
        lines.append(tr("Проверки: ") + s["result"] if s.get("tests_passed") is not None else s["result"])
    said = shorten(plain(last_answer(root)))
    if said:
        lines += [tr("Агент пишет:"), said]
    return lines


def scrub(text, known=()):
    """Removes the user's folders and names from a line of the report."""
    for path, name in known:
        for form in {str(path), str(path).replace("\\", "/"), str(path).replace("\\", "\\\\")}:
            if len(form) > 3:
                text = re.sub(re.escape(form), lambda m: name, text, flags=re.I)  # noqa: B023
    text = re.sub(r'(?i)([a-z]:[\\/]+users[\\/]+|/home/|/Users/)[^\\/\s"\':]+', tr(r"\1<имя>"), text)
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", tr("<почта>"), text)


def report(core, hw, running, rows, message=""):
    """Text of the problem report. No project files, no task texts, no answers of the model."""
    import companions
    import hardware
    import shutil

    lines = [
        f"{core.NAME} {core.VERSION} · {datetime.now():%Y-%m-%d %H:%M}",
        tr("Система: {platform} · Python {v}", platform=platform.platform(), v=sys.version.split()[0]),
        tr("Компьютер: ") + (hardware.describe(hw) if hw else tr("не определён")),
        tr("Модель и профиль: ") + (running or tr("не выбраны")),
        tr("Git и OpenCode: ")
        + ", ".join(
            f"{companions.NAMES[n]} " + (tr("есть") if shutil.which(n) else tr("нет")) for n in companions.NAMES
        ),
    ]
    if message:
        lines.append(tr("Последнее сообщение программы: ") + message)
    known = [(core.ROOT, tr("<программа>")), (Path.home(), tr("<домашняя папка>"))]
    lines += ["", tr("Последние задания:")]
    for key, s in rows[:5]:
        if s.get("source"):
            known.insert(0, (s["source"], tr("<проект>")))
        lines.append(
            tr(
                "- {key} · {s} · попыток {v} · {v2} с · режим {v3}",
                key=key[:15],
                s=s.get("state"),
                v=s.get("attempts") or s.get("attempt") or "—",
                v2=s.get("seconds") or "—",
                v3=s.get("mode") or "—",
            )
            + (tr(" · окно {context}", context=s["context"]) if s.get("context") else "")
        )
        for field in ("error", "result"):
            # Only the first line: what follows can quote the project's code.
            if s.get(field):
                lines.append("  " + s[field].splitlines()[0][:200])
    if not rows:
        lines.append(tr("нет"))
    return "\n".join(scrub(l, known) for l in lines) + "\n"

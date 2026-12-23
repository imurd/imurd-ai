"""The chat of the Чат tab: kept in chat.json between runs, and files of the chosen project attached to a question.
Files are offered by the same rules as the copy of a coding task: secrets, key stores, databases and binaries never."""

from i18n import tr
import json
import os
from pathlib import Path
import core
import work

PATH = core.ROOT / "chat.json"
KEEP = 200  # messages kept in the file; the model sees the last few
MAX_FILES = 3000
MAX_PICK = 10  # files of one question


def load(path=None):
    """The saved dialog: a list of {'role','content'} with an optional 'file' shown instead of the attached text."""
    try:
        data = json.loads((path or PATH).read_text(encoding="utf8"))
    except (OSError, ValueError):
        return []
    return (
        [
            m
            for m in data
            if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
        ]
        if isinstance(data, list)
        else []
    )


def save(dialog, path=None):
    path = path or PATH
    if not dialog:
        path.unlink(missing_ok=True)
        return
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dialog[-KEEP:], ensure_ascii=False, indent=1), encoding="utf8")
    tmp.replace(path)


def window(dialog, least=6, step=6):
    """The part of the dialog the model sees: from least to least+step-1 newest messages. The start moves in steps,
    not with every question, so the server finds the same beginning as last time and reads only the new part.
    A window that slid by one question each time made it read the whole dialog again for every answer."""
    start = max(0, (len(dialog) - least) // step * step)
    return dialog[start:]


def sendable(dialog):
    """Only what the server accepts. The text of a file goes only with the newest question that names one: earlier
    files are named, so the window is not spent on them twice."""
    last = max((i for i, m in enumerate(dialog) if names(m)), default=-1)
    return [
        {
            "role": m["role"],
            "content": m["content"]
            if not names(m) or i == last
            else tr(
                "(Раньше были приложены файлы: {rel}) {question}",
                rel=", ".join(names(m)),
                question=m.get("question", ""),
            ),
        }
        for i, m in enumerate(dialog)
    ]


def names(message):
    """The files of a message; chats saved before several files were possible keep one in 'file'."""
    return message.get("files") or ([message["file"]] if message.get("file") else [])


def shown(message):
    """The line of the chat for a message: a question with a file names the file, not its text."""
    who = tr("Вы › ") if message["role"] == "user" else "AI › "
    if names(message):
        return who + "[" + ", ".join(names(message)) + "] " + message.get("question", "")
    return who + message["content"]


def text_file(f):
    try:
        with f.open("rb") as h:
            head = h.read(4096)
    except OSError:
        return False
    return b"\0" not in head


def files(root):
    """Relative paths of the text files of the project a question may name; at most MAX_FILES."""
    root = Path(root)
    if not root.is_dir():
        return []
    found = []
    for folder, dirs, names in os.walk(root):
        path = Path(folder)
        dirs[:] = sorted(d for d in dirs if not work.skipped(path, root, d))
        for name in sorted(names):
            f = path / name
            if work.private(f) or f.stat().st_size > 2 * 2**20 or not text_file(f):
                continue
            found.append(f.relative_to(root).as_posix())
            if len(found) >= MAX_FILES:
                return found
    return found


def read(root, rel):
    f = (Path(root) / rel).resolve()
    if Path(root).resolve() not in f.parents or work.private(f):
        raise ValueError(tr("Этот файл нельзя передать модели: {rel}", rel=rel))
    return f.read_text(encoding="utf8", errors="replace")


def attach(root, rels, question, limit):
    """The user message for question about the files rels of root, together at most limit characters: small files go
    whole, the rest of the budget is shared by the larger ones, each cut to its beginning. Returns (message, cut names)."""
    if isinstance(rels, str):
        rels = [rels]
    if len(rels) > MAX_PICK:
        raise ValueError(tr("Не больше {n} файлов в одном вопросе", n=MAX_PICK))
    bodies = {rel: read(root, rel) for rel in rels}
    share = {}
    left = limit
    for i, rel in enumerate(sorted(rels, key=lambda r: len(bodies[r]))):
        share[rel] = min(len(bodies[rel]), left // (len(rels) - i))
        left -= share[rel]
    cut = [rel for rel in rels if share[rel] < len(bodies[rel])]
    blocks = [
        tr(
            "Файл {rel}{part}:\n```\n{body}\n```",
            rel=rel,
            part=tr(" (начало)") if rel in cut else "",
            body=bodies[rel][: share[rel]],
        )
        for rel in rels
    ]
    content = "\n\n".join(blocks) + "\n\n" + question
    return dict(role="user", content=content, files=list(rels), question=question), cut

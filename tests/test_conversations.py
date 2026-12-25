"""Conversations of a project: listed from OpenCode's store kept by imurd, each reopened in its own copy, and the
edits of a copy applied twice without the first ones again."""

import json
import sqlite3
import sys
import time
from pathlib import Path

import pytest

import console
import work


def store(source, rows, messages=None):
    """Sessions as OpenCode keeps them, and the person's messages: by default one a session."""
    db = work.history_dir(source) / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as c:
        c.execute(
            "create table session_v2 (id, project_id, parent_id, title, directory, time_updated, time_archived,"
            " summary_files)"
        )
        c.executemany("insert into session_v2 values (?, ?, ?, ?, ?, ?, ?, ?)", [(*r, None)[:8] for r in rows])
        c.execute("create table session_message (id, session_id, type, seq, data)")
        if messages is None:
            messages = [(r[0], "user", "задача") for r in rows]
        c.executemany(
            "insert into session_message values (?, ?, ?, ?, ?)",
            [
                (f"m{i}", sid, kind, i, json.dumps({"text": text}, ensure_ascii=False))
                for i, (sid, kind, text) in enumerate(messages)
            ],
        )


@pytest.fixture
def home(monkeypatch, tmp_path):
    monkeypatch.setenv("IMURD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(work, "RUNS", tmp_path / "jobs")
    return tmp_path


def test_conversations_of_the_project_newest_first(home):
    source = home / "my-app"
    copy = home / "jobs" / "1" / "my-app"
    copy.mkdir(parents=True)
    (copy.parent / "source.txt").write_text(str(source), encoding="utf8")
    me = work.project_id(source)
    store(
        source,
        [
            ("old", me, None, "Первый", str(copy), 1000, None),
            ("new", me, None, "Второй", str(home / "gone" / "my-app"), 3000, None),
            ("sub", me, "old", "подзадача", str(copy), 4000, None),
            ("arch", me, None, "в архиве", str(copy), 5000, 6000),
            ("other", "imurd-x", None, "чужой", str(copy), 6000, None),
        ],
    )
    found = work.conversations(source)
    assert [c["id"] for c in found] == ["new", "old"]
    assert found[0]["folder"] is None and found[1]["folder"] == copy and found[1]["updated"] == 1
    assert work.conversations(home / "no-history") == []


def test_a_conversation_is_told_by_the_person_s_first_words(home):
    source = home / "my-app"
    me = work.project_id(source)
    store(
        source,
        [
            ("a", me, None, "Fixing tests", "", 2000, None, 2),
            ("empty", me, None, "New session", "", 3000, None),
        ],
        [
            ("a", "user", '"Почини   тесты\nв calc.py"'),
            ("a", "assistant", "готово"),
            ("a", "user", "спасибо"),
            ("empty", "assistant", "ничего"),
        ],
    )
    (found,) = work.conversations(source)
    assert (found["id"], found["first"], found["messages"], found["files"]) == ("a", "Почини тесты в calc.py", 2, 2)
    row = console.conversation_row(found).plain
    assert "Почини тесты в calc.py · сообщений: 2 · правки в файлах: 2  Fixing tests" in row
    long = dict(found, first="слово " * 20, title="", files=None)
    assert "…" in console.conversation_row(long).plain and "правки" not in console.conversation_row(long).plain


def test_a_copy_applied_twice_carries_only_the_new_edits(home, monkeypatch):
    real = work.shutil.which
    monkeypatch.setattr(work.shutil, "which", lambda name: "opencode" if name == "opencode" else real(name))
    source = home / "my-app"
    source.mkdir()
    (source / "a.py").write_text("a = 1\n", encoding="utf8")
    folder = work.prepare(source, "m", "http://x", 32768, "assist", "t", lambda m: None)
    assert folder.name == "my-app" and not (folder / "LOCALAI_JOB.md").exists()
    (folder / "b.py").write_text("b = 2\n", encoding="utf8")
    work.apply_patch(folder.parent)
    assert (source / "b.py").exists()
    (folder / "c.py").write_text("c = 3\n", encoding="utf8")
    work.apply_patch(folder.parent)
    assert (source / "c.py").read_text(encoding="utf8") == "c = 3\n"
    assert "b.py" not in (folder.parent / "changes.patch").read_text(encoding="utf8")


def test_reopen_writes_todays_config(home):
    folder = home / "jobs" / "1" / "my-app"
    folder.mkdir(parents=True)
    work.reopen(folder, "Qwen4", "http://x", 16384, web=True)
    config = (folder.parent / "opencode.json").read_text(encoding="utf8")
    assert "Qwen4 · 16K" in config and '"provider": "exa"' in config


@pytest.mark.parametrize("action, index, got", [("open", 0, "new"), ("open", 2, "b"), ("back", 1, None)])
def test_choose_conversation(monkeypatch, action, index, got):
    found = [
        {"id": "a", "title": "Первый", "updated": time.time(), "folder": Path("x")},
        {"id": "b", "title": "Второй", "updated": 0, "folder": None},
    ]
    monkeypatch.setattr(console.work, "conversations", lambda source: found)
    seen = {}
    monkeypatch.setattr(
        console.ui, "choose", lambda title, rows, keys, actions, note: seen.update(rows=rows) or (action, index)
    )
    picked = console.choose_conversation(Path("C:/code/my-app"))
    assert (picked if picked in ("new", None) else picked["id"]) == got
    assert len(seen["rows"]) == 3 and "удалена" in seen["rows"][2].plain


def test_without_earlier_conversations_a_new_one_at_once(monkeypatch):
    monkeypatch.setattr(console.work, "conversations", lambda source: [])
    assert console.choose_conversation(Path("C:/code/my-app")) == "new"


@pytest.mark.parametrize("session, extra", [(None, []), ("ses_1", ["--session", "ses_1"])])
def test_opencode_opens_the_conversation(monkeypatch, session, extra):
    monkeypatch.setattr(work.shutil, "which", lambda name: "/bin/opencode")
    assert work.command(True, session=session) == ["/bin/opencode", "--standalone", *extra]


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows console")
def test_keys_typed_ahead_never_reach_opencode(monkeypatch):
    import msvcrt

    typed = list("\r\rq")
    monkeypatch.setattr(msvcrt, "kbhit", lambda: bool(typed))
    monkeypatch.setattr(msvcrt, "getwch", lambda: typed.pop(0))
    console.ui.flush_keys()
    assert typed == []


def test_a_run_of_t_is_told_by_its_task(home):
    source = home / "my-app"
    copy = home / "jobs" / "1" / "my-app"
    copy.mkdir(parents=True)
    (copy.parent / "source.txt").write_text(str(source), encoding="utf8")
    (copy.parent / "1-task.md").write_text("Почини\nтесты", encoding="utf8")
    me = work.project_id(source)
    store(
        source,
        [("job", me, None, "imurd AI job", str(copy), 1000, None), ("gone", me, None, "t", "", 900, None)],
        [
            ("job", "user", work.JOB_START + " and AGENTS.md if present. Goal"),
            ("gone", "user", work.JOB_START + " and AGENTS.md if present. Goal"),
        ],
    )
    assert [c["first"] for c in work.conversations(source)] == ["Почини тесты", ""]

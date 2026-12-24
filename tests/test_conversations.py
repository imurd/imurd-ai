"""Conversations of a project: listed from OpenCode's store kept by imurd, each reopened in its own copy, and the
edits of a copy applied twice without the first ones again."""

import sqlite3
import time
from pathlib import Path

import pytest

import console
import work


def store(source, rows):
    db = work.history_dir(source) / "opencode" / "opencode.db"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as c:
        c.execute("create table session_v2 (id, project_id, parent_id, title, directory, time_updated, time_archived)")
        c.executemany("insert into session_v2 values (?, ?, ?, ?, ?, ?, ?)", rows)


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

import check_support

check_support.isolate()
import asyncio
import tempfile
import sys
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager
import core
import work
import projects


async def main(t):
    manager.STATE = core.STATE = t / "state.json"
    core.DB = t / "db"
    work.PREF = t / "prefs"
    work.RUNS = t / "jobs"
    core.CFG["cache"] = str(t / "cache")
    core.CFG["server"] = str(t / "llama-server.exe")
    projects.state_path = lambda: t / "last.json"
    src = t / "proj"
    src.mkdir()
    (src / "a.py").write_text("a=1\n")
    # prepare() checks that OpenCode is in PATH; the agent itself is not run here.
    with patch("work.shutil.which", return_value="opencode"):
        folder = work.prepare(src, "m", "http://x", 4096, "dev", "task", lambda m: None)
    (folder / "a.py").write_text("a=2\n")
    app = manager.Manager()
    async with app.run_test(size=(122, 45)) as p:
        w = app.w
        await p.pause(0.3)
        app.current = folder
        await app.dispatch("applyjob")
        assert w("applyconfirm").display and "a.py" in str(w("applywarning").content), app.lastmsg
        assert (src / "a.py").read_text() == "a=1\n"
        await app.dispatch("cancelapply")
        assert not w("applyconfirm").display and (src / "a.py").read_text() == "a=1\n"
        await app.dispatch("confirmapply")
        assert (src / "a.py").read_text() == "a=1\n" and "Повторите" in app.lastmsg, app.lastmsg
        await app.dispatch("applyjob")
        (folder / "a.py").write_text("a=3\n")
        await app.dispatch("confirmapply")
        assert (src / "a.py").read_text() == "a=1\n" and "изменились" in app.lastmsg, app.lastmsg
        await app.dispatch("applyjob")
        await app.dispatch("confirmapply")
        assert (src / "a.py").read_text() == "a=3\n" and not w("applyjob").display, app.lastmsg
        assert "перенесены" in app.lastmsg
        # Undo: asks first, refuses when the file changed since, restores the source, works without the copy.
        root = folder.parent
        app.selected_job = root.name
        app.refresh_jobs()
        await p.pause(0.2)
        assert w("undojob").display
        await app.dispatch("undojob")
        assert (
            w("applyconfirm").display
            and "Отменить" in str(w("confirmapply").label)
            and (src / "a.py").read_text() == "a=3\n"
        ), app.lastmsg
        await app.dispatch("cancelapply")
        await app.dispatch("confirmapply")
        assert (src / "a.py").read_text() == "a=3\n" and "Повторите" in app.lastmsg, app.lastmsg
        (src / "a.py").write_text("a=4\n")
        (src / "mine.py").write_text("mine=1\n")
        await app.dispatch("undojob")
        assert (
            (src / "a.py").read_text() == "a=4\n" and "Отменить нельзя" in app.lastmsg and not w("applyconfirm").display
        ), app.lastmsg
        (src / "a.py").write_text("a=3\n")
        await app.dispatch("undojob")
        await app.dispatch("confirmapply")
        assert (
            (src / "a.py").read_text() == "a=1\n"
            and (src / "mine.py").exists()
            and not w("undojob").display
            and w("applyjob").display
        ), app.lastmsg
        assert work.last_run(src) == root
        await app.dispatch("applyjob")
        assert "Перенести" in str(w("confirmapply").label)
        await app.dispatch("confirmapply")
        assert (src / "a.py").read_text() == "a=3\n", app.lastmsg
        # New, deleted and binary files; the copy is already gone.
        with patch("work.shutil.which", return_value="opencode"):
            second = work.prepare(src, "m", "http://x", 4096, "dev", "task", lambda m: None)
        (second / "new").mkdir()
        (second / "new" / "b.bin").write_bytes(bytes(range(256)))
        (second / "mine.py").unlink()
        work.apply_patch(second.parent)
        assert (src / "new" / "b.bin").exists() and not (src / "mine.py").exists()
        second.rename(second.parent / "gone")
        app.selected_job = second.parent.name
        app.refresh_jobs()
        await p.pause(0.2)
        assert app.current is None and w("undojob").display
        await app.dispatch("undojob")
        await app.dispatch("confirmapply")
        assert (
            not (src / "new").exists()
            and (src / "mine.py").read_text() == "mine=1\n"
            and (src / "a.py").read_text() == "a=3\n"
        ), app.lastmsg
        print("undo PASS")
        print("UI apply PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d).resolve()))

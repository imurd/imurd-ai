import check_support

check_support.isolate()
from pathlib import Path
from unittest.mock import patch
import tempfile
import asyncio
import work
import core
import manager
import projects as pr


async def run(t):
    core.ROOT = t
    core.DB = t / "db"
    manager.STATE = t / "state.json"
    work.PREF = t / "projects.json"
    work.RUNS = t / "jobs"
    core.CFG["advanced"] = True  # the Task tab first
    src = t / "My Project"
    src.mkdir()
    original = src / "file.py"
    original.write_text("keep")
    item = work.RUNS / "20261217-015544-123456"
    (item / "project").mkdir(parents=True)
    (item / "source.txt").write_text(str(src))
    app = manager.Manager()
    async with app.run_test(size=(122, 45)) as p:
        w = app.w
        await p.pause(0.5)
        assert not w("src").value and not w("jobtext").text
        w("src").value = str(src)
        await p.pause(0.3)
        await app.dispatch("remember")
        assert pr.restore() == str(src)
    app = manager.Manager()
    async with app.run_test(size=(122, 45)) as p:
        w = app.w
        await p.pause(0.6)
        assert w("src").value == str(src) and not w("jobtext").text
        assert await p.click("#forget")
        await p.pause(0.4)
        assert w("projectconfirm").display
        await app.dispatch("cancelproject")
        assert pr.restore() == str(src)
        await app.dispatch("forget")
        await app.dispatch("confirmproject")
        assert not app.projectdb and not pr.restore() and original.exists() and item.exists()
        w("past").collapsed = False
        w("runlist").value = item.name
        await p.pause(0.4)
        await app.dispatch("droprun")
        assert w("runconfirm").display
        with patch("projects.recycle", side_effect=lambda path: path.rename(t / "trash")):
            await app.dispatch("confirmrun")
        assert not item.exists() and original.exists()
    print("Projects PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(run(Path(d).resolve()))

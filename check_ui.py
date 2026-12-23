import check_support

check_support.isolate()
import asyncio
import tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import manager
import core
import work


async def main(t):
    manager.STATE = t / "state.json"
    core.DB = t / "db"
    work.PREF = t / "prefs"
    work.RUNS = t / "jobs"
    core.CFG["cache"] = str(t / "cache")
    core.CFG["advanced"] = True
    core.CFG["server"] = str(t / "llama-server.exe")
    app = manager.Manager()
    async with app.run_test(size=(80, 24)) as p:
        w = app.w
        await p.pause(0.35)
        assert w("fixmodel").display
        f = t / "cache/models--a--b/snapshots/abc/Qwen3.8-35B-A3B-Q4_K_M.gguf"
        f.parent.mkdir(parents=True)
        f.write_bytes(b"GGUF")
        Path(core.CFG["server"]).touch()
        assert not w("jobtext").text
        app.action_rescan()
        with patch("taskview.shutil.which", return_value="stub"):
            await p.pause(0.5)
            assert w("runjobs").disabled
            w("src").value = str(t)
            w("jobtext").load_text("my draft")
            w("access").value = "dev"
            w("checks").value = "docker"
            await p.pause(0.75)
            assert w("runjobs").region.bottom <= 23 and not w("runjobs").disabled
            with patch("jobs.subprocess") as fake:
                fake.run.return_value = SimpleNamespace(returncode=1, stdout="")
                assert await p.click("#runjobs")
                for _ in range(20):
                    await p.pause(0.25)
                    if not app.jobs_active():
                        break
                assert not app.jobs_active() and "Docker" in app.lastmsg, app.lastmsg
            w("advanced").collapsed = True
            # the task left the editor for the queue
            assert not w("jobtext").text
            await p.resize_terminal(140, 42)
            for tab in ("chat", "main", "updates", "more"):
                assert await p.click("#--content-tab-" + tab)
                await p.pause(0.3)
            for page in ("profiles", "tools", "laboratory", "code", "tests"):
                w("section").value = page
                await p.pause(0.25)
                assert w(page).region.height > 0, page
            print("PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d)))

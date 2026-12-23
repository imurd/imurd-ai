import check_support

check_support.isolate()
import asyncio
import tempfile
from pathlib import Path
from unittest.mock import patch
from textual.widgets import TabbedContent, Tabs
import manager
import core
import work
import starters


async def main(t):
    manager.STATE = t / "state.json"
    core.DB = t / "db"
    work.PREF = t / "prefs"
    work.RUNS = t / "jobs"
    core.CFG["cache"] = str(t / "cache")
    core.CFG["server"] = str(t / "missing" / "llama-server.exe")
    # What this computer has is decided here, not by the models and builds of the person.
    have = {"models": [], "servers": [], "missing": ["git", "opencode"]}
    with (
        patch("home.core.models", lambda: have["models"]),
        patch("home.core.servers", lambda: have["servers"]),
        patch("home.companions.missing", lambda: have["missing"]),
    ):
        await session(t, have)


async def session(t, have):
    app = manager.Manager()
    async with app.run_test(size=(100, 32)) as p:
        w = app.w
        await p.pause(0.4)
        tabs = app.query_one(TabbedContent)
        # A person sees one screen with three actions, no tabs.
        assert tabs.active == "homepane" and not tabs.query_one(Tabs).display
        status = str(w("homestatus").render())
        assert "Подготовить" in status, status
        for key in ("homeprepare", "homeask", "homemake"):
            assert w(key).region.height > 0, key
        # Without a model Ask and Make point to Prepare.
        assert await p.click("#homeask")
        await p.pause(0.3)
        assert "Подготовить" in app.lastmsg, app.lastmsg
        # A project needs a description and the consent; the consent is remembered.
        f = t / "cache/models--a--b/snapshots/abc/a.gguf"
        f.parent.mkdir(parents=True)
        f.write_bytes(b"GGUF")
        server = Path(core.CFG["server"])
        server.parent.mkdir(parents=True)
        server.touch()
        have.update(models=[f], servers=[server], missing=[])
        with patch("home.starters.home", return_value=t / "projects"):
            assert await p.click("#homemake")
            await p.pause(0.3)
            assert "Опишите" in app.lastmsg, app.lastmsg
            w("homejob").load_text("часы с будильником")
            assert await p.click("#homemake")
            await p.pause(0.3)
            assert "разрешение" in app.lastmsg.lower(), app.lastmsg
            w("homeconsent").value = True
            queued = []

            async def run_flow():
                queued.append((w("src").value, w("jobtext").text, w("access").value, w("checks").value))

            app.run_flow = run_flow
            assert await p.click("#homemake")
            for _ in range(20):
                await p.pause(0.2)
                if queued:
                    break
            src, task, access, checks = queued[0]
            assert Path(src).parent == t / "projects" and (Path(src) / "index.html").is_file(), src
            assert task.endswith("часы с будильником") and access == "dev" and checks == "project", queued
            assert core.CFG["home_consent"] is True
            assert starters.STARTERS[-1][1] == "page"
        # The tabs come back with one button.
        assert await p.click("#homeadvanced")
        await p.pause(0.3)
        assert tabs.query_one(Tabs).display and tabs.active == "agent", (
            app.lastmsg,
            tabs.active,
            tabs.query_one(Tabs).display,
            app.busy,
        )


with tempfile.TemporaryDirectory() as d:
    asyncio.run(main(Path(d)))
print("home ok")

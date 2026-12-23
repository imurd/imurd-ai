import check_support

check_support.isolate()
import asyncio
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch
import manager
import core
import storage as st
import work


async def test(t):
    core.ROOT = t
    core.DB = t / "db"
    core.STATE = manager.STATE = t / "state.json"
    work.PREF = t / "projects.json"
    core.CFG["cache"] = str(t / "hub")
    core.CFG["server"] = str(t / "server.exe")
    Path(core.CFG["server"]).touch()

    def model(repo, sha, name):
        p = t / "hub" / ("models--a--" + repo) / "snapshots" / sha / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"GGUF1")
        return p

    a = model("x", "old", "a.gguf")
    b = model("x", "new", "a.gguf")
    c = model("y", "new", "c.gguf")
    c.write_bytes(b"GGUF2")
    ref = t / "hub/models--a--x/refs/main"
    ref.parent.mkdir()
    ref.write_text("new")
    assert "old" in st.summary(core.models())[1][1]
    matches = st.duplicates(core.models(), threading.Event(), print)
    assert len(matches) == 1 and str(c) not in matches[0]
    app = manager.Manager()
    async with app.run_test(size=(125, 44)) as p:
        w = app.w
        app.query_one(manager.TabbedContent).active = "main"
        w("storage").collapsed = False
        w("model").value = str(b)
        await p.pause(0.6)
        assert await p.click("#pin")
        await p.pause(0.3)
        assert st.startup({})["model"] == str(b)
        await app.dispatch("remove")
        assert not w("confirmation").display
        w("model").value = str(a)
        await p.pause(0.4)
        with patch("updates.model_meta", side_effect=lambda p: ("x", p.parent, p.name, "new", "", 5)):
            await app.dispatch("revisions")
        assert "другая ревизия" in str(w("inventory").content)
        app.s.active = app.selection()
        app.running_args = core.PROFILES[app.s.active[2]]
        with patch.object(app.s, "alive", return_value=True):
            await app.dispatch("remove")
            assert not w("confirmation").display
        assert await p.click("#remove")
        await p.pause(0.4)
        assert w("confirmation").display, app.lastmsg
        assert await p.click("#keep")
        await p.pause(0.4)
        assert a.exists() and not w("confirmation").display
        await app.dispatch("remove")
        a.write_bytes(b"GGUFchanged")
        await app.dispatch("erase")
        assert a.exists()
        await app.dispatch("remove")
        w("model").value = str(c)
        await p.pause(0.3)
        await app.dispatch("erase")
        assert c.exists() and a.exists()
        w("model").value = str(a)
        await p.pause(0.3)
        await app.dispatch("remove")
        await p.pause(0.3)
        assert await p.click("#erase")
        await p.pause(0.4)
        assert not a.exists() and b.exists() and c.exists() and w("model").value == str(b), app.lastmsg
        print("Storage PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(test(Path(d).resolve()))

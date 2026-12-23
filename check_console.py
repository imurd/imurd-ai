import check_support

check_support.isolate()
import tempfile
import asyncio
import os
import json
import time
import socket
from pathlib import Path
from unittest.mock import patch
import work
import updates
import manager
import core
import jobs
from manager import Manager
from textual.widgets import TabbedContent


async def run(t):
    # A free port: 8080 may belong to a running llama-server.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        core.PORT = sock.getsockname()[1]
    core.URL = f"http://127.0.0.1:{core.PORT}"
    work.RUNS = t / "runs"
    work.PREF = t / "projects.json"
    core.DB = t / "results.db"
    core.STATE = manager.STATE = t / "state.json"
    core.CFG["cache"] = str(t / "cache")
    core.CFG["advanced"] = True  # the Task tab first
    f = t / "cache/models--a--b/snapshots/abc/tiny.gguf"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"GGUF")
    core.CFG["server"] = str(t / "server.exe")
    Path(core.CFG["server"]).touch()
    cli = t / "opencode"
    check_support.script(
        cli,
        """#!/usr/bin/env python3
import time
from pathlib import Path
# Long enough for the check to queue a second job while this one runs, on fast machines too.
time.sleep(2)
if not Path('sample.py').exists():Path('sample.py').write_text('value=1')
else:Path('sample.py').write_text('value=2')
print('agent reply')
""",
        "opencode",
    )
    os.environ["PATH"] = str(t) + os.pathsep + os.environ["PATH"]
    project = t / "My Project"
    project.mkdir()
    (project / "test_x.py").write_text(
        "import unittest,sample\nclass Check(unittest.TestCase):\n def test_value(self):self.assertEqual(sample.value,2)"
    )
    (project / ".env").write_text("ignored")
    app = Manager()
    async with app.run_test(size=(154, 46)) as p:
        await p.pause(0.4)
        await p.pause(0.3)
        print("agent", app.w("runjobs").region)
        assert app.w("jobtext").size.height > 0
        app.w("src").value = str(project)
        app.w("jobtext").load_text("first")
        await app.dispatch("remember")
        await p.pause(0.3)
        app.w("checks").value = "unit"
        app.w("localok").value = True
        app.s.active = app.selection()
        app.running_args = manager.PROFILES[app.s.active[2]]
        with (
            patch.object(app.s, "alive", return_value=True),
            patch("manager.ready", return_value=True),
            patch("lab.context", return_value=32768),
            patch("core.api", return_value={"data": [{"id": "qwen"}]}),
        ):
            await app.dispatch("runjobs")
            # the second job of the same project is queued behind the first and continues from its result
            app.w("jobtext").load_text("second")
            await p.pause(0.8)
            assert app.w("continuejob").display and app.jobs_active(), (
                app.w("continuejob").display,
                app.jobs_active(),
                app.lastmsg,
                [jobs.read_status(r.parent) for r in work.RUNS.glob("*/status.json")],
            )
            app.w("continuejob").value = True
            await app.dispatch("runjobs")
            assert "очеред" in app.lastmsg, app.lastmsg
            for _ in range(240):
                await p.pause(0.25)
                if not app.jobs_active():
                    break
            runs = sorted(work.RUNS.glob("*/status.json"))
            assert len(runs) == 2, runs
            first, second = (json.loads(r.read_text(encoding="utf8")) for r in runs)
            assert (
                first["state"] == "done" and first["attempt"] == 2 and (runs[0].parent / "1-2-tests.log").is_file()
            ), first
            assert second["continued"] == runs[0].parent.name and second["state"] == "nochange", second
            assert (runs[1].parent / "project/sample.py").read_text() == "value=2"
            assert not (runs[0].parent / "project/.env").exists()
            assert not (project / "sample.py").exists()
            assert (
                app.w("jobtable").row_count >= 2
                and app.current == runs[1].parent / "project"
                and app.w("joblog").display
            )
        app.query_one(TabbedContent).active = "updates"
        await p.pause(0.3)

        def slow(path):
            time.sleep(1)
            return ("a/b", path.parent, "tiny.gguf", "b" * 40, "c" * 64, 123)

        with patch("updates.model_meta", side_effect=slow):
            await p.click("#checkmodel")
            await p.pause(0.25)
            print(app.w("activity").content)
            assert app.busy
            await p.pause(1.2)
            assert app.w("progress").progress == 100
            assert app.w("update").display and not app.w("engine").display
        with patch(
            "updates.model_meta",
            return_value=("a/b", f.parent, f.name, f.parent.name, updates.hashlib.sha256(b"GGUF").hexdigest(), 4),
        ):
            await app.dispatch("checkmodel")
        await app.dispatch("update")
        assert "Перезапуск не нужен" in str(app.w("updateinfo").content)
        assert not app.w("abortupdate").display and not app.w("update").display
        with patch("updates.model_meta", side_effect=ValueError("offline")):
            await app.dispatch("checkmodel")
            assert "offline" in str(app.w("updateinfo").content)

        def dl(root, path, report, offer):
            for i in range(100):
                report(f"{i}% · file")
                time.sleep(0.08)

        with patch("updates.model_meta", side_effect=slow):
            await app.dispatch("checkmodel")
        with patch("updates.model", side_effect=dl):
            pending = asyncio.create_task(app.dispatch("update"))
            await p.pause(0.45)
            assert 0 < app.w("progress").progress < 100
            assert await p.click("#abortupdate")
            await pending
            assert "Отменено" in str(app.w("note").content), app.w("note").content
        from io import BytesIO

        content = b"GGUFok"
        with (
            patch.object(core, "ROOT", t),
            patch(
                "updates.model_meta",
                return_value=(
                    "a/b",
                    f.parent,
                    f.name,
                    "d" * 40,
                    updates.hashlib.sha256(content).hexdigest(),
                    len(content),
                ),
            ),
            patch("updates.fetch", side_effect=lambda url: BytesIO(content)),
        ):
            await app.dispatch("checkmodel")
            with patch.object(app, "launch"), patch.object(app, "wait_ready", side_effect=ValueError("broken")):
                await app.dispatch("update")
                assert f.exists() and "broken" in app.lastmsg, app.lastmsg
            await app.dispatch("checkmodel")
            with (
                patch.object(app.s, "stop"),
                patch.object(app, "launch"),
                patch.object(app, "wait_ready"),
                patch.object(app.s, "alive", return_value=True),
                patch("core.api", return_value={"data": [{"id": f.name}]}),
            ):
                app.s.active = app.selection()
                app.running_args = manager.PROFILES[app.s.active[2]]
                await app.handle("update")
            assert app.selection()[1].read_bytes() == content and not f.exists()
        print("PASS")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        asyncio.run(run(Path(d).resolve()))

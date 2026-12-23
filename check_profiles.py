import check_support

check_support.isolate()
import asyncio
import tempfile
import socket
from pathlib import Path
import manager
import core
import work
import profiles
from textual.widgets import TabbedContent


async def run(t):
    core.ROOT = manager.ROOT = t
    core.STATE = manager.STATE = t / "state.json"
    core.DB = t / "db"
    core.LOGS = t
    work.PREF = t / "projects.json"
    work.RUNS = t / "jobs"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        core.PORT = sock.getsockname()[1]
    core.URL = f"http://127.0.0.1:{core.PORT}"
    core.CFG["cache"] = str(t)
    f = t / "models--a--b/snapshots/a/a.gguf"
    f.parent.mkdir(parents=True)
    f.touch()
    exe = t / "server"
    check_support.script(
        exe,
        """#!/usr/bin/env python3
import sys
from http.server import HTTPServer,BaseHTTPRequestHandler
if '999' in sys.argv:sys.exit(1)
class Test(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status":"ok","n_ctx":4096}')
HTTPServer(('127.0.0.1',int(sys.argv[sys.argv.index('--port')+1])),Test).serve_forever()
""",
    )
    core.CFG["server"] = str(exe)
    for args in core.PROFILES.values():
        profiles.parse(args)
    app = manager.Manager()
    async with app.run_test(size=(110, 35)) as p:
        w = app.w
        await p.pause(0.5)
        await p.press("f5")
        await p.pause(0.4)
        assert app.query_one(TabbedContent).active == "more" and not app.s.alive()
        w("name").value = "MyTest"
        w("opt_threads").value = "16"
        w("opt_experts").value = True
        w("opt_threads").focus()
        await p.press("f5")

        async def finish():
            await p.pause(0.3)
            # Up to a minute: a restart on a slow CI machine takes longer than here.
            for _ in range(300):
                if not app.busy:
                    return
                await p.pause(0.2)
            raise TimeoutError()

        await finish()
        print(app.lastmsg)
        assert app.s.alive() and app.s.active[2] == "MyTest" and "--cpu-moe" in app.running_args
        pid = app.s.proc.pid
        await p.press("f5")
        await finish()
        assert app.s.proc.pid == pid
        w("opt_nexperts").value = "1"
        await app.dispatch("applyprofile")
        assert "Выберите один" in app.lastmsg and app.s.proc.pid == pid, app.lastmsg
        w("opt_nexperts").value = ""
        w("opt_threads").value = "999"
        await app.dispatch("applyprofile")
        print(app.lastmsg)
        assert app.s.alive() and "16" in app.running_args and "999" not in core.PROFILES["MyTest"]
        app.s.stop()
        print("F5 PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(run(Path(d).resolve()))

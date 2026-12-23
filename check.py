import check_support

check_support.isolate()
import socket
from manager import *
import manager
import core
import tempfile


async def test(root):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        core.PORT = sock.getsockname()[1]
    core.URL = f"http://127.0.0.1:{core.PORT}"
    manager.STATE = root / "state.json"
    manager.ROOT = core.ROOT = root
    core.LOGS = root
    core.DB = root / "test.db"
    CFG["cache"] = str(root)
    CFG["advanced"] = True  # the laboratory is shown only in the mode for experienced users
    model = root / "models--a--b/snapshots/abc"
    model.mkdir(parents=True)
    (model / "a.gguf").touch()
    (model / "mmproj-a.gguf").touch()
    exe = root / "mock"
    check_support.script(
        exe,
        """#!/usr/bin/env python3
from http.server import HTTPServer,BaseHTTPRequestHandler
import sys,json
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status":"ok","n_ctx":16384}')
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.send_response(200)
        self.end_headers()
        if self.path=='/tokenize':
            self.wfile.write(json.dumps({'tokens':[2]*len(data['content'])}).encode())
            return
        x={'content':'ok','choices':[{'delta':{'content':'OK'}}],'timings':{'prompt_n':len(data.get('prompt',[])),'predicted_n':data.get('n_predict'),'predicted_per_second':10,'prompt_per_second':50}}
        self.wfile.write(('data: '+json.dumps(x)+chr(10)).encode())
HTTPServer(('127.0.0.1',int(sys.argv[sys.argv.index('--port')+1])),Handler).serve_forever()
""",
    )
    CFG["server"] = str(exe)
    app = Manager()
    async with app.run_test(size=(140, 44)) as p:
        await p.pause()
        print("log", app.w("log").size)
        assert len(models()) == 1
        app.query_one(TabbedContent).active = "main"
        await app.dispatch("start")
        await p.pause(0.5)
        assert app.s.alive() and ready()
        await app.handle("quick")
        app.w("prompt").value = "test"
        await app.handle("send")
        assert app.dialog[-1]["content"] == "OK"
        assert app.w("speed").region.height == 1
        app.w("section").value = "code"
        app.query_one(manager.TabbedContent).active = "more"
        await p.pause(0.3)
        assert app.w("grid").size.height > 0
        await app.handle("series")
        grid = app.w("grid")
        assert grid.row_count == 3
        from types import SimpleNamespace

        app.on_data_table_header_selected(SimpleNamespace(data_table=grid, column_key=list(grid.columns)[5]))
        assert len(lab.rows()) == 3, app.w("errors").content
        await app.handle("recommend")
        assert app.selection()[2] != app.s.active[2]
        app.w("profile").value = app.s.active[2]
        await app.handle("csv")
        assert list(root.glob("*.csv"))
        await app.wait_ready()
        await app.handle("bench")
        await app.handle("tune")
        assert len(history()) == 7 and app.s.active[-1] == "Auto 4K"
        await p.pause(0.4)
        asyncio.get_running_loop().call_later(0.2, app.action_cancel)
        # On a slower machine the cancel lands while the server is still checked; dispatch() reports that as
        # «Отменено», handle() called directly raises it. Both are a clean cancel.
        try:
            await app.handle("tune")
        except InterruptedError:
            pass
        assert app.s.active[-1] == "Auto 4K"
        app.w("name").value = "Test"
        app.edit()
        await app.dispatch("restart")
        assert app.s.active[-1] == "Test"
        await app.handle("stop")
        assert not app.s.alive()
    print("PASS")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        asyncio.run(test(Path(d).resolve()))

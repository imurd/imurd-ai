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
        self.wfile.write(b'{"status":"ok","n_ctx":32768,"data":[{"id":"test"}]}')
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        self.send_response(200)
        self.end_headers()
        if self.path=='/v1/chat/completions':
            task=data['messages'][0]['content']
            ans='(x-y)**2' if 'square' in task else '(x+y-1)//y' if 'boxes' in task else 'y*(x//y)*(x//y+1)//2'
            self.wfile.write(json.dumps({'choices':[{'message':{'content':ans}}]}).encode())
            return
        if self.path=='/tokenize':
            self.wfile.write(json.dumps({'tokens':list(range(len(data['content'])))}).encode())
            return
        if data.get('n_predict')==1:
            self.wfile.write(b'{"content":"x"}')
            return
        x={'content':'ok','choices':[{'delta':{'content':'OK'}}],'timings':{'prompt_n':len(data.get('prompt',[])),'predicted_n':data.get('n_predict'),'predicted_per_second':10,'prompt_per_second':50}}
        if data.get('cache_prompt'):
            x['timings']['cache_n']=len(data['prompt'])-1
            x['timings']['prompt_n']=1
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
        await app.dispatch("start")
        await p.pause(0.5)
        assert app.s.alive() and ready()
        (model / "b.gguf").write_bytes(b"GGUF")
        app.action_rescan()
        app.w("section").value = "laboratory"
        app.query_one(manager.TabbedContent).active = "more"
        await p.pause(0.5)
        assert app.w("matrix").size.height > 0
        app.w("reps").value = "1"
        app.w("preset").value = "Быстрый"
        await p.pause(0.2)
        assert app.w("inlen").value == "512"
        for kind in ("run", "quality", "soak", "cache", "ctx", "agent", "compare", "tune"):
            app.w("mode").value = kind
            await p.pause(0.2)
            if kind == "compare":
                app.w("othermodel").value = str(model / "b.gguf")
            await app.handle("experiment")
            print(kind, app.w("note").content, flush=True)
            assert "Ошибок" not in str(app.w("note").content)
            assert any(r["mode"] == kind for r in exp.store())
            await app.wait_ready()
        assert exp.export(root).is_file()
        await app.handle("toolsout")
        assert list(root.glob("Export-*/opencode.json"))
        app.choose_lab(app.selected_lab())
        assert any(r.get("cache_pct", 0) > 90 for r in exp.store())
        assert any(r.get("passed") == 3 for r in exp.store())
        await app.handle("stop")
    print("PASS")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        asyncio.run(test(Path(d)))

import check_support

check_support.isolate()
import json
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core
import chat


def main(t):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        core.PORT = sock.getsockname()[1]
    core.URL = f"http://127.0.0.1:{core.PORT}"
    core.LOGS = t
    core.STATE = t / "state.json"
    core.CFG["cache"] = str(t / "cache")
    model = t / "cache/models--a--b/snapshots/abc/m.gguf"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"GGUF")
    exe = check_support.script(
        t / "llama-server",
        """#!/usr/bin/env python3
import sys
from http.server import HTTPServer,BaseHTTPRequestHandler
class H(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
        self.send_response(200);self.end_headers();self.wfile.write(b'{"status":"ok"}')
HTTPServer(('127.0.0.1',int(sys.argv[sys.argv.index('--port')+1])),H).serve_forever()
""",
    )
    core.CFG["server"] = ""
    # Builds in versions/ of this computer would be started for real.
    core.servers = lambda: []
    try:
        chat.main(["--no-browser", "--once"])
        raise AssertionError("must refuse without a configured build")
    except SystemExit as e:
        assert "start.bat" in str(e), e
    core.STATE.write_text(json.dumps(dict(exe=str(exe), model=str(model), profile="Auto 4K")), encoding="utf8")
    chat.main(["--no-browser", "--once"])
    assert not core.ready(), "server must stop after --once"
    print("launcher PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    main(Path(d).resolve())

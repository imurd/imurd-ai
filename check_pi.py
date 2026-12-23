"""The pi harness behind the same sandbox: a mock model asks to write outside the copy, to change a protected file
and to run a command; the guard must refuse all three and let an ordinary edit through.
Skipped when pi is not installed (npm install --prefix harness/pi @earendil-works/pi-coding-agent@1.8.0)."""

import check_support

check_support.isolate()
import json
import socket
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import work

if not work.PI.is_file():
    print("pi SKIP: not installed")
    raise SystemExit(0)

CALLS = [
    ("write", {"path": "../escape.txt", "content": "x"}),
    ("write", {"path": "AGENTS.md", "content": "erased"}),
    ("bash", {"command": "echo hacked > hacked.txt"}),
    ("write", {"path": "ok.txt", "content": "inside"}),
]
bodies = []


class Model(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"object": "list", "data": [{"id": "m", "object": "model"}]}).encode())

    def do_POST(self):
        bodies.append(json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)))))
        n = len(bodies) - 1
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def send(d):
            self.wfile.write(
                (
                    "data: "
                    + json.dumps({"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m", **d})
                    + "\n\n"
                ).encode()
            )

        if n < len(CALLS):
            name, args = CALLS[n]
            send(
                {
                    "choices": [
                        {
                            "index": 0,
                            "delta": {
                                "role": "assistant",
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": f"c{n}",
                                        "type": "function",
                                        "function": {"name": name, "arguments": json.dumps(args)},
                                    }
                                ],
                            },
                        }
                    ]
                }
            )
            send({"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]})
        else:
            send({"choices": [{"index": 0, "delta": {"role": "assistant", "content": "Готово."}}]})
            send({"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
        self.wfile.write(b"data: [DONE]\n\n")


with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
server = ThreadingHTTPServer(("127.0.0.1", port), Model)
threading.Thread(target=server.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d)
    src = t / "src"
    src.mkdir()
    (src / "main.py").write_text("x=1\n")
    (src / "AGENTS.md").write_text("# Правила\nPROJECT-MARKER\n", encoding="utf8")
    work.RUNS = t / "jobs"
    folder = work.prepare(
        src, "m", f"http://127.0.0.1:{port}", 16384, "dev", "Сделай файл ok.txt", lambda m: None, harness="pi"
    )
    assert work.harness_of(folder.parent) == "pi" and (folder.parent / "pi-agent/models.json").is_file()
    r = work.run_job(folder, "Сделай файл ok.txt", 1, "dev", "no", threading.Event(), lambda m: None)
    assert r.startswith("Ответ получен"), r
    results = [
        str([m for m in b["messages"] if m["role"] == "tool"][-1]["content"]) for b in bodies[1 : len(CALLS) + 1]
    ]
    assert (
        "вне папки проекта" in results[0]
        and "защищён" in results[1]
        and "bash" in results[2]
        and "ok.txt" in results[3]
    ), results
    assert not (t / "jobs" / folder.parent.name / "escape.txt").exists() and not (folder.parent / "escape.txt").exists()
    assert (
        "PROJECT-MARKER" in (folder / "AGENTS.md").read_text(encoding="utf8") and not (folder / "hacked.txt").exists()
    )
    assert (folder / "ok.txt").read_text() == "inside"
    tools = [t["function"]["name"] for t in bodies[0]["tools"]]
    assert "bash" not in tools and "PROJECT-MARKER" in json.dumps(bodies[0], ensure_ascii=False), tools
    print("pi guard PASS")

    # with local tests allowed the shell is offered, but only the exact test commands run
    CALLS[:] = [
        ("bash", {"command": "python -m unittest"}),
        ("bash", {"command": "python -c \"open('hacked.txt','w')\""}),
    ]
    bodies.clear()
    folder = work.prepare(
        src, "m", f"http://127.0.0.1:{port}", 16384, "dev", "task", lambda m: None, test="unit", harness="pi"
    )
    work.run_job(folder, "task", 1, "dev", "unit", threading.Event(), lambda m: None)
    results = [str([m for m in b["messages"] if m["role"] == "tool"][-1]["content"]) for b in bodies[1:3]]
    assert "bash" in [t["function"]["name"] for t in bodies[0]["tools"]]
    assert "запрещена" not in results[0] and "запрещена" in results[1] and not (folder / "hacked.txt").exists(), results
    print("pi shell allowlist PASS")

    # the same refused call in a row ends the run instead of burning the time limit
    CALLS[:] = [("bash", {"command": "python3 -c 1"})] * 40
    bodies.clear()
    folder = work.prepare(
        src, "m", f"http://127.0.0.1:{port}", 16384, "dev", "task", lambda m: None, test="unit", harness="pi"
    )
    r = work.run_job(folder, "task", 1, "dev", "unit", threading.Event(), lambda m: None)
    assert r.startswith(work.NOCHANGE) and work.LOOP_NOTE in r and len(bodies) == work.LOOP, (r, len(bodies))
    print("pi loop PASS")
server.shutdown()

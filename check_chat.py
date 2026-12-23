import check_support

check_support.isolate()
import asyncio
import tempfile
import sys
import json
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager
import core
import work
import projects
import chatlog
from textual.widgets import TabbedContent

seen = []
script = {"mode": "answer"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        chunks = [{"reasoning_content": "хм "}] * 30
        if script["mode"] == "answer":
            chunks += [{"content": "При"}, {"content": "вет"}]
        for i, d in enumerate(chunks):
            fin = "length" if script["mode"] == "think" and i == len(chunks) - 1 else None
            self.wfile.write(
                b"data: " + json.dumps({"choices": [{"delta": d, "finish_reason": fin}]}).encode() + b"\n\n"
            )
        self.wfile.write(b"data: [DONE]\n\n")


class FakeServer:
    active = (Path("e.exe"), Path("model.gguf"), "p")
    log = None

    def alive(self):
        return True

    def stop(self):
        pass


async def main(t):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    core.URL = f"http://127.0.0.1:{srv.server_address[1]}"
    manager.STATE = core.STATE = t / "state.json"
    core.DB = t / "db"
    work.PREF = t / "prefs"
    work.RUNS = t / "jobs"
    core.CFG["cache"] = str(t / "cache")
    core.CFG["server"] = str(t / "llama-server.exe")
    projects.state_path = lambda: t / "last.json"
    app = manager.Manager()
    async with app.run_test(size=(122, 45)) as p:
        await p.pause(0.3)
        app.s = FakeServer()
        app.limit = 32768
        w = app.w
        w("prompt").value = "Привет"
        await app.chat()
        assert app.dialog[-1] == {"role": "assistant", "content": "Привет"}, app.dialog
        assert (
            seen[-1]["chat_template_kwargs"] == {"enable_thinking": True}
            and seen[-1]["max_tokens"] == 8192
            and seen[-1]["thinking_budget_tokens"] == 6144
        ), seen[-1]
        assert all("хм" not in m["content"] for m in app.dialog)
        script["mode"] = "think"
        w("prompt").value = "Сложный вопрос"
        app.lastmsg = ""
        await app.chat()
        assert "размышления" in app.lastmsg and len(app.dialog) == 2, app.lastmsg
        script["mode"] = "answer"
        w("nothink").value = True
        w("prompt").value = "Быстро"
        await app.chat()
        assert (
            seen[-1]["chat_template_kwargs"] == {"enable_thinking": False}
            and seen[-1]["max_tokens"] == 1024
            and "thinking_budget_tokens" not in seen[-1]
        )
        assert app.dialog[-1]["content"] == "Привет" and len(app.dialog) == 4
        print("chat PASS")
        # The dialog is in chat.json; the next start shows it and the model sees it.
        assert len(chatlog.load()) == 4
        # The window keeps its start for three questions in a row (five at first), then moves by six messages: the server's cache stays valid.
        d = [{"role": ("user", "assistant")[i % 2], "content": str(i)} for i in range(30)]
        starts = [chatlog.window(d[:n])[0]["content"] for n in range(2, 31, 2)]
        assert starts == ["0"] * 5 + ["6"] * 3 + ["12"] * 3 + ["18"] * 3 + ["24"], starts
        assert all(6 <= len(chatlog.window(d[:n])) <= 11 for n in range(6, 31)) and chatlog.window(d[:4]) == d[:4]
    app = manager.Manager()
    proj = t / "proj"
    (proj / "src").mkdir(parents=True)
    (proj / "node_modules").mkdir()
    (proj / "src" / "calc.py").write_text("def add(a,b):\n    return a-b\n", encoding="utf8")
    (proj / ".env").write_text("TOKEN=1")
    (proj / "secrets.json").write_text("{}")
    (proj / "node_modules" / "x.js").write_text("x")
    (proj / "big.py").write_text("x=1\n" * 5000, encoding="utf8")
    (proj / "img.bin").write_bytes(b"\0\1\2")
    async with app.run_test(size=(122, 45)) as p:
        await p.pause(0.3)
        app.s = FakeServer()
        app.limit = 4096
        w = app.w
        w("src").value = str(proj)
        app.query_one(TabbedContent).active = "chat"
        for _ in range(30):
            await p.pause(0.1)
            if w("chatfile")._options[1:]:
                break
        # A log of a hidden tab is drawn once the tab is shown.
        assert len(app.dialog) == 4 and "Привет" in "".join(map(str, w("messages").lines)), w("messages").lines
        names = [v for _, v in w("chatfile")._options[1:]]
        assert names == ["big.py", "src/calc.py"], names
        # Choosing files adds them to the question; the list is cleared after it is sent.
        w("chatfile").value = "src/calc.py"
        await p.pause(0.2)
        w("chatfile").value = "src/calc.py"
        await p.pause(0.2)
        assert app.chat_picked == ["src/calc.py"] and w("chatpicked").display and w("chatfile").is_blank(), (
            app.chat_picked
        )
        w("prompt").value = "Где ошибка?"
        await app.chat()
        last = seen[-1]["messages"][-1]["content"]
        assert "return a-b" in last and "Где ошибка?" in last and "src/calc.py" in last, last
        assert len(seen[-1]["messages"]) == 5 and seen[-1]["messages"][0]["content"] == "Привет"
        assert "[src/calc.py] Где ошибка?" in "".join(map(str, w("messages").lines))
        assert app.chat_picked == [] and not w("chatpicked").display
        # A follow-up without a file keeps the newest file.
        w("prompt").value = "А как исправить?"
        await app.chat()
        assert any("return a-b" in m["content"] for m in seen[-1]["messages"])
        # Two files: the small one goes whole, the large one is cut to the rest of the budget; the older file is named.
        for rel in ("big.py", "src/calc.py"):
            w("chatfile").value = rel
            await p.pause(0.2)
        assert app.chat_picked == ["big.py", "src/calc.py"], app.chat_picked
        w("prompt").value = "Как они связаны?"
        await app.chat()
        sent = seen[-1]["messages"]
        last = sent[-1]["content"]
        assert "Файл big.py (начало)" in last, last[:200]
        assert "return a-b" in last and len(last) < 7000 and "big.py" in app.lastmsg and "calc.py" not in app.lastmsg, (
            app.lastmsg
        )
        assert sum("return a-b" in m["content"] for m in sent) == 1 and any(
            "Раньше были приложены файлы: src/calc.py" in m["content"] for m in sent
        )
        assert "[big.py, src/calc.py] Как они связаны?" in "".join(map(str, w("messages").lines))
        # «Убрать файлы» empties the list; more than ten files are refused.
        w("chatfile").value = "big.py"
        await p.pause(0.2)
        await app.dispatch("chatunpick")
        assert app.chat_picked == [] and not w("chatunpick").display
        try:
            chatlog.attach(proj, ["big.py"] * 11, "?", 1000)
            raise AssertionError("11 files")
        except ValueError:
            pass
        # A saved chat of the earlier format with one 'file' is shown and sent as before.
        old = [{"role": "user", "content": "Файл a.py:\n```\nx\n```\n\nq", "file": "a.py", "question": "q"}]
        assert chatlog.shown(old[0]).endswith("[a.py] q") and chatlog.sendable(old)[0]["content"] == old[0]["content"]
        # A path outside the project or a secret is refused.
        for bad in ("../x.py", ".env"):
            try:
                chatlog.attach(proj, bad, "?", 1000)
                raise AssertionError(bad)
            except (ValueError, OSError):
                pass
        assert len(chatlog.load()) == 10
        await app.dispatch("clear")
        assert not chatlog.PATH.exists() and app.dialog == []
        print("saved chat PASS")
    srv.shutdown()


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d)))

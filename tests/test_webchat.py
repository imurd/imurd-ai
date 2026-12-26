"""imurd's chat page: served by llama-server with --path, its settings in config.js, its libraries kept whole, the old
chat of llama.cpp back with "webchat": "llama"."""

import hashlib
import json
import re
from pathlib import Path

import pytest

import docsearch
import router
import webchat


def test_the_page_is_copied_with_the_settings_of_this_start(monkeypatch, tmp_path):
    monkeypatch.setattr(webchat.core, "HOME", tmp_path)
    monkeypatch.setattr(webchat.i18n, "LANG", "en")
    (tmp_path / "webchat-page").mkdir()
    (tmp_path / "webchat-page" / "old.js").write_text("left from an older version")
    monkeypatch.setitem(webchat.core.CFG, "exa_key", " key-1 ")
    folder = webchat.prepare("Qwen4 35B", "Answer in the person's language.", " (photo)", web=True)
    assert (
        folder == tmp_path / "webchat-page" and (folder / "index.html").is_file() and not (folder / "old.js").exists()
    )
    text = (folder / "config.js").read_text(encoding="utf8")
    assert text.startswith("window.IMURD = ") and text.rstrip().endswith(";")
    assert json.loads(text[len("window.IMURD = ") :].rstrip().rstrip(";")) == {
        "lang": "en",
        "system": "Answer in the person's language.",
        "model": "Qwen4 35B",
        "photo": " (photo)",
        "web": True,
        "exaKey": "key-1",
        "embed": None,
    }


def test_the_page_s_source_survives_a_home_in_the_program_folder(monkeypatch):
    """The home folder is the program's own by default: the copy must not land on the source and remove it."""
    monkeypatch.setattr(webchat.core, "HOME", webchat.SOURCE.parent)
    # The program folder may hold a real webchat-page from a start of imurd: only the source must not go.
    monkeypatch.setattr(
        webchat.shutil, "rmtree", lambda path: path == webchat.SOURCE and pytest.fail("removed the source")
    )
    monkeypatch.setattr(webchat.shutil, "copytree", lambda src, dst: None)
    monkeypatch.setattr(webchat.core.Path, "write_bytes", lambda self, data: None)
    assert webchat.prepare("m", "", " (photo)") != webchat.SOURCE


@pytest.mark.parametrize("setting, ours", [(None, True), ("imurd", True), ("llama", False), ("LLAMA", False)])
def test_the_old_chat_comes_back_with_a_setting(monkeypatch, setting, ours):
    monkeypatch.setattr(webchat.core, "CFG", {} if setting is None else {"webchat": setting})
    assert webchat.wanted() is ours


def test_the_router_serves_the_page_in_place_of_llama_s_chat(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(router.core, "HOME", tmp_path)
    monkeypatch.setattr(router.core, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(router.subprocess, "Popen", lambda args, **kw: seen.update(args=args) or object())
    monkeypatch.setattr(router.children, "bind", lambda proc: None)
    with router.socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(router.core, "PORT", s.getsockname()[1])
    page = tmp_path / "webchat"
    router.Router().start(tmp_path / "llama-server.exe", [], router.chat_settings(True), page)
    args = seen["args"]
    # The settings of llama.cpp's chat mean nothing when its page is not served.
    assert args[args.index("--path") + 1] == str(page) and "--webui-config" not in args


def test_the_search_server_embeds_on_the_processor_beside_the_chat():
    """Its own port and no video memory: the chat model keeps the card; pooling "last" as Qwen3-Embedding asks."""
    args = docsearch.args(Path("llama-server.exe"), Path("e.gguf"))
    assert args[args.index("--port") + 1] == str(router.core.PORT + 1)
    assert args[args.index("-ngl") + 1] == "0" and args[args.index("--pooling") + 1] == "last" and "--embedding" in args


def test_the_search_model_is_not_a_chat_model(tmp_path):
    assert docsearch.FILE.lower().startswith(router.core.AUXILIARY)


def test_without_its_model_the_chat_opens_without_search(monkeypatch):
    monkeypatch.setattr(docsearch, "model", lambda: None)
    assert docsearch.Server().start(Path("llama-server.exe")) is False


def test_every_file_the_page_loads_is_there():
    html = (webchat.SOURCE / "index.html").read_text(encoding="utf8")
    files = re.findall(r'(?:src|href)="([^":]+)"', html)
    assert "app.js" in files and "vendor/marked.js" in files
    # config.js is written at each start, the rest comes with the program.
    assert [f for f in files if f != "config.js" and not (webchat.SOURCE / f).is_file()] == []


def test_the_libraries_are_the_files_their_list_names():
    """vendor/README.md pins each library by SHA-256: a file changed by hand, or half copied, fails here."""
    table = (webchat.SOURCE / "vendor" / "README.md").read_text(encoding="utf8")
    rows = re.findall(r"^\| (\S+\.(?:js|css)) \|.*\| ([0-9a-f]{64}) \|$", table, re.M)
    assert len(rows) == 7
    for name, digest in rows:
        assert hashlib.sha256((webchat.SOURCE / "vendor" / name).read_bytes()).hexdigest() == digest, name


def test_every_element_the_script_looks_up_is_on_the_page():
    """app.js finds its elements by id: one missing from index.html breaks the page at its start."""
    script = (webchat.SOURCE / "app.js").read_text(encoding="utf8")
    page = (webchat.SOURCE / "index.html").read_text(encoding="utf8")
    used = set(re.findall(r'\$\("([\w-]+)"\)', script)) | set(re.findall(r'\["([\w-]+)", "\w+"\]', script))
    assert used and sorted(i for i in used if f'id="{i}"' not in page) == []

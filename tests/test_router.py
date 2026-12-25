"""Several models behind one llama-server: the preset the chat's list is made from."""

from pathlib import Path

import pytest

import router


@pytest.mark.parametrize(
    "args, lines",
    [
        (["-c", "32768"], ["ctx-size = 32768"]),
        (
            ["-ctk", "q8_0", "-ctv", "q8_0", "-fa", "on"],
            ["cache-type-k = q8_0", "cache-type-v = q8_0", "flash-attn = on"],
        ),
        (["--moe-cache-fit"], ["moe-cache-fit = true"]),
        (["--fit", "on", "--moe-cache-fit", "-t", "8"], ["fit = on", "moe-cache-fit = true", "threads = 8"]),
        (["-ngl", "-1"], ["gpu-layers = -1"]),
        (["--spec-type", "draft-mtp,ngram-mod"], ["spec-type = draft-mtp,ngram-mod"]),
    ],
)
def test_options(args, lines):
    assert router.options(args) == lines


@pytest.mark.parametrize(
    "name, short",
    [
        ("Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf", "Qwen4 35B A3B · Q4_K_M"),
        ("gemma-4-E4B-it-Q4_0.gguf", "gemma 4 E4B it · Q4_0"),
        ("Qwen3.5-0.8B-Q8_0.gguf", "Qwen3.5 0.8B · Q8_0"),
        ("my-model.gguf", "my model"),
        ("Model-BF16.gguf", "Model · BF16"),
    ],
)
def test_short_name(name, short):
    assert router.short_name(name) == short


@pytest.mark.parametrize(
    "name, model_id",
    [
        ("Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf", "Qwen4 35B A3B GSQ RCO Q3_K"),
        ("gemma-4-E4B-it-Q4_0.gguf", "gemma 4 E4B it Q4_0"),
        ("weird]name.gguf", "weird name"),
        ("модель-Q4_K_M.gguf", "Q4_K_M"),
        ("модель.gguf", "model"),
    ],
)
def test_model_id_is_latin(name, model_id):
    # The chat page sends the name in a header: a browser refuses other letters.
    assert router.model_id(Path(name)) == model_id
    model_id.encode("ascii")


def test_tags_say_what_the_model_is_for():
    tags = router.tags(Path("x/Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf"))
    assert "MoE" in tags and "knowledge date not stated (released 12.2026)" in tags
    assert router.tags(Path("gemma-4-E4B-it-Q4_0.gguf"))[-1] == "knowledge to 01.2025"
    for tag in tags:
        tag.encode("ascii")
        assert not set(tag) & set(",;#[]")
    assert router.tags(Path("unknown.gguf")) == []


def test_preset():
    text = router.preset([("A — chat", Path("C:/m/a.gguf"), ["-c", "8192"]), ("B", Path("b.gguf"), [])])
    assert text == "[A — chat]\nmodel = C:\\m\\a.gguf\nctx-size = 8192\n\n[B]\nmodel = b.gguf\n" or text.startswith(
        "[A — chat]\nmodel = C:/m/a.gguf\nctx-size = 8192\n\n[B]"
    )


@pytest.mark.parametrize(
    "name, text",
    [
        ("gemma-4-E4B-it-Q4_0.gguf", "знания до 01.2025"),
        ("gemma-3-1b-it-Q4_K_M.gguf", "знания до 08.2024"),
        ("gpt-oss-20b-MXFP4.gguf", "знания до 06.2024"),
        ("Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf", "дата знаний не указана, выпуск 12.2026"),
        ("Qwen3.5-0.8B-Q8_0.gguf", "дата знаний не указана, выпуск 03.2026"),
        ("my-model.gguf", None),
    ],
)
def test_knowledge(name, text):
    assert router.hardware.knowledge(name) == text


def test_load_stops_waiting_when_the_model_failed(monkeypatch):
    data = {"data": [{"id": "M — note", "status": {"value": "unloaded", "failed": True, "exit_code": 1}}]}
    monkeypatch.setattr(router.core, "api", lambda path, body, timeout: data)
    monkeypatch.setattr(router.time, "sleep", lambda s: pytest.fail("waited"))
    with pytest.raises(RuntimeError, match="M$"):
        router.load("M — note")


LOG = """0.00.5 I srv          load: spawning server instance with name=A on port 1111
[1111] 0.18 I srv    load_model: initializing, n_slots = 1, n_ctx_slot = 32768, kv_unified = 'false'
[1111] 1.59 I slot      release: id  0 | task 0 | stop processing: n_tokens = 1200, truncated = 0
[1111] 2.10 I slot      release: id  0 | task 1 | stop processing: n_tokens = {used}, truncated = {cut}
"""


@pytest.mark.parametrize("used, cut", [(28000, 0), (31000, 1)])
def test_context_use_follows_the_last_answer(tmp_path, used, cut):
    log = tmp_path / "router.log"
    log.write_text(LOG.format(used=used, cut=cut), encoding="utf8")
    assert router.context_use(log) == {"name": "A", "used": used, "ctx": 32768, "cut": bool(cut)}


def test_context_use_of_the_model_loaded_last(tmp_path):
    log = tmp_path / "router.log"
    text = LOG.format(used=30000, cut=1) + "0.3 I srv load: spawning server instance with name=B on port 2222\n"
    log.write_text(text, encoding="utf8")
    # The new model has answered nothing yet: no number, not the old model's.
    assert router.context_use(log) is None
    log.write_text(
        text
        + "[2222] 0.1 I srv load_model: initializing, n_slots = 1, n_ctx_slot = 16384, kv_unified = 'false'\n"
        + "[2222] 0.2 I slot release: id  0 | task 0 | stop processing: n_tokens = 500, truncated = 0\n",
        encoding="utf8",
    )
    assert router.context_use(log) == {"name": "B", "used": 500, "ctx": 16384, "cut": False}
    assert router.context_use(tmp_path / "missing.log") is None


def test_context_use_counts_a_refused_request(tmp_path):
    log = tmp_path / "router.log"
    refused = (
        "[1111] 2.38 E srv    send_error: task id = 3514, error: request (42635 tokens) exceeds the available "
        "context size (32768 tokens), try increasing it\n"
    )
    log.write_text(LOG.format(used=9872, cut=0) + refused, encoding="utf8")
    assert router.context_use(log)["cut"] is True


@pytest.mark.parametrize("web", [True, False])
def test_chat_settings_offer_exa(web):
    import json

    settings = router.chat_settings(web)
    servers = json.loads(settings["mcpServers"])
    assert settings["enableMcp"] is True
    assert servers == [{"id": "exa", "name": "Exa", "url": "https://mcp.exa.ai/mcp", "enabled": web}]


def test_router_passes_chat_settings(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(router.core, "HOME", tmp_path)
    monkeypatch.setattr(router.core, "LOGS", tmp_path / "logs")
    monkeypatch.setattr(router.subprocess, "Popen", lambda args, **kw: seen.update(args=args) or object())
    monkeypatch.setattr(router.children, "bind", lambda proc: None)
    # A free port: the person's own server may hold 8080 while the tests run.
    with router.socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        monkeypatch.setattr(router.core, "PORT", s.getsockname()[1])
    server = router.Router()
    server.start(tmp_path / "llama-server.exe", [], router.chat_settings(True))
    args = seen["args"]
    assert "mcp.exa.ai" in args[args.index("--webui-config") + 1]
    server.start(tmp_path / "llama-server.exe", [])
    assert "--webui-config" not in seen["args"]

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


@pytest.mark.parametrize(
    "args, text",
    [
        (["llama-server.exe", "--models-preset", "{home}/models.ini"], "другом окне"),
        (["C:/x/llama-server.exe", "-m", "a.gguf"], "другим llama-server"),
        (["nginx.exe"], "другой программой"),
    ],
)
def test_busy_says_who_holds_the_port(monkeypatch, tmp_path, args, text):
    import psutil

    monkeypatch.setattr(router.core, "HOME", tmp_path)
    conn = type("C", (), {"laddr": type("A", (), {"port": 8080})(), "status": psutil.CONN_LISTEN, "pid": 7})()
    monkeypatch.setattr(psutil, "net_connections", lambda kind: [conn])
    proc = type("P", (), {"cmdline": lambda self: [a.format(home=tmp_path) for a in args]})()
    monkeypatch.setattr(psutil, "Process", lambda pid: proc)
    assert text in router.busy(8080)

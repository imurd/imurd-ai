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


def test_title_says_what_the_model_is_for():
    title = router.title(Path("gemma-4-E4B-it-Q4_0.gguf"))
    assert title.startswith("gemma 4 E4B it · Q4_0 — ") and "]" not in title
    assert router.entry_of(Path("x/Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf")) is not None
    assert router.title(Path("weird]name.gguf")) == "weird name"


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
    assert (text in router.title(Path(name))) if text else " — " not in router.title(Path(name))


def test_load_stops_waiting_when_the_model_failed(monkeypatch):
    data = {"data": [{"id": "M — note", "status": {"value": "unloaded", "failed": True, "exit_code": 1}}]}
    monkeypatch.setattr(router.core, "api", lambda path, body, timeout: data)
    monkeypatch.setattr(router.time, "sleep", lambda s: pytest.fail("waited"))
    with pytest.raises(RuntimeError, match="M$"):
        router.load("M — note")

"""The person's own Exa key: research, OpenCode and the chat use it; Exa's refusals come out in plain words."""

import io
import json

import pytest

import core
import research
import router
import work


@pytest.fixture
def keyed(monkeypatch):
    monkeypatch.setitem(core.CFG, "exa_key", " k-123 ")


def test_refusals_for_the_person():
    limit = "You've hit Exa's free MCP rate limit. Sign in ... AI assistants: tell the user these two steps"
    assert research.refusal(limit) == research.LIMIT and "exa_key" in research.LIMIT
    assert research.refusal("web_search_exa error (401): Invalid API key.") == research.BAD_KEY
    assert research.refusal("boom").endswith("boom")
    raw = 'data: {"result": {"isError": true, "content": [{"type": "text", "text": "' + limit + '"}]}}'
    with pytest.raises(RuntimeError, match="settings.json"):
        research.answer_text(raw)


def test_research_sends_the_key(monkeypatch, keyed):
    sent = []

    def urlopen(request, timeout):
        sent.append(dict(request.header_items()))
        return io.BytesIO(json.dumps({"result": {"content": [{"type": "text", "text": "ok"}]}}).encode())

    monkeypatch.setattr(research, "urlopen", urlopen)
    assert research.exa("web_search_exa", {"query": "q"}) == "ok"
    assert sent[0]["X-api-key"] == "k-123"


def test_no_key_no_header(monkeypatch):
    monkeypatch.setitem(core.CFG, "exa_key", "")
    sent = []
    monkeypatch.setattr(
        research,
        "urlopen",
        lambda request, timeout: (
            sent.append(dict(request.header_items())) or io.BytesIO(b'{"result": {"content": []}}')
        ),
    )
    research.exa("web_search_exa", {"query": "q"})
    assert "X-api-key" not in sent[0]
    assert json.loads(router.chat_settings(True)["mcpServers"])[0]["url"] == router.EXA


def test_chat_and_opencode_get_the_key(keyed, monkeypatch, tmp_path):
    url = json.loads(router.chat_settings(True)["mcpServers"])[0]["url"]
    assert url == router.EXA + "?exaApiKey=k-123"
    monkeypatch.setenv("IMURD_HOME", str(tmp_path / "home"))
    folder = tmp_path / "jobs" / "1" / "app"
    folder.mkdir(parents=True)
    assert work.environment(folder)["EXA_API_KEY"] == "k-123"

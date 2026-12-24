"""The research pipeline without the network: Exa's replies parsed, one fresh request per page, the report."""

import pytest

import research

EXA_REPLY = (
    "event: message\n"
    'data: {"result":{"content":[{"type":"text","text":"Title: A\\nURL: https://a.example/x\\nPublished: '
    "2026-12-20T10:00:00Z\\nAuthor: N/A\\nHighlights:\\nfirst page text\\n\\n---\\n\\nTitle: B\\nURL: "
    'https://b.example\\nPublished: N/A\\nHighlights:\\nsecond"}]}}\n'
)


def test_exa_results_are_parsed():
    found = research.results(research.answer_text(EXA_REPLY))
    assert found == [
        {"url": "https://a.example/x", "title": "A", "published": "2026-12-20", "text": "first page text"},
        {"url": "https://b.example", "title": "B", "published": "", "text": "second"},
    ]


def test_exa_error_is_raised():
    with pytest.raises(RuntimeError):
        research.answer_text('data: {"jsonrpc":"2.0","id":1,"error":{"code":-32000,"message":"rate limited"}}\n')


def test_each_page_in_its_own_request_then_one_report():
    sources = research.results(research.answer_text(EXA_REPLY)) + [
        {"url": "https://c.example", "title": "C", "published": "", "text": "off topic"}
    ]
    pages = {"https://a.example/x": "A" * 500, "https://b.example": "", "https://c.example": "off topic"}
    asked = []

    def ask(messages, tokens):
        text = messages[0]["content"]
        asked.append(text)
        if "search queries" in text:
            return '1. first query\n2. "second query"'
        if "Notes from web pages" in text:
            return "Short answer [1]."
        return research.NOTHING if "off topic" in text else "- fact"

    def read(url, limit):
        assert limit == 200
        return pages[url]

    searched = []
    find = lambda q, n: searched.append(q) or (sources if q == "first query" else sources[1:])
    text = research.run("q?", ask, 100, find=find, read=read)
    assert searched == ["first query", "second query"]
    asked = asked[1:]
    # A page longer than the budget is cut; an empty fetch falls back to Exa's highlights; a page found by both
    # queries is read once.
    assert "A" * 200 in asked[0] and "A" * 201 not in asked[0]
    assert "second" in asked[1]
    assert len(asked) == 4 and "[1] A" in asked[3] and "[2] B" in asked[3] and "C (" not in asked[3]
    assert text.startswith("# q?\n") and "Short answer [1]." in text
    assert "1. [A](https://a.example/x) — 2026-12-20" in text and "2. [B](https://b.example)\n" in text
    assert "c.example" not in text


def test_nothing_found_is_an_error():
    with pytest.raises(RuntimeError):
        research.run(
            "q",
            lambda m, t: research.NOTHING,
            100,
            find=lambda q, n: [{"url": "u", "title": "t", "published": "", "text": "x"}],
            read=lambda u, n: "x",
        )
    with pytest.raises(RuntimeError):
        research.run("q", lambda m, t: "", 100, find=lambda q, n: [], read=lambda u, n: "")


def test_queries_fall_back_to_the_question():
    assert research.queries(lambda m, t: "", "вопрос") == ["вопрос"]
    assert research.queries(lambda m, t: "- a\n- b\n- c", "вопрос") == ["a", "b"]


def test_sources_take_turns_between_queries():
    lists = {
        "one": [{"url": u, "title": u, "published": "", "text": "x"} for u in "abc"],
        "two": [{"url": u, "title": u, "published": "", "text": "x"} for u in "dae"],
    }
    read = []
    ask = lambda m, t: "one\ntwo" if "search queries" in m[0]["content"] else "- fact"
    research.run("q", ask, 100, count=4, find=lambda q, n: lists[q], read=lambda u, n: read.append(u) or "x")
    assert read == ["a", "d", "b", "c"]


def test_no_internet_is_one_sentence(monkeypatch):
    def refuse(request, timeout):
        raise OSError("[WinError 10061] refused")

    monkeypatch.setattr(research, "urlopen", refuse)
    with pytest.raises(RuntimeError, match="интернет"):
        research.search("x", 2)

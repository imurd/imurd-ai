"""Research a question on the web with the local model: Exa finds the pages and gives their text, the model turns each
page into notes in a fresh request, and one last request writes research.md from the notes. Each request sees one page,
so a long research never overflows the window, which is where one agent session on a 32K window failed."""

import json
import re
from datetime import date
from urllib.request import Request, urlopen

import core
from i18n import tr

EXA = "https://mcp.exa.ai/mcp"
NOTHING = "NOTHING"


def key():
    """The person's own Exa key from settings.json "exa_key": free, without a card, past the limit of keyless calls."""
    return str(core.CFG.get("exa_key") or "").strip()


def exa(tool, arguments, timeout=60):
    """The text of one call of Exa's MCP tool. Exa needs no key for these two tools, but limits calls without one."""
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}
    # Exa refuses Python's own User-Agent with 403.
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": "imurd-ai",
    }
    if key():
        headers["x-api-key"] = key()
    request = Request(EXA, json.dumps(body).encode(), headers)
    try:
        with urlopen(request, timeout=timeout) as r:
            raw = r.read().decode("utf8", errors="replace")
    except OSError as e:
        # Without the internet: one plain sentence, not the socket error.
        raise RuntimeError(tr("Нет связи с поиском Exa: для исследования нужен интернет.")) from e
    return answer_text(raw)


LIMIT = tr(
    "Бесплатный лимит поиска Exa исчерпан. Подождите несколько минут или впишите свой ключ Exa в settings.json: "
    '"exa_key": "…". Ключ бесплатный и без карты: dashboard.exa.ai/api-keys.'
)
BAD_KEY = tr('Ключ Exa не подошёл: проверьте "exa_key" в settings.json. Новый ключ: dashboard.exa.ai/api-keys.')


def refusal(text):
    """Exa's refusal for the person: its own text is written for AI assistants, in English."""
    if re.search(r"rate limit|\b429\b", text, re.I):
        return LIMIT
    if re.search(r"\b401\b|invalid api key", text, re.I):
        return BAD_KEY
    return tr("Поиск Exa: ") + text[:300]


def answer_text(raw):
    """The reply is a JSON body or server-sent events with one: the text parts of its result."""
    for chunk in [raw, *[line[5:].strip() for line in raw.splitlines() if line.startswith("data:")]]:
        try:
            reply = json.loads(chunk)
        except ValueError:
            continue
        if "error" in reply:
            raise RuntimeError(refusal(str(reply["error"].get("message", reply["error"]))))
        result = reply.get("result", {})
        if result.get("isError"):
            raise RuntimeError(refusal(" ".join(c.get("text", "") for c in result.get("content", []))))
        return "\n".join(c.get("text", "") for c in result.get("content", []) if c.get("type") == "text")
    raise RuntimeError(tr("Поиск Exa ответил непонятно."))


def results(text):
    """Exa's result list: blocks split by '---', each with Title:, URL:, Published: and the page's highlights."""
    found = []
    for block in re.split(r"\n\s*---\s*\n", text):
        url = re.search(r"^URL:\s*(\S+)", block, re.M)
        if not url:
            continue
        title = re.search(r"^Title:\s*(.+)$", block, re.M)
        published = re.search(r"^Published:\s*(.+)$", block, re.M)
        body = re.split(r"^(?:Highlights|Text|Summary):\s*$", block, maxsplit=1, flags=re.M)
        found.append(
            {
                "url": url[1],
                "title": title[1].strip() if title else url[1],
                "published": published[1].strip()[:10] if published and published[1].strip() != "N/A" else "",
                "text": body[1].strip() if len(body) > 1 else "",
            }
        )
    return found


def search(question, count):
    return results(exa("web_search_exa", {"query": question, "numResults": count}))


def fetch(url, limit):
    """The page as markdown, at most limit characters."""
    return exa("web_fetch_exa", {"urls": [url], "maxCharacters": limit})


def chat(model, messages, max_tokens):
    data = core.api(
        "/v1/chat/completions",
        dict(
            model=model,
            messages=messages,
            temperature=0.2,
            max_tokens=max_tokens,
            chat_template_kwargs={"enable_thinking": False},
        ),
        300,
    )
    return (data["choices"][0]["message"].get("content") or "").strip()


def queries(ask, question):
    """Up to two web search queries for the question, in English: a person's question, in Russian say, finds general
    pages; agents write their own queries first, and so does this."""
    reply = ask(
        [
            {
                "role": "user",
                "content": (
                    f"Question: {question}\n\nWrite two different web search queries, in English, that find "
                    "pages answering this question: specific words, names and the year if it matters. "
                    "One query per line, nothing else."
                ),
            }
        ],
        100,
    )
    found = [line.strip().strip("-*0123456789.\"' ").strip() for line in reply.splitlines()]
    return [q for q in found if q][:2] or [question]


def notes(ask, question, page, source):
    reply = ask(
        [
            {
                "role": "user",
                "content": (
                    f"Question: {question}\n\nBelow is a web page: {source['title']} ({source['url']}"
                    + (f", published {source['published']}" if source["published"] else "")
                    + ").\nWrite the facts from it that help answer the question, as short bullet points with "
                    "numbers, names, versions and dates as the page gives them. Nothing that is not on the page. "
                    f"If the page has nothing on the question, reply with one word: {NOTHING}.\n\n---\n{page}"
                ),
            }
        ],
        700,
    )
    return "" if reply.strip().strip(".").upper() == NOTHING else reply


def report(ask, question, found):
    listed = "\n\n".join(f"[{i}] {s['title']} ({s['url']})\n{n}" for i, (s, n) in enumerate(found, 1))
    return ask(
        [
            {
                "role": "user",
                "content": (
                    f"Question: {question}\n\nNotes from web pages, numbered by source:\n\n{listed}\n\n"
                    "Write the answer from these notes only, in the language of the question, as markdown without a "
                    "title: first a short answer in 2-4 sentences, then the details as bullet points, each ending "
                    "with its source number like [2], then a line on what the sources disagree on or do not say. "
                    "Prefer newer sources when they disagree. Use only the language of the question: no words in "
                    "other languages or scripts except names and terms."
                ),
            }
        ],
        1500,
    )


def run(question, ask, ctx, count=4, update=lambda text: None, find=search, read=fetch):
    """research.md for the question. ask(messages, max_tokens) -> text is the model. A page gets about half of the
    window (two characters per token of it), leaving room for the request and the notes."""
    update(tr("Составляю поисковые запросы"))
    lists = []
    for query in queries(ask, question):
        update(tr("Ищу: {q}", q=query))
        lists.append(find(query, count))
    # In turns: the best of each query first, then the next ones; a page found twice once; count pages at most.
    sources, seen = [], set()
    for rank in range(count):
        for found in lists:
            if rank < len(found) and found[rank]["url"] not in seen:
                seen.add(found[rank]["url"])
                sources.append(found[rank])
    sources = sources[:count]
    if not sources:
        raise RuntimeError(tr("Поиск ничего не нашёл."))
    found = []
    for i, source in enumerate(sources, 1):
        update(tr("Читаю {i} из {n}: {title}", i=i, n=len(sources), title=source["title"][:60]))
        try:
            page = read(source["url"], ctx * 2) or source["text"]
        except (OSError, RuntimeError):
            page = source["text"]
        if not page.strip():
            continue
        page = page[: ctx * 2]
        written = notes(ask, question, page, source)
        if written:
            found.append((source, written))
    if not found:
        raise RuntimeError(tr("На найденных страницах нет ответа на вопрос."))
    update(tr("Пишу итог по {n} источникам", n=len(found)))
    text = report(ask, question, found)
    listing = "\n".join(
        f"{i}. [{s['title']}]({s['url']})" + (f" — {s['published']}" if s["published"] else "")
        for i, (s, _) in enumerate(found, 1)
    )
    return (
        f"# {question}\n\n"
        + tr("Исследование imurd AI от {day}: поиск Exa, выводы локальной модели.", day=date.today().isoformat())
        + f"\n\n{text}\n\n## "
        + tr("Источники")
        + f"\n\n{listing}\n"
    )

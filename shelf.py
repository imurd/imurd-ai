"""Which models to show for this computer: the ones on the disk and up to ten in all, ranked for its memory.

Candidates come from the catalog (measured), and from ggml-org on Hugging Face, the conversions made by the authors
of llama.cpp: fetched in the background, kept a day in HOME/ggml-org.json, left out when there is no network.
A model on the disk is marked when a newer one of its family, at least as large, is on the disk too."""

import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import core
import hardware
import hub
import updates

TOP = 10
CACHE_HOURS = 24
# Repositories of ggml-org that hold no chat model.
NOT_CHAT = re.compile(r"embed|rerank|whisper|tts|ocr|vad|clip|bert|t5|mmproj|draft|lora", re.I)
FAMILIES = (
    ("qwen", r"qwen"),
    ("gemma", r"gemma"),
    ("gpt-oss", r"gpt-oss"),
    ("llama", r"llama"),
    ("mistral", r"mistral|ministral|devstral"),
)


def cache_path():
    return core.HOME / "ggml-org.json"


def ggml_org(limit=15):
    """Default files (Q4_K_M or the nearest) of the most downloaded chat repositories of ggml-org, as entries."""
    query = [("author", "ggml-org"), ("filter", "gguf"), ("sort", "downloads"), ("limit", str(limit * 3))]
    query += [("expand[]", k) for k in ("gguf", "gated", "downloads", "pipeline_tag", "cardData")]
    rows = [hub.summary(m) for m in updates.info(hub.API + "?" + urlencode(query))]
    rows = [r for r in rows if not r["gated"] and not NOT_CHAT.search(r["id"]) and r["params"]][:limit]
    out = []
    for r in rows:
        try:
            entry = hub.default(hub.files(r["id"], r["params"]))
        except (OSError, ValueError):
            continue
        if entry:
            out.append(dict(entry, note=""))
    return out


def cached():
    """The entries of ggml-org saved by refresh(), or [] when there are none yet."""
    try:
        data = json.loads(cache_path().read_text(encoding="utf8"))
        return data["entries"] if isinstance(data.get("entries"), list) else []
    except (OSError, ValueError, KeyError, AttributeError):
        return []


def fresh_cache():
    try:
        return time.time() - json.loads(cache_path().read_text(encoding="utf8"))["time"] < CACHE_HOURS * 3600
    except (OSError, ValueError, KeyError, TypeError):
        return False


def refresh():
    """Fetches the ggml-org list when the saved one is older than a day. Quiet: no network means no new list."""
    if fresh_cache():
        return
    try:
        entries = ggml_org()
    except (OSError, ValueError):
        return
    core.save(cache_path(), {"time": time.time(), "entries": entries})


def refresh_in_background():
    thread = threading.Thread(target=refresh, daemon=True)
    thread.start()
    return thread


def entry_for(path):
    """A catalog-like entry for a model file on the disk, so that it is rated like the others."""
    gib = core.model_size(path) / hardware.GIB
    return {"file": Path(path).name, "gib": gib, "active_gib": hub.active(Path(path).name, gib, None)}


def params(name):
    """Billions of parameters in the file name (E4B counts as 4), or None."""
    m = re.search(r"(?<![\w.])[a-z]?(\d+(?:\.\d+)?)b(?![a-z])", name, re.I)
    return float(m[1]) if m else None


def family(name):
    return next((f for f, pattern in FAMILIES if re.search(pattern, name, re.I)), None)


def released(name):
    """The release as YYYY-MM, or None."""
    dates = hardware.knowledge_dates(name)
    return dates[1][3:] + "-" + dates[1][:2] if dates and dates[1] else None


def newer(path, others):
    """The model of others that makes path outdated: same family, released later, about as large: from 0.8 to 2 times.
    A model nine times larger (Qwen4 35B for Qwen3.5 4B) is no replacement on a PC that chose the small one."""
    name = Path(path).name
    mine, when, size = family(name), released(name), params(name)
    if not (mine and when and size):
        return None
    best = None
    for other in others:
        o = Path(other).name
        if other == path or family(o) != mine or not released(o) or not params(o):
            continue
        if (
            released(o) > when
            and size * 0.8 <= params(o) <= size * 2
            and (best is None or released(o) > released(best.name))
        ):
            best = Path(other)
    return best


def rank(item, hw, backend, best):
    """Sort key: the recommended one, then models that fit and are fast (larger first), then slow ones."""
    entry = entry_for(item) if isinstance(item, Path) else item
    fits, fast, _ = hardware.rate(entry, hw, backend)
    return (not (item is best or item == best), not (fits and fast), not fits, -entry["gib"])


def offer(hw, backend, extra=None):
    """(best entry, best path or None, models on the disk in order, entries to download).
    On the disk: all, ranked, the outdated ones last. To download: what fits this PC well, not far below the best,
    up to TOP rows in all (at least 3)."""
    rated, best = hardware.recommend(hw, backend)
    best_path = provision_local(best)
    here = core.models()
    outdated = {p: newer(p, here) for p in here}
    here = sorted(here, key=lambda p: (outdated[p] is not None, rank(p, hw, backend, best_path)))
    names = {p.name.lower() for p in here}
    candidates = [e for e in [*(e for e, *_ in rated), *(cached() if extra is None else extra)]]
    seen, missing = set(), []
    for e in candidates:
        key = Path(e["file"]).name.lower()
        if key in seen or key in names or provision_local(e):
            continue
        # A niche model (security) is reached through its profile, not offered among the downloads for this PC.
        if e.get("niche"):
            continue
        # A model a newer one on the disk replaces is not worth a download: Qwen3.6 35B beside Qwen4 35B.
        if newer(Path(e["file"]), here):
            continue
        seen.add(key)
        fits, fast, _ = hardware.rate(e, hw, backend)
        if fits and fast and e["gib"] >= best["gib"] / 4:
            missing.append(e)
    missing.sort(key=lambda e: rank(e, hw, backend, best))
    return best, best_path, here, outdated, missing[: max(3, TOP - len(here))]


def provision_local(entry):
    import provision

    return provision.local_model(entry) if entry.get("repo") else None

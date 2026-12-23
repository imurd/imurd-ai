"""Models beyond the catalog: GGUF repositories on Hugging Face, from authors who publish working conversions.

A model may come in parts (…-00001-of-00003.gguf): it is offered as one entry with all parts. A projector (mmproj)
of the repository is offered with each model, so that a model which reads pictures gets it. Gated repositories are
left out. The download path (updates.fetch_model) checks SHA-256 and size of every file from the same metadata."""

from i18n import tr
import gguf
import re
from pathlib import Path
from urllib.parse import quote, urlencode
import hardware
import updates

API = "https://huggingface.co/api/models"
# Authors whose GGUF files are made with llama.cpp itself and tested by many people. Anyone else is shown only
# when the person turns the filter off, with a warning.
TRUSTED = ("ggml-org", "unsloth", "bartowski", "lmstudio-community", "Qwen", "google", "mistralai", "microsoft")
SKIP = re.compile(r"(^|/)(mmproj|mtp-|dflash-|dspark-|eagle3-)|(^|[-_.])(bf16|f16|f32)(-\d{5}-of-\d{5})?\.gguf$", re.I)
PART = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)
PROJECTOR = re.compile(r"(^|/)mmproj[^/]*\.gguf$", re.I)
# The projector offered first: F16 is what llama.cpp makes and every build reads; BF16 and F32 are larger or slower.
PROJECTORS = ("f16", "q8_0", "bf16", "f32")
# Quantization: how it is described and which one is offered first.
QUANTS = [
    ("Q4_K_M", tr("обычный выбор")),
    ("Q4_K_S", tr("чуть меньше Q4_K_M")),
    ("Q4_0", tr("обычный выбор, быстрее на процессоре")),
    ("MXFP4", tr("родной формат модели")),
    ("Q5_K_M", tr("точнее, больше")),
    ("Q5_K_S", tr("точнее, больше")),
    ("Q6_K", tr("почти без потерь, больше")),
    ("Q8_0", tr("почти без потерь, вдвое больше Q4")),
    ("Q3_K_M", tr("для слабых ПК, ошибается чаще")),
    ("Q3_K_S", tr("для слабых ПК, ошибается чаще")),
    ("IQ4_XS", tr("меньше Q4_K_M, почти так же точно")),
    ("IQ3_M", tr("для слабых ПК, ошибается чаще")),
    ("IQ3_XXS", tr("для слабых ПК, ошибается чаще")),
    ("IQ2_M", tr("влезает в слабый ПК, ошибается заметно чаще")),
    ("IQ2_XXS", tr("влезает в слабый ПК, ошибается заметно чаще")),
    ("Q2_K", tr("влезает в слабый ПК, ошибается заметно чаще")),
    ("Q2_K_XL", tr("влезает в слабый ПК, ошибается заметно чаще")),
    ("IQ1_M", tr("крайнее сжатие, качество сильно хуже")),
    ("IQ1_S", tr("крайнее сжатие, качество сильно хуже")),
    ("TQ1_0", tr("крайнее сжатие, качество сильно хуже")),
]


def quant(name):
    """(quantization, description) from the file name, or ('', '')."""
    stem = Path(name).stem.upper()
    return next(((q, d) for q, d in QUANTS if re.search(r"(^|[-_.])" + q + r"($|[-_.])", stem)), ("", ""))


def search(text, trusted=True, limit=30):
    """GGUF repositories matching text, most downloaded first. Each: id, params (billions or None), arch,
    license, gated, vision, downloads."""
    query = [("filter", "gguf"), ("sort", "downloads"), ("limit", str(limit * 3 if trusted else limit))]
    if text.strip():
        query.append(("search", text.strip()))
    query += [("expand[]", k) for k in ("gguf", "gated", "downloads", "pipeline_tag", "cardData")]
    rows = []
    for m in updates.info(API + "?" + urlencode(query)):
        repo = m.get("id", "")
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or ".." in repo:
            continue
        if trusted and repo.split("/")[0] not in TRUSTED:
            continue
        rows.append(summary(m))
    return rows[:limit]


def summary(m):
    g = m.get("gguf") or {}
    card = m.get("cardData") or {}
    total = g.get("total")
    return dict(
        id=m["id"],
        params=total / 1e9 if isinstance(total, (int, float)) and total > 0 else None,
        arch=g.get("architecture") or "",
        license=card.get("license_name") or card.get("license") or "",
        gated=bool(m.get("gated")),
        vision=(m.get("pipeline_tag") or card.get("pipeline_tag")) == "image-text-to-text",
        downloads=m.get("downloads") or 0,
    )


def files(repo, params=None):
    """Downloadable files of repo as catalog entries (repo, file, gib, active_gib, note), smallest first."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or ".." in repo:
        raise ValueError(tr("Неизвестный репозиторий"))
    sizes, projectors = {}, {}
    for item in updates.info(f"{API}/{quote(repo)}/tree/main?recursive=true"):
        path = item.get("path", "")
        size = (item.get("lfs") or {}).get("size") or item.get("size") or 0
        if item.get("type") != "file" or not path.lower().endswith(".gguf") or not size:
            continue
        if not re.fullmatch(r"[\w.-]+(/[\w.-]+)*\.gguf", path) or ".." in path:
            continue
        if PROJECTOR.search(path):
            projectors[path] = size
        elif not SKIP.search(path):
            sizes[path] = size
    out = []
    for path, size in sizes.items():
        m = PART.search(path)
        # The n-gram table alone is not a model: it comes as the last part of one.
        if (m and m[1] != "00001") or path.startswith("ngram/"):
            continue
        files = [path]
        saved = None
        if m:
            # All parts or nothing: a model with a part missing does not start.
            files = [path[: m.start()] + f"-{i:05d}-of-{m[2]}.gguf" for i in range(1, int(m[2]) + 1)]
            if not all(f in sizes for f in files):
                # ISTA-DASLab keeps the n-gram table of Qwen4 once in ngram/ for all quantizations, each named part 1
                # of 2: the table is the last part, saved under the name llama.cpp looks for beside part 1.
                shared = [p for p in sizes if p.startswith("ngram/")]
                if len(shared) != 1 or files[:-1] != [f for f in files if f in sizes]:
                    continue
                saved = files
                files = files[:-1] + shared
            size = sum(sizes[f] for f in files)
        proj = projector(path, projectors)
        gib = size / hardware.GIB
        # The n-gram table is read from disk for a few rows per token: speed counts the weights only.
        # The projector takes memory but is not read for each token of text: speed counts only the weights.
        extra = projectors[proj] / hardware.GIB if proj else 0
        q, d = quant(path)
        note = " · ".join(
            filter(None, [q, d, tr("частей: {files}", files=len(files)) if m else "", tr("+ картинки") if proj else ""])
        )
        out.append(
            dict(
                repo=repo,
                file=path,
                parts=files,
                sizes=[sizes[f] for f in files],
                mmproj=proj,
                gib=round(gib + extra, 2),
                active_gib=round(active(path, gib - (sizes[files[-1]] / hardware.GIB if saved else 0), params), 2),
                note=note,
                **({"saved": saved} if saved else {}),
            )
        )
    return sorted(out, key=lambda e: e["gib"])


# Architectures with tensors llama.cpp reads from disk on demand (gguf.LAZY). Only their headers are worth reading.
LAZY_ARCHS = ("gemma3n", "gemma4", "qwen4exp")


def lazy_gib(entry):
    """GiB of entry that stay on disk while the model runs, from the headers of its files on Hugging Face."""
    total = 0
    for name, size in zip(entry["parts"], entry["sizes"], strict=False):
        url = f"https://huggingface.co/{quote(entry['repo'])}/resolve/main/{quote(name)}"
        total += gguf.remote_lazy(url, size, updates.head)
    return total / hardware.GIB


def projector(model, projectors):
    """The mmproj for model: one from its own folder before one from the root, F16 before the other formats."""
    folder = model.rpartition("/")[0]
    near = [p for p in projectors if p.rpartition("/")[0] == folder] or [p for p in projectors if "/" not in p]
    rank = lambda p: next(
        (i for i, k in enumerate(PROJECTORS) if re.search(r"(^|[-_.])" + k + r"\.gguf$", p, re.I)), len(PROJECTORS)
    )
    return min(near, key=lambda p: (rank(p), projectors[p]), default=None)


def active(name, gib, params):
    """Weights read per token: for MoE (…-35B-A3B) the active share of the file, otherwise the whole file."""
    m = re.search(r"(\d+(?:\.\d+)?)B-A(\d+(?:\.\d+)?)B", name, re.I)
    total = float(m[1]) if m else params
    return gib * float(m[2]) / total if m and total else gib


def default(entries):
    """The file offered first: Q4_K_M, else the first quantization in QUANTS order, else the smallest."""
    order = {q: i for i, (q, _) in enumerate(QUANTS)}
    return min(entries, key=lambda e: (order.get(quant(e["file"])[0], len(order)), e["gib"]), default=None)


def known(build, arch):
    """True when the llama.cpp build names this architecture, False when it does not, None when unknown.
    The names are kept as plain strings in the llama library."""
    if not arch or build is None:
        return None
    lib = next(
        (p for n in ("llama.dll", "libllama.so", "libllama.dylib") for p in [Path(build) / n] if p.is_file()), None
    )
    if lib is None:
        return None
    try:
        data = lib.read_bytes()
    except OSError:
        return None
    return b"\0" + arch.encode() + b"\0" in data


def card(row, entry=None, hw=None, backend=None):
    """What the model can do and what it needs, in a few lines for a person who is not an expert."""
    lines = []
    size = row.get("params")
    if size:
        yes, no = next((y, n) for limit, y, n in hardware.SUITS if size < limit)
        moe = entry and entry["active_gib"] < entry["gib"] * 0.5
        lines += [
            tr("Размер · {size:.1f} млрд параметров", size=size)
            + (tr(" · MoE: на каждый токен читает малую часть весов, быстро и на процессоре") if moe else ""),
            tr("Подходит: {yes}", yes=yes),
            tr("Не стоит: {no}", no=no),
        ]
    if entry:
        need = hardware.resident(entry) * 1.1 + 0.75
        lines.append(
            tr("Нужно ≈{need:.0f} ГиБ памяти (ОЗУ и видеопамять вместе) и ещё 2–3 ГиБ на окно контекста", need=need)
        )
        if entry.get("lazy_gib"):
            lines.append(
                tr(
                    "Ещё {lazy:.1f} ГиБ модель читает с диска по мере надобности: им не нужна память, но нужен быстрый диск (SSD)",
                    lazy=entry["lazy_gib"],
                )
            )
        if hw is not None and backend:
            fits, fast, why = hardware.rate(entry, hw, backend)
            lines.append(
                tr("На этом ПК: ")
                + (tr("подходит") if fits and fast else tr("поместится, но медленно") if fits else tr("не поместится"))
                + f" · {why}"
            )
        q, d = quant(entry["file"])
        if q:
            lines.append(tr("Квант {q} · {d}", q=q, d=d))
    if entry and entry.get("mmproj"):
        lines.append(
            tr("Понимает картинки: вместе с моделью скачается ")
            + entry["mmproj"].rpartition("/")[2]
            + tr(". Картинку можно отправить в чате в браузере (кнопка «Открыть в браузере»)")
        )
    elif row.get("vision"):
        lines.append(tr("Модель для картинок, но файла mmproj в репозитории нет: будет работать только с текстом"))
    if entry and len(entry.get("parts") or []) > 1:
        lines.append(tr("Модель из {parts} частей: скачаются все, в списке будет одна", parts=len(entry["parts"])))
    if row.get("license"):
        lines.append(tr("Лицензия · ") + row["license"])
    if row.get("gated"):
        lines.append(tr("Требует входа на Hugging Face: программа такие модели не скачивает"))
    if row["id"].split("/")[0] not in TRUSTED:
        lines.append(tr("Автор не из списка проверенных: файл может быть сломан или с ошибками в шаблоне чата"))
    return lines

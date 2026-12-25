"""A build of llama.cpp and a model of the catalog on this computer, without any interface: the wizard of the tabs
and the console both call these. Downloads are checked by SHA-256 in updates.py."""

from pathlib import Path

import core
import hardware
import updates
from i18n import tr


def local_model(entry):
    """The catalog model when it is already here and complete, else None."""
    folder = "models--" + entry["repo"].replace("/", "--")
    # The file may sit in a folder of the repository (Q4_K_M/…gguf): compare the end of the path, not the name.
    found = next((p for p in core.models() if p.as_posix().endswith("/" + entry["file"]) and folder in p.parts), None)
    # A split model with a part missing is fetched again: done files are only checked. A missing projector does not
    # count: the model works without pictures, and photos() offers the projector alone.
    if found and not core.complete(found):
        return None
    return found


def seeing(repo, file):
    """The catalog entry of the model that names its projector. The fixed catalog and the list of ggml-org may both
    have the model; only the latter names projectors."""
    import shelf

    return next(
        (
            e
            for e in [*hardware.CATALOG, *shelf.cached()]
            if e.get("mmproj") and (e.get("repo"), e["file"]) == (repo, file)
        ),
        None,
    )


def with_projector(entry):
    """entry with the projector the list of ggml-org names for it; its own parts stay (the MTP file of Qwen4)."""
    if entry.get("mmproj"):
        return entry
    seen = seeing(entry.get("repo"), entry["file"])
    return dict(entry, mmproj=seen["mmproj"]) if seen else entry


def photos(path):
    """The entry whose projector would let the model on the disk read pictures, when the projector is not there yet."""
    import shelf

    path = Path(path)
    if core.projector(path) is not None:
        return None
    return next(
        (
            e
            for e in [*hardware.CATALOG, *shelf.cached()]
            if e.get("repo")
            and e.get("mmproj")
            and path.as_posix().endswith("/" + e["file"])
            and "models--" + e["repo"].replace("/", "--") in path.parts
        ),
        None,
    )


def projector(entry, model, report):
    """The projector of entry, beside model. A quantization without its own (ISTA's Q3_K of Qwen4) takes the one of
    the same model converted by ggml-org (mmproj_repo): it read a test picture right on the bench."""
    return updates.fetch_beside(model, entry.get("mmproj_repo") or entry["repo"], entry["mmproj"], report)


def build(exe, backend, report):
    """exe when it is a build the program knows, else a new build for backend downloaded into versions/."""
    if exe is not None and Path(exe).is_file() and hardware.build_backend(Path(exe).parent) is not None:
        return Path(exe)
    report(tr("Ищу сборку llama.cpp · ") + hardware.BACKENDS[backend])
    offer = updates.engine_meta(backend)
    return updates.engine(core.ROOT / "versions", report, offer)


def model(entry, report):
    """The model of a catalog entry, downloaded with its parts and projector when missing."""
    found = local_model(entry)
    if found is not None:
        return found
    report(tr("Скачиваю ") + entry["file"])
    got = updates.fetch_model(core.ROOT / "models", entry["repo"], entry["file"], report)
    parts = entry.get("parts") or []
    # A part kept once for all files of the repository is saved under the name llama.cpp looks for.
    saved = entry.get("saved") or parts
    for extra, name in zip(parts[1:], saved[1:], strict=False):
        report(tr("Скачиваю ") + extra)
        more = updates.fetch_model(
            core.ROOT / "models", entry["repo"], extra, report, *([name] if name and name != extra else [])
        )
        # Parts must lie beside the model: a newer revision of the repository would split them.
        if core.snapshot(more) != core.snapshot(got):
            raise ValueError(tr("Репозиторий обновился во время загрузки. Запустите скачивание ещё раз."))
    if entry.get("mmproj"):
        report(tr("Скачиваю ") + entry["mmproj"])
        projector(entry, got, report)
    return got


def is_moe(path):
    """True for a mixture-of-experts model (expert tensors such as blk.0.ffn_gate_exps.weight in its header)."""
    try:
        import gguf

        # The first part of a split model may hold only metadata: the tensors are in the other parts.
        for part in core.parts(Path(path)):
            with part.open("rb") as h:
                names = gguf.read_header(lambda n: (h.seek(0), h.read(n))[1], part.stat().st_size)
            if names:
                return any("_exps." in n for n in names)
    except (OSError, ValueError):
        pass
    return False

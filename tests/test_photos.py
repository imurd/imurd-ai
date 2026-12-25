"""Photos in the chat: a model with a picture projector comes twice in the chat's list, plain for the agent's speed and
"(photo)" with the projector; the projector of a model already on the disk is offered alone, once."""

import types
from pathlib import Path

import pytest

import console
import core
import hardware
import provision
import router


def test_projector_only_on_request(monkeypatch, tmp_path):
    proj = tmp_path / "mmproj.gguf"
    monkeypatch.setattr(core, "projector", lambda m: proj)
    monkeypatch.setattr(core, "speculation", lambda m, p: [])
    assert "--mmproj" not in router.model_args(tmp_path / "m.gguf", [])
    assert router.model_args(tmp_path / "m.gguf", [], picture=True)[2:4] == ["--mmproj", str(proj)]
    assert "--mmproj" not in router.model_args(tmp_path / "m.gguf", ["--no-mmproj"], picture=True)


def test_chat_list_adds_the_photo_entry(monkeypatch, tmp_path):
    seeing, blind = tmp_path / "a" / "see.gguf", tmp_path / "b" / "blind.gguf"
    monkeypatch.setattr(core, "models", lambda: [seeing, blind])
    monkeypatch.setattr(core, "projector", lambda m: m.parent / "mmproj.gguf" if m == seeing else None)
    monkeypatch.setattr(router, "model_args", lambda p, a, picture=False: ["--mmproj"] if picture else [])
    options = types.SimpleNamespace(flags="", args=lambda p: [])
    entries = console.chat_list(options, blind)
    assert [(n, p, a) for n, p, a in entries][2] == (router.model_id(seeing) + " (photo)", seeing, ["--mmproj"])
    assert [a for _, _, a in entries[:2]] == [[], []] and len(entries) == 3
    for name, _, _ in entries:
        name.encode("ascii")


def test_the_projector_of_a_model_on_the_disk(monkeypatch, tmp_path):
    ista = next(e for e in hardware.CATALOG if e.get("mmproj_repo"))
    path = tmp_path / ("models--" + ista["repo"].replace("/", "--")) / "snapshots" / "main" / ista["file"]
    monkeypatch.setattr(core, "projector", lambda m: None)
    monkeypatch.setattr(console.shelf, "cached", lambda: [])
    assert provision.photos(path) is ista
    # A model the catalog names without a projector, or one from elsewhere: nothing to offer.
    assert provision.photos(tmp_path / "other.gguf") is None
    monkeypatch.setattr(core, "projector", lambda m: tmp_path / "mmproj.gguf")
    assert provision.photos(path) is None
    # It works for text without one: still on the disk, still the best one.
    monkeypatch.setattr(core, "models", lambda: [path])
    monkeypatch.setattr(core, "complete", lambda p: True)
    monkeypatch.setattr(core, "projector", lambda m: None)
    assert provision.local_model(ista) == path
    fetched = []
    monkeypatch.setattr(provision.updates, "fetch_beside", lambda *a: fetched.append(a))
    provision.projector(ista, path, None)
    assert fetched == [(path, "ggml-org/Qwen4-35B-A3B-GGUF", ista["mmproj"], None)]


@pytest.fixture
def session(monkeypatch, tmp_path):
    s = types.SimpleNamespace(model=tmp_path / "m.gguf", asked_photos=False, stopped=0)
    s.stop = lambda: setattr(s, "stopped", s.stopped + 1)
    return s


def test_offered_once_and_the_router_starts_again(monkeypatch, session):
    entry = dict(repo="ggml-org/x", file="m.gguf", mmproj="mmproj.gguf")
    monkeypatch.setattr(provision, "photos", lambda m: entry)
    monkeypatch.setattr(console.updates, "remote", lambda repo, rel: ("r", "d", 2**29))
    asked, fetched = [], []
    monkeypatch.setattr(console.ui, "confirm", lambda text, default=False: asked.append(text) or True)
    monkeypatch.setattr(provision, "projector", lambda e, m, report: fetched.append((e, m)))
    console.offer_photos(session)
    console.offer_photos(session)
    assert len(asked) == 1 and "0.5" in asked[0].replace(",", ".") and fetched == [(entry, session.model)]
    assert session.stopped == 1


def test_not_asked_without_the_internet(monkeypatch, session):
    monkeypatch.setattr(provision, "photos", lambda m: dict(repo="r/x", file="m.gguf", mmproj="p.gguf"))

    def offline(repo, rel):
        raise OSError("no network")

    monkeypatch.setattr(console.updates, "remote", offline)
    monkeypatch.setattr(console.ui, "confirm", lambda *a, **k: pytest.fail("asked"))
    console.offer_photos(session)
    assert session.stopped == 0


def test_a_fetched_file_lies_beside_the_model(monkeypatch, tmp_path):
    import updates

    monkeypatch.setattr(updates, "remote", lambda name, rel: ("r" * 40, "0" * 64, 4))
    placed = []
    monkeypatch.setattr(updates, "place", lambda root, name, rel, rev, digest, size, dest, report: placed.append(dest))
    updates.fetch_beside(tmp_path / "snap" / "m.gguf", "ggml-org/x", "mmproj-x.gguf", None)
    assert placed == [tmp_path / "snap" / "mmproj-x.gguf"]
    for bad in [("ggml-org/x", "../x.gguf"), ("ggml-org/x", "a/b.gguf"), ("../x", "p.gguf")]:
        with pytest.raises(ValueError):
            updates.fetch_beside(tmp_path / "m.gguf", *bad, None)
    assert Path(placed[0]).parent == tmp_path / "snap"


def test_a_download_brings_the_projector_and_keeps_its_parts(monkeypatch):
    fixed = dict(repo="ggml-org/m-GGUF", file="m.gguf", parts=["m.gguf", "mtp-m.gguf"])
    monkeypatch.setattr(hardware, "CATALOG", [fixed])
    monkeypatch.setattr(
        console.shelf, "cached", lambda: [dict(repo="ggml-org/m-GGUF", file="m.gguf", mmproj="mmproj-m.gguf")]
    )
    assert provision.with_projector(fixed) == dict(fixed, mmproj="mmproj-m.gguf")
    assert provision.seeing("ggml-org/m-GGUF", "other.gguf") is None
    alone = dict(repo="x/y", file="z.gguf")
    assert provision.with_projector(alone) is alone


def test_one_short_tag_in_the_chat(monkeypatch, tmp_path):
    best, other = tmp_path / "a" / "best.gguf", tmp_path / "b" / "other.gguf"
    monkeypatch.setattr(core, "models", lambda: [best, other])
    monkeypatch.setattr(core, "projector", lambda m: m.parent / "mmproj.gguf" if m == best else None)
    monkeypatch.setattr(router, "model_args", lambda p, a, picture=False: [])
    monkeypatch.setattr(console, "best_on_disk", lambda options: best)
    options = types.SimpleNamespace(flags="--tags", args=lambda p: [])
    tags = {n: a[a.index("--tags") + 1] if "--tags" in a else None for n, _, a in console.chat_list(options, best)}
    assert list(tags.values()) == ["best", None, "photo"]
    for tag in tags.values():
        (tag or "").encode("ascii")

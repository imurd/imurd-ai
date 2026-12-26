"""Removing models: what LM Studio owns stays, what the program put into LM Studio itself goes, and the space freed
is counted honestly when a file has a second name."""

import os

import pytest

import storage


@pytest.fixture
def lms(monkeypatch, tmp_path):
    base = tmp_path / "lmstudio" / "models"
    base.mkdir(parents=True)
    monkeypatch.setattr(storage.share, "lmstudio_dirs", lambda: [base])
    monkeypatch.setattr(storage.share, "ollama_dir", lambda: tmp_path / "no-ollama")
    monkeypatch.setattr(storage.psutil, "process_iter", lambda attrs: [])
    monkeypatch.setattr(storage.core, "projector", lambda p: None)
    return base


def model(path, size=4096):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"GGUF" + b"\0" * (size - 4))
    return path


def test_a_model_the_program_put_into_lm_studio_can_be_removed(monkeypatch, lms):
    mine = model(lms / "imurd" / "Repo-GGUF" / "m.gguf")
    theirs = model(lms / "lmstudio-community" / "Other-GGUF" / "o.gguf")
    monkeypatch.setattr(storage.core, "models", lambda: [mine, theirs])
    storage.removable(mine)
    with pytest.raises(ValueError, match="LM Studio"):
        storage.removable(theirs)
    assert storage.remove(mine) == 4096 and not mine.exists()
    # The emptied folders the program made go too; LM Studio's own are not touched.
    assert not (lms / "imurd").exists() and theirs.exists()


def test_a_hard_link_in_lm_studio_goes_with_the_model_and_the_space_is_freed(monkeypatch, lms, tmp_path):
    ours = model(tmp_path / "models" / "models--r--x" / "snapshots" / "1" / "m.gguf")
    linked = lms / "imurd" / "x" / "m.gguf"
    linked.parent.mkdir(parents=True)
    os.link(ours, linked)
    monkeypatch.setattr(storage.core, "models", lambda: [ours])
    monkeypatch.setattr(storage.core, "parts", lambda p: [p])
    files = storage.erasable(ours)
    assert sorted(files) == sorted([ours, linked])
    assert storage.freed_bytes(files) == 4096
    assert storage.remove(ours) == 4096 and not ours.exists() and not linked.exists()


def test_a_name_left_elsewhere_frees_nothing(tmp_path):
    f = model(tmp_path / "a.gguf")
    os.link(f, tmp_path / "b.gguf")
    assert storage.freed_bytes([f]) == 0
    assert storage.freed_bytes([f, tmp_path / "b.gguf"]) == 4096

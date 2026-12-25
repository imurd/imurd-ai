"""A newer llama.cpp build: asked of GitHub once a day, downloaded beside the current one, the model started on it,
the old build kept when the new one fails and removed only after a yes."""

import json
import types
from pathlib import Path

import pytest

import console
import updates

ASSETS = {"llama-b13710-bin-win-cuda-13.5-x64.zip": {"size": 300 * 2**20}, "cudart.zip": {"size": 200 * 2**20}}
META = ("b13710", ASSETS | {"other.zip": {"size": 1}}, "llama-b13710-bin-win-cuda-13.5-x64.zip", "cudart.zip")


def test_a_newer_build_is_asked_for_once_a_day(monkeypatch, tmp_path):
    asked = []
    monkeypatch.setattr(updates, "engine_meta", lambda backend: asked.append(backend) or META)
    state, exe = tmp_path / "engine.json", Path("versions/b13517-cuda-13.5/llama-server.exe")
    tag, size, offer = updates.engine_release(exe, "cuda-13.5", state, now=1000)
    assert (tag, size) == ("b13710", 500 * 2**20) and set(offer[1]) == set(ASSETS)
    assert updates.engine_release(exe, "cuda-13.5", state, now=1000 + 3600)[0] == "b13710" and len(asked) == 1
    assert updates.engine_release(exe, "cuda-13.5", state, now=1000 + 3600, fresh=True) and len(asked) == 2
    assert updates.engine_release(exe, "vulkan", state, now=1000 + 3600) and len(asked) == 3
    assert updates.engine_release(Path("versions/b13710-cuda-13.5/llama-server.exe"), "vulkan", state, now=5000) is None
    assert updates.engine_release(Path("my/own/llama-server.exe"), "vulkan", state) is None and len(asked) == 3


@pytest.fixture
def builds(monkeypatch, tmp_path):
    monkeypatch.setattr(console.core, "ROOT", tmp_path)
    monkeypatch.setattr(console.core, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(console, "Options", lambda hw, exe, model, backend: ("options", exe))
    old = tmp_path / "versions" / "b13517-cuda-13.5" / "llama-server.exe"
    new = tmp_path / "versions" / "b13710-cuda-13.5" / "llama-server.exe"
    for exe in (old, new):
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"x" * 2**20)
    monkeypatch.setattr(console.updates, "engine", lambda root, report, offer: new)
    started = []
    session = types.SimpleNamespace(
        hw={},
        exe=old,
        model=tmp_path / "m.gguf",
        backend="cuda-13.5",
        prefs={},
        options=None,
        engine_offer=("b13710", 500 * 2**20, META),
        stop=lambda: started.append("stop"),
    )
    return session, old, new, started


@pytest.mark.parametrize("remove", [True, False])
def test_the_model_runs_on_the_new_build_and_the_old_goes_after_a_yes(monkeypatch, builds, remove):
    session, old, new, started = builds
    session.ready = lambda: started.append(session.exe)
    answers = iter([True, remove])
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default: next(answers))
    note = console.update_engine(session)
    assert session.exe == new and started == ["stop", new] and session.engine_offer is None
    assert session.options == ("options", new) and json.loads(console.core.STATE.read_text(encoding="utf8"))[
        "exe"
    ] == str(new)
    assert old.parent.exists() != remove and "b13710" in note


def test_the_old_build_stays_in_use_when_the_new_one_fails(monkeypatch, builds):
    session, old, new, started = builds

    def ready():
        raise RuntimeError("CUDA error")

    session.ready = ready
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default: True)
    note = console.update_engine(session)
    assert session.exe == old and session.options == ("options", old) and old.is_file()
    assert "CUDA error" in note and session.engine_offer and not console.core.STATE.exists()


def test_without_a_newer_build_u_says_so(monkeypatch, builds):
    session, old, new, started = builds
    session.engine_offer = None
    monkeypatch.setattr(console.updates, "engine_release", lambda exe, backend, state, fresh: None)
    assert console.update_engine(session) == "Новой сборки llama.cpp нет: у вас b13517." and started == []


def test_a_build_named_in_the_settings_is_never_offered_for_removal(monkeypatch, builds):
    session, old, new, started = builds
    session.ready = lambda: None
    monkeypatch.setitem(console.core.CFG, "server", str(old))
    asked = []
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default: asked.append(prompt) or True)
    assert console.update_engine(session) == "Модель работает на llama.cpp b13710."
    assert len(asked) == 1 and old.is_file()

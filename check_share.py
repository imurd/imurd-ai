import check_support  # noqa: F401  (own data folder before the app is imported)
import asyncio
import json
import sys
import tempfile
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager
import core
import work
import projects
import share
import updates
import storage


def main(t):
    lms = t / "lmstudio" / "models"
    ollama = t / "ollama"
    share.lmstudio_dirs = lambda: [lms]
    share.ollama_dir = lambda: ollama
    share.lms = lambda: None
    core.CFG["cache"] = str(t / "cache")
    core.ROOT = t
    ours = t / "cache/models--a--b/snapshots/abc/our.gguf"
    ours.parent.mkdir(parents=True)
    ours.write_bytes(b"GGUF" + b"1" * 10)
    f = lms / "bartowski/Some-GGUF/some-Q4_K_M.gguf"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"GGUF" + b"2" * 20)
    (f.parent / "mmproj-some.gguf").write_bytes(b"GGUF")
    blob = ollama / "blobs" / ("sha256-" + "a" * 64)
    blob.parent.mkdir(parents=True)
    blob.write_bytes(b"GGUF" + b"3" * 30)
    other = ollama / "blobs" / ("sha256-" + "b" * 64)
    other.write_bytes(b'{"template":"x"}')
    manifest = ollama / "manifests/registry.ollama.ai/library/qwen3/8b"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(
        json.dumps(
            {
                "layers": [
                    {"mediaType": "application/vnd.ollama.image.template", "digest": "sha256:" + "b" * 64},
                    {"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:" + "a" * 64},
                ]
            }
        )
    )
    user = ollama / "manifests/registry.ollama.ai/someone/tool/latest"
    user.parent.mkdir(parents=True)
    user.write_text(
        json.dumps({"layers": [{"mediaType": "application/vnd.ollama.image.model", "digest": "sha256:" + "b" * 64}]})
    )
    share._cache = (0.0, {})
    models = core.models()
    assert models == [ours, f, blob], models
    labels = [core.model_label(p) for p in models]
    assert labels[1].startswith("LM Studio · some-Q4_K_M.gguf") and labels[2].startswith("Ollama · qwen3:8b"), labels
    assert share.owner(blob) == "Ollama" and share.owner(f) == "LM Studio" and share.owner(ours) is None

    class App:
        s = type("S", (), {"alive": lambda self: False})()
        projectdb = {}

    try:
        storage.guard(App(), blob)
        raise AssertionError("foreign model must not be deleted")
    except ValueError as e:
        assert "Ollama" in str(e)
    try:
        updates.repo(f)
        raise AssertionError("foreign model has no HF repo")
    except ValueError as e:
        assert "LM Studio" in str(e)
    # export: a hard link, the same file, no duplicate in our list
    assert share.to_lmstudio(ours, updates.repo(ours)) == "imurd/b"
    link = lms / "imurd/b/our.gguf"
    assert os.path.samefile(link, ours) and ours.stat().st_nlink == 2
    share._cache = (0.0, {})
    assert core.models() == [ours, f, blob], core.models()
    try:
        share.to_lmstudio(f, "x/y")
        raise AssertionError("LM Studio model is already there")
    except ValueError:
        pass
    print("share PASS")


async def ui(t):
    manager.STATE = core.STATE = t / "state.json"
    core.DB = t / "db"
    work.PREF = t / "prefs"
    work.RUNS = t / "jobs"
    projects.state_path = lambda: t / "last.json"
    app = manager.Manager()
    async with app.run_test(size=(140, 50)) as p:
        await p.pause(0.5)
        options = [str(o[0]) for o in app.w("model")._options]
        assert any("Ollama · qwen3:8b" in o for o in options) and any("LM Studio · some" in o for o in options), options
        print("share UI PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d).resolve()
    main(t)
    asyncio.run(ui(t))

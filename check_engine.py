import check_support

check_support.isolate()
import asyncio
import tempfile
import sys
import json
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager
import core
import work
import projects
import updates
import hardware
import system

HW = dict(
    gpus=[dict(vendor="AMD", name="AMD Radeon RX 7600", vram_mib=8176, integrated=False)],
    cuda=None,
    ram_gib=16.0,
    cores=8,
    threads=16,
    arch="amd64",
)


async def main(t):
    core.ROOT = t
    manager.STATE = core.STATE = t / "state.json"
    core.DB = t / "db"
    work.PREF = t / "prefs"
    work.RUNS = t / "jobs"
    core.CFG["cache"] = str(t / "cache")
    core.CFG["server"] = str(t / "old" / system.SERVER)
    (t / "old").mkdir()
    (t / "old" / system.SERVER).touch()
    (t / "old/ggml-cuda.dll").touch()
    (t / "old/libggml-cuda.so").touch()
    (t / "old/cudart64_12.dll").touch()
    projects.state_path = lambda: t / "last.json"
    offer = (
        "b500",
        {"llama-b500-bin-win-vulkan-x64.zip": {"size": 30 * 2**20}},
        "llama-b500-bin-win-vulkan-x64.zip",
        None,
    )

    def fake_engine(root, report, o):
        exe = root / "b500-vulkan" / system.SERVER
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"x")
        (exe.parent / "ggml-vulkan.dll").touch()
        (exe.parent / "libggml-vulkan.so").touch()
        import hashlib

        (exe.parent / ".localai-build.json").write_text(
            json.dumps(dict(tag="b500-vulkan", sha=hashlib.sha256(b"x").hexdigest()))
        )
        return exe

    with (
        patch.object(hardware, "detect", return_value=HW),
        patch.object(updates, "engine_meta", return_value=offer) as meta,
        patch.object(updates, "engine", side_effect=fake_engine),
    ):
        app = manager.Manager()
        async with app.run_test(size=(122, 45)) as p:
            w = app.w
            await p.pause(0.5)
            assert "Vulkan" in str(w("hwinfo").content) and "RX 7600" in str(w("hwinfo").content), w("hwinfo").content
            await app.dispatch("checkengine")
            assert meta.call_args[0][0] == "vulkan", meta.call_args
            assert (
                app.engine_mode == "install" and w("engine").display and str(w("engine").label) == "Установить сборку"
            ), app.lastmsg
            assert "установка в" in app.lastmsg, app.lastmsg
            await app.dispatch("engine")
            new = t / "versions/b500-vulkan" / system.SERVER
            assert w("exe").value == str(new), (w("exe").value, app.lastmsg)
            assert json.loads(core.STATE.read_text(encoding="utf8"))["exe"] == str(new)
            assert "Установлена сборка b500" in app.lastmsg, app.lastmsg
            await app.dispatch("checkengine")
            assert app.engine_mode == "replace" and not w("engine").display and "уже установлено" in app.lastmsg, (
                app.lastmsg
            )
            # explicit CPU choice on the same machine
            w("backend").value = "cpu"
            await p.pause(0.1)
            await app.dispatch("checkengine")
            assert meta.call_args[0][0] == "cpu" and app.engine_mode == "install"
            print("engine UI PASS")


if system.MAC:
    # A Mac has one build (Metal); choosing between CUDA, Vulkan and CPU builds does not apply.
    print("engine UI: not applicable on macOS")
    sys.exit(0)
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d)))

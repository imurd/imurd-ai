import check_support

check_support.isolate()
import asyncio
import os
import tempfile
import sys
import json
import shutil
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
    gpus=[dict(vendor="Intel", name="Intel(R) UHD Graphics", vram_mib=2048, integrated=True)],
    cuda=None,
    ram_gib=8.0,
    cores=4,
    threads=8,
    arch="amd64",
)


async def main(t):
    shutil.copy(Path(__file__).resolve().parent / "settings.example.json", t / "settings.json")
    core.ROOT = t
    core.SETTINGS = t / "settings.json"
    manager.STATE = core.STATE = t / "state.json"
    core.DB = t / "db"
    work.PREF = t / "prefs"
    work.RUNS = t / "jobs"
    core.CFG["cache"] = str(t / "cache")
    core.CFG["server"] = str(t / "missing" / system.SERVER)
    projects.state_path = lambda: t / "last.json"
    calls = []

    def fake_engine(root, report, offer):
        calls.append(("engine", offer[2]))
        exe = root / "b1-cpu" / system.SERVER
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"x")
        return exe

    def fake_fetch(root, repo, rel, report):
        calls.append(("fetch", repo, rel))
        report("50.0% · " + rel)
        p = root / ("models--" + repo.replace("/", "--")) / "snapshots" / ("a" * 40) / rel
        p.parent.mkdir(parents=True)
        p.write_bytes(b"GGUF" + b"0" * 100)
        return p

    offer = ("b1", {}, "llama-b1-bin-win-cpu-x64.zip", None)
    with (
        patch.object(hardware, "detect", return_value=HW),
        patch.object(updates, "engine_meta", return_value=offer) as meta,
        patch.object(updates, "engine", side_effect=fake_engine),
        patch.object(updates, "fetch_model", side_effect=fake_fetch),
    ):
        app = manager.Manager()
        async with app.run_test(size=(122, 45)) as p:
            w = app.w
            await p.pause(0.6)
            assert not w("wizard").collapsed, "wizard should open when no models"
            entry = hardware.CATALOG[int(w("catalog").value)]
            assert entry["file"] == "gemma-4-E2B-it-Q4_0.gguf", entry
            assert "Только процессор" in str(w("wizinfo").content)
            for name, word in [
                ("Qwen3.5-0.8B-Q8_0", "слишком слаба"),
                ("gemma-4-E2B-it-Q4_0", "слишком слаба"),
                ("Qwen3.5-4B-Q4_K_M", "выдумывать"),
                ("gemma-4-12B-it-Q4_0", "большие"),
                ("gpt-oss-20b-MXFP4", "серверы"),
                ("gemma-4-26B-A4B-it-Q4_0", "серверы"),
                ("Qwen3.6-35B-A3B-Q4_K_M", "серверы"),
            ]:
                assert word in hardware.suits(name)[1], (name, hardware.suits(name))
            assert hardware.suits("my-model-Q4_K_M") is None and all(
                hardware.suits(e["file"]) for e in hardware.CATALOG
            )
            assert "слишком слаба" in str(w("wizinfo").content)
            chosen = w("catalog").value
            w("catalog").value = str(next(i for i, e in enumerate(hardware.CATALOG) if "35B" in e["file"]))
            await p.pause(0.2)
            assert "серверы" in str(w("wizinfo").content) and "Только процессор" in str(w("wizinfo").content)
            w("catalog").value = chosen
            await p.pause(0.2)
            await app.dispatch("setup")
            assert meta.call_args[0][0] == "cpu" and [c[0] for c in calls] == ["engine", "fetch"], calls
            st = json.loads(core.STATE.read_text(encoding="utf8"))
            name, args = hardware.profile(HW, "cpu", 104 / hardware.GIB)
            assert (
                st["profile"] == name
                and st["exe"].endswith(os.path.join("b1-cpu", system.SERVER))
                and st["model"].endswith(entry["file"])
            ), st
            assert (
                w("model").value == st["model"] and w("profile").value == st["profile"] and w("exe").value == st["exe"]
            ), (w("model").value, w("profile").value)
            saved = json.loads((t / "settings.json").read_text(encoding="utf8"))["profiles"]
            assert saved[name] == args and "-t" in args and "q8_0" in args, saved.get(name)
            assert hardware.profile(HW, "cpu", entry["gib"]) == (
                "Этот ПК · 16K",
                ["-c", "16384", "-t", "4", "-tb", "8", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"],
            )
            assert "✓ gemma-4-E2B" in str(w("catalog")._options) or any("✓" in str(o[0]) for o in w("catalog")._options)
            # second run: nothing is downloaded again
            calls.clear()
            await app.dispatch("setup")
            assert calls == [], calls
            await app.dispatch("tuneprofile")
            assert "Этот ПК" in app.lastmsg, app.lastmsg

            # the speed is measured right after setup; the fake build above cannot start, and the setup stayed
            async def ready():
                pass

            with (
                patch.object(app, "launch"),
                patch.object(app, "wait_ready", side_effect=ready),
                patch.object(core, "sample", return_value=[12.0, 300.0, 100.0]),
                patch.object(core, "history") as hist,
            ):
                assert await app.measure_speed() == 12.0
            assert "Скорость на этом ПК · 12.0 ток/с" in app.lastmsg and "подходит" in app.lastmsg and hist.called, (
                app.lastmsg
            )
            print("wizard PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d)))

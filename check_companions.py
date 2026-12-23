import check_support

check_support.isolate()
import asyncio
import hashlib
import io
import os
import shutil
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import companions
import core
import manager
import projects
import system
import updates
import work

GOOD = "@echo off\r\necho version 1\r\n" if system.WINDOWS else "#!/bin/sh\necho version 1\n"
BAD = "@exit /b 3\r\n" if system.WINDOWS else "#!/bin/sh\nexit 3\n"
EXT = ".cmd" if system.WINDOWS else ""


def zipped(name, text):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, text)
    return b.getvalue()


def tarred(name, text):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        i = tarfile.TarInfo(name)
        i.size = len(text.encode())
        t.addfile(i, io.BytesIO(text.encode()))
    return b.getvalue()


class Answer(io.BytesIO):
    status = 200


async def ui(t):
    manager.STATE = core.STATE = t / "state.json"
    core.DB = t / "db"
    work.PREF = t / "prefs"
    work.RUNS = t / "jobs"
    exe = t / system.SERVER
    exe.write_bytes(b"x")
    projects.state_path = lambda: t / "last.json"
    app = manager.Manager()
    async with app.run_test(size=(122, 45)) as p:
        await p.pause(0.5)
        app.hints()
        assert app.w("installtools").display and "Git и OpenCode" in str(app.w("installtools").label), app.w(
            "installtools"
        ).label
        assert "не хватает: Git, OpenCode" in str(app.w("wiztools").content) and "Чат работает" in str(
            app.w("wiztools").content
        )
        await app.dispatch("installtools")
        assert "Установлено: Git, OpenCode" in app.lastmsg, app.lastmsg
        app.hints()
        assert not app.w("installtools").display and not app.w("fixtools").display
        print("companions UI PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d).resolve()
    git = zipped("cmd/git" + EXT, GOOD)
    agent = tarred("package/bin/opencode" + EXT, GOOD)
    broken = tarred("package/bin/opencode" + EXT, BAD)
    served = {"https://x/git.zip": git, "https://x/agent.tgz": agent, "https://x/broken.tgz": broken}
    asked = []

    def fetch(url, start=0):
        asked.append((url, start))
        r = Answer(served[url][start:])
        r.status = 206 if start else 200
        return r

    def entry(url, exe, digest=None):
        return (url, digest or hashlib.sha256(served[url]).hexdigest(), len(served[url]), exe)

    pins = {
        "git": entry("https://x/git.zip", "cmd/git" + EXT),
        "opencode": entry("https://x/agent.tgz", "package/bin/opencode" + EXT),
    }
    empty = t / "empty"
    empty.mkdir()
    base = str(empty) + (os.pathsep + os.path.join(os.environ["SystemRoot"], "System32") if system.WINDOWS else "")
    say = lambda m: None
    with (
        patch.object(core, "ROOT", t),
        patch.object(updates, "fetch", fetch),
        patch.object(companions, "pin", pins.get),
        patch.dict(os.environ, PATH=base),
    ):
        assert (
            companions.missing() == ["git", "opencode"]
            and companions.offer()[0] == ["git", "opencode"]
            and not companions.offer()[2]
        )
        # a wrong checksum: nothing is unpacked and nothing gets into PATH
        good = pins["git"]
        pins["git"] = entry("https://x/git.zip", "cmd/git" + EXT, "0" * 64)
        try:
            companions.install(say)
            raise AssertionError("wrong checksum accepted")
        except ValueError as e:
            assert "SHA-256" in str(e), e
        assert companions.missing() == ["git", "opencode"] and not list(companions.home().iterdir()), list(
            companions.home().iterdir()
        )
        pins["git"] = good
        # an archive that does not start here is not kept
        fine = pins["opencode"]
        pins["opencode"] = entry("https://x/broken.tgz", "package/bin/opencode" + EXT)
        try:
            companions.install(say)
            raise AssertionError("broken program accepted")
        except ValueError as e:
            assert "не запускается" in str(e), e
        assert companions.folder("git").is_dir() and not companions.folder("opencode").exists()
        pins["opencode"] = fine
        # an interrupted download goes on from where it stopped
        (companions.home() / f"opencode-{fine[1][:12]}.part").write_bytes(agent[:50])
        companions.activate()
        assert companions.missing() == ["opencode"]
        assert companions.install(say) == ["opencode"] and asked[-1] == ("https://x/agent.tgz", 50), asked[-1]
        assert companions.missing() == [] and Path(shutil.which("opencode")).is_relative_to(t)
        assert not list(companions.home().glob("*.part"))
        before = os.environ["PATH"]
        companions.activate()
        assert os.environ["PATH"] == before
        # a copy the user has wins over ours
        mine = t / "mine"
        mine.mkdir()
        (mine / ("git" + EXT)).write_text(GOOD)
        (mine / ("git" + EXT)).chmod(0o755)
        os.environ["PATH"] = base + os.pathsep + str(mine)
        companions.activate()
        assert Path(shutil.which("git")).parent == mine
        # where there is no archive for this system, the program says what to do
        with patch.object(companions, "pin", lambda n: None), patch.dict(os.environ, PATH=base):
            able, _, hand = companions.offer()
            assert able == [] and len(hand) == 2
        print("companions PASS")
        shutil.rmtree(companions.home())
        os.environ["PATH"] = base
        asyncio.run(ui(t))
assert all(
    url.startswith("https://") and len(sha) == 64 and size > 10**7 for url, sha, size, _ in companions.PINS.values()
)
assert ("opencode", "win32", "amd64", "avx2") in companions.PINS and "baseline" in companions.PINS[
    ("opencode", "win32", "amd64")
][0]
with (
    patch.object(companions, "avx2", lambda: True),
    patch("sys.platform", "win32"),
    patch("platform.machine", lambda: "AMD64"),
):
    assert companions.pin("opencode")[0].endswith("cli-windows-x64-2.0.15.tgz") and "MinGit" in companions.pin("git")[0]
with (
    patch.object(companions, "avx2", lambda: False),
    patch("sys.platform", "win32"),
    patch("platform.machine", lambda: "AMD64"),
):
    assert "baseline" in companions.pin("opencode")[0]
print("companions pins PASS", "AVX2" if companions.avx2() else "no AVX2")

import check_support

check_support.isolate()
import asyncio
import io
import json
import os
import tarfile
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch
import core
import updates
import upgrade

# The Windows case on every system; the Linux archive is named explicitly below.
system = upgrade.kind()
upgrade.kind = lambda: "win64"

SHA = "a" * 64


def release(version, **asset):
    a = dict(
        name=f"imurd-ai-{version}-win64.zip",
        size=100,
        digest="sha256:" + SHA,
        browser_download_url=f"https://github.com/imurd/imurd-ai/releases/download/v{version}/imurd-ai-{version}-win64.zip",
    )
    a.update(asset)
    return dict(tag_name="v" + version, html_url="page", assets=[a])


def archive(path, version, extra=()):
    top = f"imurd-ai-{version}-win64/"
    with zipfile.ZipFile(path, "w") as z:
        for name in ("imurd.exe", "manager.py", "python/python.exe", "lang/en.json", *extra):
            z.writestr(top + name if not name.startswith("/") else name[1:], "x")
    return path


def linux_archive(path, version, extra=None):
    top = f"imurd-ai-{version}-linux-x64/"
    with tarfile.open(path, "w:gz") as t:

        def add(name, data=b"x", mode=0o644):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = mode
            t.addfile(info, io.BytesIO(data))

        for name in ("start.sh", "manager.py", "python/bin/python3.12"):
            add(top + name, mode=0o755 if name != "manager.py" else 0o644)
        if os.name != "nt":
            link = tarfile.TarInfo(top + "python/bin/python3")
            link.type = tarfile.SYMTYPE
            link.linkname = "python3.12"
            t.addfile(link)
        if extra:
            add(extra)
    return path


def old_folder(root):
    root.mkdir()
    for f in ("imurd.exe", "python/python.exe"):
        (root / f).parent.mkdir(parents=True, exist_ok=True)
        (root / f).write_text("x")
    (root / "settings.json").write_text(
        json.dumps(
            {
                "server": str(root / "versions" / "b1" / "llama-server.exe"),
                "cache": "~/.cache",
                "port": 8080,
                "profiles": {"Mine": ["-c", "4096"]},
            }
        ),
        encoding="utf8",
    )
    (root / "state.json").write_text(
        json.dumps({"exe": (root / "versions" / "b1" / "llama-server.exe").as_posix(), "model": "D:/elsewhere/m.gguf"}),
        encoding="utf8",
    )
    (root / "results.db").write_bytes(b"db")
    for d in ("models/m", "versions/b1", "jobs/20261221-1", "companions/mirrors/node", "companions/git"):
        (root / d).mkdir(parents=True)
        (root / d / "f").write_text(d)
    return root


def files():
    # Only an asset of this repository with a SHA-256 counts as the archive.
    assert updates.archive(release("2.8")) == dict(
        name="imurd-ai-2.8-win64.zip", url=release("2.8")["assets"][0]["browser_download_url"], size=100, sha=SHA
    )
    assert updates.archive(release("2.8", browser_download_url="https://evil.example/imurd-ai-2.8-win64.zip")) is None
    assert (
        updates.archive(release("2.8", digest="")) is None and updates.archive(release("2.8", name="other.zip")) is None
    )
    assert updates.newer("2.7-beta.3", [release("2.8")])[2]["sha"] == SHA
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        old = old_folder(d / "imurd-ai-2.7-win64")
        # Names outside the one top folder are refused before anything is written.
        bad = archive(d / "bad.zip", "2.8", extra=["/evil.txt"])
        try:
            upgrade.unpack(bad, old, "2.8")
            raise AssertionError("archive with a name outside its folder accepted")
        except ValueError:
            pass
        assert not (d / "evil.txt").exists() and not upgrade.target(old, "2.8").exists()
        new = upgrade.unpack(archive(d / "a.zip", "2.8"), old, "2.8")
        assert (
            new == d / "imurd-ai-2.8-win64" and (new / "imurd.exe").is_file() and (new / "lang" / "en.json").is_file()
        )
        try:
            upgrade.unpack(archive(d / "b.zip", "2.8"), old, "2.8")
            raise AssertionError("existing folder overwritten")
        except ValueError as e:
            assert "уже есть" in str(e)
        # A failed move puts back what was moved: the data stays whole in the old folder.
        real = Path.rename

        def failing(self, target):
            if self.name == "jobs":
                raise OSError("busy")
            return real(self, target)

        with patch.object(Path, "rename", failing):
            try:
                upgrade.carry(old, new)
                raise AssertionError("failed move not reported")
            except ValueError as e:
                assert "busy" in str(e)
        assert (
            (old / "models" / "m" / "f").is_file()
            and (old / "versions" / "b1").is_dir()
            and (old / "companions" / "git").is_dir()
            and not (new / "models").exists()
        )
        moved = upgrade.carry(old, new)
        assert (
            (new / "models" / "m" / "f").is_file()
            and (new / "jobs" / "20261221-1").is_dir()
            and (new / "companions" / "git" / "f").is_file()
        )
        assert (
            not (old / "models").exists()
            and (old / "companions" / "mirrors" / "node").is_dir()
            and not (new / "companions" / "mirrors").exists()
        )
        assert (old / "settings.json").is_file() and (new / "results.db").read_bytes() == b"db" and len(moved) == 4
        settings = json.loads((new / "settings.json").read_text(encoding="utf8"))
        state = json.loads((new / "state.json").read_text(encoding="utf8"))
        assert settings["server"] == str(new / "versions" / "b1" / "llama-server.exe") and settings["profiles"] == {
            "Mine": ["-c", "4096"]
        }
        assert (
            state["exe"] == (new / "versions" / "b1" / "llama-server.exe").as_posix()
            and state["model"] == "D:/elsewhere/m.gguf"
        )
        # A path that only starts with the same letters is not inside the old folder.
        assert upgrade.repath(str(old) + "-copy/x", old, new) == str(old) + "-copy/x"
        # The Linux archive: the same rules, modes and links inside the folder kept.
        new = upgrade.unpack(linux_archive(d / "l.tar.gz", "2.8"), old, "2.8")
        assert new == d / "imurd-ai-2.8-linux-x64" and (new / "manager.py").is_file()
        if os.name != "nt":
            assert os.access(new / "start.sh", os.X_OK) and (new / "python" / "bin" / "python3").is_symlink()
        for extra in ("evil.sh", "imurd-ai-3.0-linux-x64/x", "imurd-ai-2.9-linux-x64/../../evil"):
            try:
                upgrade.unpack(linux_archive(d / "e.tar.gz", "2.9", extra), old, "2.9")
                raise AssertionError(extra)
            except ValueError:
                pass
            assert (
                not upgrade.target(old, "2.9", "linux-x64").exists()
                and not (d / "evil").exists()
                and not (d / "evil.sh").exists()
            )
        linux = release("2.8")
        linux["assets"].append(
            dict(
                name="imurd-ai-2.8-linux-x64.tar.gz",
                size=50,
                digest="sha256:" + "b" * 64,
                browser_download_url="https://github.com/imurd/imurd-ai/releases/download/v2.8/imurd-ai-2.8-linux-x64.tar.gz",
            )
        )
        assert updates.archive(linux, "linux-x64")["sha"] == "b" * 64 and updates.archive(linux, "win64")["sha"] == SHA
        assert updates.archive(release("2.8"), "linux-x64") is None
    print("files PASS")


async def ui():
    import manager
    from textual.widgets import TabbedContent

    with tempfile.TemporaryDirectory() as d:
        d = Path(d).resolve()
        old = old_folder(d / "imurd-ai-2.7-win64")
        found = ("2.8", "page", updates.archive(release("2.8")))
        started = []

        def fake_download(rel, folder, report):
            report("100%")
            return archive(folder / "imurd-ai-2.8-win64.zip", "2.8")

        with (
            patch.object(manager, "ROOT", old),
            patch.object(core, "ROOT", old),
            patch.object(manager, "LOGS", d),
            patch.object(updates, "app_release", return_value=found),
            patch.object(upgrade, "portable", return_value=True),
            patch.object(upgrade, "download", fake_download),
            patch.object(upgrade, "start", started.append),
            patch.object(core, "DB", d / "test.db"),
            patch.object(manager, "STATE", d / "state.json"),
        ):
            app = manager.Manager()
            async with app.run_test(size=(140, 44)) as p:
                for _ in range(40):
                    await p.pause(0.1)
                    if app.w("appupgrade").display:
                        break
                w = app.w
                app.query_one(TabbedContent).active = "updates"
                await p.pause(0.2)
                assert w("appupgrade").display and "2.8" in str(w("appupgrade").label), str(w("appupgrade").label)
                # The first press only says what will happen.
                await app.dispatch("appupgrade")
                assert (
                    not upgrade.target(old, "2.8").exists()
                    and "Подтвердить" in str(w("appupgrade").label)
                    and "останется" in app.lastmsg
                ), app.lastmsg
                await app.dispatch("appupgrade")
                await p.pause(2)
        new = upgrade.target(old, "2.8")
        assert started == [new] and (new / "models" / "m" / "f").is_file() and (new / "settings.json").is_file(), (
            started,
            list(new.iterdir()) if new.exists() else None,
        )
        assert not (d / "imurd-ai-2.8-win64.zip").exists()
    print("ui PASS")


files()
asyncio.run(ui())

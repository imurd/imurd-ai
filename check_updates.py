import check_support

check_support.isolate()
from unittest.mock import patch
from pathlib import Path
from io import BytesIO
import tempfile
import tarfile
import zipfile
import hashlib
import updates
import system
import hardware


def asset(key, files):
    """A release archive as this platform gets it: a flat zip on Windows, a tar.gz with one top folder on Linux."""
    buf = BytesIO()
    if key.endswith(".zip"):
        with zipfile.ZipFile(buf, "w") as z:
            for file in files:
                z.writestr(file, b"test")
    else:
        with tarfile.open(fileobj=buf, mode="w:gz") as t:
            for file in files:
                info = tarfile.TarInfo("llama-b123/" + file)
                info.size = 4
                info.mode = 0o755
                t.addfile(info, BytesIO(b"test"))
            link = tarfile.TarInfo("llama-b123/libggml.so")
            link.type = tarfile.SYMTYPE
            link.linkname = files[-1]
            t.addfile(link)
    blobs[key] = buf.getvalue()
    return dict(
        name=key,
        size=len(blobs[key]),
        browser_download_url=key,
        digest="sha256:" + hashlib.sha256(blobs[key]).hexdigest(),
    )


blobs = {}
backend = system.CUDA[-1][0] if system.CUDA else "metal"
binary, runtime = updates.asset_names("b123", backend)
if system.MAC:
    release = {"tag_name": "b123", "assets": [asset(binary, [system.SERVER, "libggml-metal.dylib"])]}
else:
    release = {
        "tag_name": "b123",
        "assets": [
            asset(binary, [system.SERVER, "ggml-cuda.dll" if system.WINDOWS else "libggml-cuda.so"]),
            asset(runtime, ["cudart64_12.dll" if system.WINDOWS else "libcudart.so.12"]),
        ],
    }
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    root = Path(d)
    with (
        patch.object(updates, "info", return_value=release),
        patch.object(updates, "fetch", side_effect=lambda k: BytesIO(blobs[k])),
        patch("subprocess.run") as run,
    ):
        run.return_value.stdout = b"CUDA0"
        run.return_value.returncode = 0
        old = root / "versions/b122" / system.SERVER
        old.parent.mkdir(parents=True)
        old.write_bytes(b"original")
        new = updates.engine(root / "versions", print)
        assert new.exists() and new.name == system.SERVER and hardware.build_backend(new.parent) == backend, (
            new,
            list(new.parent.iterdir()),
        )
        if not system.WINDOWS:
            assert (new.parent / "libggml.so").is_symlink()
        release["tag_name"] = "b123"
        assert old.read_bytes() == b"original"
    data = b"GGUFtest"
    meta = {
        "sha": "b" * 40,
        "siblings": [dict(rfilename="a.gguf", size=len(data), lfs=dict(sha256=hashlib.sha256(data).hexdigest()))],
    }
    with (
        patch.object(updates, "info", return_value=meta),
        patch.object(updates, "fetch", side_effect=lambda k: BytesIO(data)),
    ):
        old = root / "models--a--b/snapshots/abc/a.gguf"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"GGUForiginal")
        assert updates.model(root / "models", old, print).read_bytes() == data
        meta["sha"] = "c" * 40
        meta["siblings"][0]["lfs"]["sha256"] = "0" * 64
        try:
            updates.model(root / "models", old, print)
            raise AssertionError()
        except ValueError:
            pass
        assert old.read_bytes() == b"GGUForiginal"
    # an interrupted download continues from its partial file with a Range request
    data = b"GGUF" + bytes(range(256)) * 40
    digest = hashlib.sha256(data).hexdigest()
    meta = {"sha": "d" * 40, "siblings": [dict(rfilename="r.gguf", size=len(data), lfs=dict(sha256=digest))]}
    asked = []

    def ranged(url, start=0):
        asked.append(start)
        r = BytesIO(data[start:])
        r.status = 206 if start else 200
        return r

    dest = root / "cache/models--r--s/snapshots" / ("d" * 40) / "r.gguf"
    dest.parent.mkdir(parents=True)
    part = dest.with_name(dest.name + f".{digest[:12]}.part")
    part.write_bytes(data[:3000])
    with patch.object(updates, "info", return_value=meta), patch.object(updates, "fetch", side_effect=ranged):
        assert updates.fetch_model(root / "cache", "r/s", "r.gguf", lambda m: None).read_bytes() == data
    assert asked == [3000] and not part.exists(), asked
    # a server that ignores Range sends the whole file: the partial bytes are not counted twice
    dest.unlink()
    part.write_bytes(data[:3000])
    with (
        patch.object(updates, "info", return_value=meta),
        patch.object(
            updates, "fetch", side_effect=lambda url, start=0: setattr(r := BytesIO(data), "status", 200) or r
        ),
    ):
        assert updates.fetch_model(root / "cache", "r/s", "r.gguf", lambda m: None).read_bytes() == data
    print("PASS")


# A newer release of the program: at most one request a day, a beta only above the version in use.
import tempfile
from unittest.mock import patch
import importlib

real = importlib.reload(updates)
K = real.version_key
assert (
    K("0.1.0-alpha.1") == (0, 1, 0, 0, 1)
    and K("v0.1.0") == (0, 1, 0, 3, 0)
    and K("0.1.0-beta.1") > K("0.1.0-alpha.9")
    and K("0.1.0-rc.1") > K("0.1.0-beta.9")
    and K("0.1.0") > K("0.1.0-rc.9")
    and K("v0.2.0-alpha.1") > K("0.1.0")
    and K("2.7-beta.4") is None
    and K("nightly") is None
)
LIST = [
    dict(tag_name="v0.1.0-alpha.1", html_url="u1"),
    dict(tag_name="v0.1.0-alpha.3", html_url="u3"),
    dict(tag_name="v0.2.0", html_url="u8", draft=True),
    dict(tag_name="v2.7-beta.4", html_url="old"),
    dict(tag_name="weird"),
    dict(tag_name="v0.1.0-alpha.2", html_url="u2"),
]
assert (
    real.newer("0.1.0-alpha.2", LIST) == ("0.1.0-alpha.3", "u3", None)
    and real.newer("0.1.0-alpha.3", LIST) is None
    and real.newer("0.1.0", LIST) is None
)
assert real.newer("dev", LIST) is None
with tempfile.TemporaryDirectory() as d:
    state = Path(d) / "release-check.json"
    with patch.object(real, "info", return_value=LIST) as info:
        assert real.app_release("0.1.0-alpha.2", state, now=1000) == ("0.1.0-alpha.3", "u3", None)
        assert (
            real.app_release("0.1.0-alpha.2", state, now=1000 + 3600) == ("0.1.0-alpha.3", "u3", None)
            and info.call_count == 1
        )
        assert real.app_release("0.1.0-alpha.3", state, now=1000 + 3600) is None and info.call_count == 2
        assert (
            real.app_release("0.1.0-alpha.2", state, now=1000 + 90000) == ("0.1.0-alpha.3", "u3", None)
            and info.call_count == 3
        )
        assert "api.github.com/repos/imurd/imurd-ai/releases" in info.call_args[0][0]
print("Release check PASS")

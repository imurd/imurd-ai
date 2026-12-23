"""Portable Linux build: the app with a standalone Python 3.12 and its dependencies in one .tar.gz. Unpack and run
./start.sh: no system Python, venv or pip needed. Runs on Windows or Linux with Python 3.12 and pip; the tar is
written member by member, so the modes and links of the Python build survive on any host.

    python tools/build_linux.py [--out dist]
"""

import argparse
import ast
import hashlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# python-build-standalone, pinned build and checksum (glibc 2.17 and newer: every maintained x86-64 distribution).
PY_URL = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-unknown-linux-gnu-install_only.tar.gz"
PY_SHA = "bcf13b51a5db1de95ae4e72498c0d46f14dd79a7fee55b58cb7f4166687b9093"
SITE = "python/lib/python3.12/site-packages"
SKIP = ("check", "run-checks.bat", "bench/", "tools/", ".github/", ".git")
# Windows-only files of the app.
WINDOWS = (".bat", ".cs")
EXECUTABLE = ("start.sh", "chat.sh", "diagnostics.sh")


def version():
    tree = ast.parse((ROOT / "core.py").read_text(encoding="utf8"))
    return next(
        n.value.value for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "VERSION"
    )


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while buf := f.read(2**20):
            h.update(buf)
    return h.hexdigest()


def standalone(dist):
    path = dist / "python-linux.tar.gz"
    if not path.exists() or sha256(path) != PY_SHA:
        with urllib.request.urlopen(PY_URL, timeout=120) as r, open(path, "wb") as f:
            shutil.copyfileobj(r, f)
    if sha256(path) != PY_SHA:
        raise SystemExit("SHA-256 of the standalone Python does not match")
    return path


def wheels(target):
    """The dependencies for CPython 3.12 on x86-64 Linux, binary wheels only."""
    subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--quiet",
            "--only-binary=:all:",
            "--platform",
            "manylinux2014_x86_64",
            "--platform",
            "manylinux_2_17_x86_64",
            "--platform",
            "manylinux_2_28_x86_64",
            "--python-version",
            "3.12",
            "--implementation",
            "cp",
            "--target",
            str(target),
            "-r",
            str(ROOT / "requirements.txt"),
        ],
        check=True,
    )


def app_files():
    names = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    return [n for n in names if not n.startswith(SKIP) and not n.endswith(WINDOWS)]


def add_file(tar, path, arcname, mode):
    info = tar.gettarinfo(str(path), arcname)
    info.mode = mode
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    with open(path, "rb") as f:
        tar.addfile(info, f)


def build(dist):
    dist.mkdir(parents=True, exist_ok=True)
    name = f"imurd-ai-{version()}-linux-x64"
    archive = dist / f"{name}.tar.gz"
    python = standalone(dist)
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp) / "site"
        wheels(site)
        with tarfile.open(archive, "w:gz", compresslevel=9) as out:
            # The Python build as it is: links like bin/python3 -> python3.12 and the modes of its files.
            with tarfile.open(python) as src:
                for m in src.getmembers():
                    if not m.name.startswith("python/") or m.isdev():
                        continue
                    m.name = f"{name}/{m.name}"
                    m.uid = m.gid = 0
                    m.uname = m.gname = ""
                    out.addfile(m, src.extractfile(m) if m.isfile() else None)
            for path in sorted(site.rglob("*")):
                if path.is_file() and "__pycache__" not in path.parts:
                    add_file(
                        out,
                        path,
                        f"{name}/{SITE}/{path.relative_to(site).as_posix()}",
                        0o755 if path.suffix == ".so" else 0o644,
                    )
            for rel in app_files():
                add_file(out, ROOT / rel, f"{name}/{rel}", 0o755 if rel in EXECUTABLE else 0o644)
    digest = sha256(archive)
    # One line with LF: sha256sum -c reads CR as part of the file name.
    (dist / f"{archive.name}.sha256").write_bytes(f"{digest}  {archive.name}\n".encode())
    print(archive)
    print("SHA-256", digest)
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="dist")
    build(ROOT / parser.parse_args().out)

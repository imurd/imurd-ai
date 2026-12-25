from i18n import tr
import time
import hashlib
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import quote
import hardware
import system


def fetch(url, start=0):
    headers = {"User-Agent": "imurd-ai"}
    if start:
        headers["Range"] = f"bytes={start}-"
    return urlopen(Request(url, headers=headers), timeout=60)


def head(url, count):
    """The first count bytes of url, as a response to read from."""
    return urlopen(Request(url, headers={"User-Agent": "imurd-ai", "Range": f"bytes=0-{count - 1}"}), timeout=60)


def info(url):
    with fetch(url) as response:
        return json.load(response)


def download(url, path, digest, size, report):
    """Downloads into path and checks SHA-256. A partial path of an interrupted attempt is continued, not restarted."""
    if not re.fullmatch("[0-9a-f]{64}", digest or ""):
        raise ValueError(tr("Нет SHA-256, установка отменена"))
    done = path.stat().st_size if path.exists() else 0
    if done > size:
        path.unlink()
        done = 0
    if shutil.disk_usage(path.parent).free < size - done + 512 * 2**20:
        raise ValueError(tr("Недостаточно места"))
    h = hashlib.sha256()
    if done:
        with path.open("rb") as f:
            while buf := f.read(8 * 2**20):
                h.update(buf)
                report(
                    tr("Докачка · проверяю уже скачанные {f:.0f}/{done:.0f} MiB", f=f.tell() / 2**20, done=done / 2**20)
                )
    report(f"{100 * done / size:.0f}% · {path.name} · {size / 2**20:.1f} MiB")
    start = time.monotonic()
    with fetch(url, done) if done else fetch(url) as r:
        if done and r.status != 206:
            # The server ignored Range and sends the whole file.
            h = hashlib.sha256()
            done = 0
        with path.open("ab" if done else "wb") as f:
            while chunk := r.read(4 * 2**20):
                f.write(chunk)
                h.update(chunk)
                if f.tell() > size:
                    raise ValueError(tr("Сервер прислал лишние байты"))
                speed = (f.tell() - done) / max(0.01, time.monotonic() - start)
                report(
                    tr(
                        "{v:.1f}% · {f:.1f}/{size:.1f} MiB · {speed:.1f} MiB/s · осталось ≈{size2:.0f} с",
                        v=100 * f.tell() / size,
                        f=f.tell() / 2**20,
                        size=size / 2**20,
                        speed=speed / 2**20,
                        size2=(size - f.tell()) / max(speed, 1),
                    )
                )
    report(tr("Проверка SHA-256 · ") + path.name)
    if h.hexdigest() != digest or path.stat().st_size != size:
        path.unlink(missing_ok=True)
        raise ValueError(tr("Ошибка проверки SHA-256 или размера. Файл удалён, следующая попытка скачает его заново."))


def repo(path):
    name = next((p.name for p in path.parents if p.name.startswith("models--")), None)
    if name is None:
        raise ValueError(tr("Модель не из кеша Hugging Face: она обновляется в своей программе (LM Studio или Ollama)"))
    repo = name[8:].replace("--", "/")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or ".." in repo:
        raise ValueError(tr("Неизвестный репозиторий"))
    return repo


def snapshot(path):
    for p in path.parents:
        if p.parent.name == "snapshots":
            return p
    raise ValueError(tr("Требуется путь к snapshot Hugging Face"))


def model_meta(path):
    name = repo(path)
    snap = snapshot(path)
    rel = path.relative_to(snap).as_posix()
    if re.search(r"-\d{5}-of-\d{5}\.gguf$", rel, re.I):
        raise ValueError(tr("Обновление многотомных GGUF отдельно отключено"))
    return (name, snap, rel, *remote(name, rel))


def verify_file(path, digest, size, report):
    if path.stat().st_size != size:
        raise ValueError(tr("Размер локального файла отличается от ожидаемого"))
    h = hashlib.sha256()
    with path.open("rb") as f:
        while buf := f.read(8 * 2**20):
            h.update(buf)
            report(f"{f.tell() * 100 / size:.1f}% · SHA-256 · {path.name}")
    if h.hexdigest() != digest:
        raise ValueError(tr("SHA-256 не совпадает. Исходный файл не изменён."))


def remote(name, rel):
    """Revision, SHA-256 and size of one file in a Hugging Face repository."""
    data = info("https://huggingface.co/api/models/" + name + "?blobs=true")
    rev = data["sha"]
    if not re.fullmatch("[a-f0-9]{40}", rev):
        raise ValueError(tr("Некорректная ревизия"))
    item = next((x for x in data["siblings"] if x["rfilename"] == rel), None)
    if not item:
        raise ValueError(tr("В репозитории нет файла ") + rel)
    digest = item.get("lfs", {}).get("sha256", "")
    if not re.fullmatch("[0-9a-f]{64}", digest) or not item.get("size"):
        raise ValueError(tr("Нет размера или LFS SHA-256"))
    return rev, digest, item["size"]


def fetch_model(root, name, rel, report, save_as=None):
    """Download a catalog model into root/models--*/snapshots/<rev>/ and verify it. save_as: the path in the
    snapshot when it differs from the one in the repository (a part the repository keeps once for all files)."""
    good = lambda r: re.fullmatch(r"[\w.-]+(/[\w.-]+)*\.gguf", r) and ".." not in r
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", name) or ".." in name or not good(rel) or (save_as and not good(save_as)):
        raise ValueError(tr("Неизвестная модель"))
    rev, digest, size = remote(name, rel)
    dest = root / ("models--" + name.replace("/", "--")) / "snapshots" / rev / (save_as or rel)
    if dest.exists():
        verify_file(dest, digest, size, report)
        return dest
    return place(root, name, rel, rev, digest, size, dest, report)


def fetch_beside(model, name, rel, report):
    """A file of a repository saved beside model and verified: the projector, which llama.cpp finds there."""
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", name) or ".." in name or not re.fullmatch(r"[\w.-]+\.gguf", rel):
        raise ValueError(tr("Неизвестная модель"))
    rev, digest, size = remote(name, rel)
    dest = Path(model).parent / rel
    if dest.exists():
        verify_file(dest, digest, size, report)
        return dest
    return place(None, name, rel, rev, digest, size, dest, report)


def place(root, name, rel, rev, digest, size, dest, report):
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Kept after a broken connection: the next attempt continues it. The digest in the name keeps parts of
    # different revisions apart; the model list only sees *.gguf.
    file = dest.with_name(dest.name + f".{digest[:12]}.part")
    download("https://huggingface.co/" + name + "/resolve/" + rev + "/" + quote(rel), file, digest, size, report)
    with file.open("rb") as f:
        if f.read(4) != b"GGUF":
            file.unlink()
            raise ValueError(tr("Нет сигнатуры GGUF"))
    file.rename(dest)
    return dest


def model(root, path, report, offer=None):
    name, snap, rel, rev, digest, size = offer or model_meta(path)
    dest = root / ("models--" + name.replace("/", "--")) / "snapshots" / rev / rel
    if snap.name == rev or dest.exists():
        target = path if snap.name == rev else dest
        verify_file(target, digest, size, report)
        return target
    return place(root, name, rel, rev, digest, size, dest, report)


def backend_of(binary):
    # The Linux CPU build has no backend in its name: llama-<tag>-bin-ubuntu-x64.tar.gz.
    if "-bin-macos-" in binary:
        return "metal"
    m = re.search(r"-bin-(?:win|ubuntu)(?:-(cuda-[0-9.]+|vulkan|cpu))?-x64\.(?:zip|tar\.gz)$", binary)
    return (m[1] or "cpu") if m else (system.CUDA[-1][0] if system.CUDA else "cpu")


def asset_names(tag, backend):
    """Archive of the build and of the CUDA runtime (None for other backends) on this platform."""
    if system.MAC:
        # One build for Apple Silicon; Metal is part of it.
        return f"llama-{tag}-bin-macos-arm64.tar.gz", None
    part = "" if backend == "cpu" and not system.WINDOWS else "-" + backend
    binary = f"llama-{tag}-bin-{system.PLATFORM}{part}-x64{system.ARCHIVE}"
    if not backend.startswith("cuda"):
        return binary, None
    # The Windows runtime archive has no tag in its name, the Linux one has.
    runtime = (
        f"cudart-llama-bin-win-{backend}-x64.zip"
        if system.WINDOWS
        else f"cudart-llama-{tag}-bin-ubuntu-{backend}-x64.tar.gz"
    )
    return binary, runtime


def engine_meta(backend=None):
    backend = backend or ("metal" if system.MAC else system.CUDA[-1][0])
    # Numbered builds are published as pre-releases, and /latest may point to a release without Windows files.
    base = "https://api.github.com/repos/ggml-org/llama.cpp/releases"
    for tail in ["?per_page=10", "/latest"]:
        data = info(base + tail)
        for rel in data if isinstance(data, list) else [data]:
            tag = rel.get("tag_name", "")
            if not re.fullmatch("b[0-9]+", tag) or rel.get("draft"):
                continue
            assets = {a["name"]: a for a in rel["assets"]}
            binary, runtime = asset_names(tag, backend)
            if binary not in assets:
                continue
            if runtime is None or runtime in assets:
                return tag, assets, binary, runtime
    raise ValueError(tr("В последних релизах нет сборки {backend} x64", backend=backend))


def engine(root, report, offer=None):
    tag, assets, binary, runtime = offer or engine_meta()
    backend = backend_of(binary)
    dest = root / f"{tag}-{backend}"
    if (dest / system.SERVER).exists():
        return dest / system.SERVER
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        stage = Path(tmp) / "stage"
        stage.mkdir()
        for key in (binary, runtime):
            if key is None:
                continue
            if key not in assets:
                raise ValueError(tr("Нет CUDA runtime для этой сборки"))
            a = assets[key]
            file = Path(tmp) / key
            download(
                a["browser_download_url"], file, (a.get("digest") or "").removeprefix("sha256:"), a["size"], report
            )
            report(tr("Распаковка · ") + key)
            if key.endswith(".zip"):
                with zipfile.ZipFile(file) as z:
                    for i in z.infolist():
                        leaf = Path(i.filename).name
                        if re.fullmatch(r"[\w.+-]+\.(exe|dll)", leaf, re.I):
                            with z.open(i) as src, (stage / leaf).open("wb") as out:
                                shutil.copyfileobj(src, out)
            else:
                untar(file, stage)
        report(tr("Проверка --list-devices · ") + tag)
        check = subprocess.run(
            [str(stage / system.SERVER), "--list-devices"],
            cwd=stage,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=45,
        )
        device = hardware.DEVICE.get(backend)
        if check.returncode or (device and device.encode() not in check.stdout):
            raise ValueError(
                tr("Новая сборка не запустилась") + (tr(" или не обнаружила {device}", device=device) if device else "")
            )
        (stage / ".localai-build.json").write_text(
            json.dumps(
                dict(tag=f"{tag}-{backend}", sha=hashlib.sha256((stage / system.SERVER).read_bytes()).hexdigest())
            ),
            encoding="utf8",
        )
        stage.rename(dest)
    return dest / system.SERVER


def engine_tag(exe):
    """13517 for a build in versions/b13517-cuda-13.5, None for a build the program did not download."""
    m = re.match(r"b(\d+)-", Path(exe).parent.name)
    return int(m[1]) if m else None


def engine_release(exe, backend, state, now=None, fresh=False):
    """(tag, bytes to download, offer for engine()) of a llama.cpp build for backend newer than exe, or None.
    GitHub is asked at most once a day, unless fresh: only the list of releases is fetched, nothing about this
    computer is sent. The answer of the last day is kept in state."""
    mine = engine_tag(exe)
    if mine is None:
        return None
    now = now or time.time()
    try:
        saved = json.loads(state.read_text(encoding="utf8"))
    except (OSError, ValueError):
        saved = {}
    if fresh or now - saved.get("checked", 0) >= 86400 or saved.get("backend") != backend or "offer" not in saved:
        tag, assets, binary, runtime = engine_meta(backend)
        # Only the archives this computer needs are kept: the whole list of a release is large.
        offer = [tag, {k: assets[k] for k in (binary, runtime) if k}, binary, runtime]
        saved = dict(checked=now, backend=backend, offer=offer)
        tmp = state.with_suffix(".tmp")
        tmp.write_text(json.dumps(saved), encoding="utf8")
        tmp.replace(state)
    tag, assets, binary, runtime = saved["offer"]
    if int(tag[1:]) <= mine:
        return None
    return tag, sum(a["size"] for a in assets.values()), (tag, assets, binary, runtime)


def untar(file, stage):
    """Files of a Linux build archive, flattened into stage: the archive keeps them in one top folder.
    The 'data' filter refuses absolute paths, '..' and links that point outside."""
    with tempfile.TemporaryDirectory(dir=stage.parent) as tmp:
        with tarfile.open(file) as t:
            t.extractall(tmp, filter="data")
        for path in Path(tmp).rglob("*"):
            if (path.is_file() or path.is_symlink()) and re.fullmatch(r"[\w.+-]+", path.name):
                target = stage / path.name
                if target.exists() or target.is_symlink():
                    target.unlink()
                path.replace(target)


RELEASES = "https://api.github.com/repos/imurd/imurd-ai/releases?per_page=30"
PAGE = "https://github.com/imurd/imurd-ai/releases"


STAGES = {"alpha": 0, "beta": 1, "rc": 2}


def version_key(text):
    """SemVer: 0.1.0-alpha.1 → (0, 1, 0, 0, 1); the release 0.1.0 → (0, 1, 0, 3, 0), above its alphas, betas and
    release candidates. None for other text, the old two-number tags (2.7-beta.4) too: they belong to the program
    before 0.1.0 and are never offered as newer."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta|rc)\.(\d+))?", text.strip())
    if not m:
        return None
    stage = (STAGES[m[4]], int(m[5])) if m[4] else (3, 0)
    return (int(m[1]), int(m[2]), int(m[3]), *stage)


def archive(release, system=None):
    """The archive of a release for this system (win64 or linux-x64) as dict(name, url, size, sha), or None. Only a file of this repository's
    releases with the SHA-256 GitHub reports for it is accepted."""
    import upgrade

    system = system or upgrade.kind()
    if not system:
        return None
    version = release.get("tag_name", "").lstrip("v")
    name = f"imurd-ai-{version}-{system}" + (".zip" if system == "win64" else ".tar.gz")
    for a in release.get("assets") or []:
        url = a.get("browser_download_url") or ""
        sha = (a.get("digest") or "").removeprefix("sha256:")
        if (
            a.get("name") == name
            and url.startswith("https://github.com/imurd/imurd-ai/releases/download/")
            and re.fullmatch("[0-9a-f]{64}", sha)
            and isinstance(a.get("size"), int)
            and a["size"] > 0
        ):
            return dict(name=a["name"], url=url, size=a["size"], sha=sha)
    return None


def newer(current, releases):
    """(version, page, archive) of the newest published release above current, or None. A beta is offered only to
    someone who runs a beta or an older release."""
    mine = version_key(current)
    if mine is None:
        return None
    best = None
    for r in releases:
        key = version_key(r.get("tag_name", ""))
        if r.get("draft") or key is None or key <= mine:
            continue
        if best is None or key > best[0]:
            best = (key, r["tag_name"].lstrip("v"), r.get("html_url") or PAGE, archive(r))
    return best[1:] if best else None


def app_release(current, state, now=None):
    """Asks GitHub at most once a day which release is the newest. Only the list of releases is fetched: nothing
    about this computer is sent. Returns (version, page, archive) or None; the answer of the last day is kept in state."""
    now = now or time.time()
    try:
        saved = json.loads(state.read_text(encoding="utf8"))
    except (OSError, ValueError):
        saved = {}
    # An answer saved before the archive was part of it is asked again.
    if (
        now - saved.get("checked", 0) < 86400
        and saved.get("current") == current
        and (not saved.get("newer") or len(saved["newer"]) == 3)
    ):
        return tuple(saved["newer"]) if saved.get("newer") else None
    found = newer(current, info(RELEASES))
    tmp = state.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(checked=now, current=current, newer=found)), encoding="utf8")
    tmp.replace(state)
    return found

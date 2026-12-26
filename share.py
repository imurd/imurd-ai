"""Models of LM Studio and Ollama used in place, and our models shown in LM Studio, without copies.
LM Studio keeps plain .gguf files. Ollama keeps a GGUF blob named sha256-<hash> described by a manifest."""

from i18n import tr
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

AUXILIARY = ("mmproj", "mtp-", "dflash-", "dspark-", "eagle3-")
OLLAMA_MODEL = "application/vnd.ollama.image.model"


def lmstudio_dirs():
    home = Path.home()
    return [p for p in (home / ".lmstudio" / "models", home / ".cache" / "lm-studio" / "models") if p.is_dir()]


def ollama_dir():
    if os.environ.get("OLLAMA_MODELS"):
        return Path(os.environ["OLLAMA_MODELS"])
    own = Path.home() / ".ollama" / "models"
    # The Linux install script runs Ollama as a service user with its models here.
    service = Path("/usr/share/ollama/.ollama/models")
    return service if os.name != "nt" and not own.is_dir() and service.is_dir() else own


def is_gguf(path):
    try:
        with open(path, "rb") as f:
            return f.read(4) == b"GGUF"
    except OSError:
        return False


def lmstudio_models():
    out = {}
    for base in lmstudio_dirs():
        for p in base.rglob("*.gguf"):
            if p.is_file() and not p.name.lower().startswith(AUXILIARY):
                out[p] = "LM Studio · " + p.name
    return out


def ollama_models():
    """name:tag of each Ollama model whose weights are a GGUF blob."""
    out = {}
    base = ollama_dir()
    manifests = base / "manifests"
    if not manifests.is_dir():
        return out
    for m in manifests.rglob("*"):
        if not m.is_file():
            continue
        try:
            data = json.loads(m.read_text(encoding="utf8"))
        except (OSError, ValueError):
            continue
        layer = next((l for l in data.get("layers", []) if l.get("mediaType") == OLLAMA_MODEL), None)
        if not layer or not str(layer.get("digest", "")).startswith("sha256:"):
            continue
        blob = base / "blobs" / layer["digest"].replace(":", "-")
        if not is_gguf(blob):
            continue
        rel = m.relative_to(manifests).parts
        name = (rel[-3] + "/" if len(rel) >= 4 and rel[-3] != "library" else "") + rel[-2] + ":" + rel[-1]
        out.setdefault(blob, "Ollama · " + name)
    return out


_cache = (0.0, {})


def foreign():
    """Path -> label for models owned by other programs. Cached for two seconds: the model list asks often."""
    global _cache
    if time.monotonic() - _cache[0] > 2:
        _cache = (time.monotonic(), {**lmstudio_models(), **ollama_models()})
    return _cache[1]


def owner(path):
    path = Path(path).resolve()
    for base, name in [*((b, "LM Studio") for b in lmstudio_dirs()), (ollama_dir(), "Ollama")]:
        try:
            if path.is_relative_to(base.resolve()):
                return name
        except OSError:
            continue
    return None


def ours(path):
    """Whether path is a name the program itself gave a model in LM Studio (to_lmstudio: the folder imurd/)."""
    path = Path(path).resolve()
    for base in lmstudio_dirs():
        try:
            if path.is_relative_to((base / "imurd").resolve()):
                return True
        except OSError:
            continue
    return False


def our_names(path):
    """The other names of the file path that the program made in LM Studio (hard links in imurd/)."""
    try:
        st = Path(path).stat()
    except OSError:
        return []
    if st.st_nlink < 2:
        return []
    found = []
    for base in lmstudio_dirs():
        for q in (base / "imurd").glob("**/*.gguf"):
            try:
                s = q.stat()
            except OSError:
                continue
            if (s.st_dev, s.st_ino) == (st.st_dev, st.st_ino) and q.resolve() != Path(path).resolve():
                found.append(q)
    return found


def lms():
    return shutil.which("lms") or next(
        (
            str(p)
            for p in [Path.home() / ".lmstudio" / "bin" / ("lms.exe" if os.name == "nt" else "lms")]
            if p.is_file()
        ),
        None,
    )


def to_lmstudio(path, repo):
    """Show a model in LM Studio through a hard link: the same file under a second name, no extra space."""
    path = Path(path)
    if owner(path):
        raise ValueError(tr("Эта модель уже принадлежит ") + owner(path))
    tool = lms()
    user_repo = "imurd/" + repo.split("/")[-1]
    if tool:
        r = subprocess.run(
            [tool, "import", "--hard-link", "--yes", "--user-repo", user_repo, str(path)],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=120,
        )
        if r.returncode:
            raise ValueError(tr("LM Studio не принял файл: ") + (r.stderr or r.stdout)[-400:])
        return user_repo
    if not lmstudio_dirs():
        raise ValueError(tr("LM Studio не найден"))
    dest = lmstudio_dirs()[0] / user_repo / path.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        return user_repo
    try:
        os.link(path, dest)
    except OSError as e:
        raise ValueError(tr("Жёсткая ссылка возможна только на том же диске, что и LM Studio")) from e
    return user_repo

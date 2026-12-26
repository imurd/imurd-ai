from i18n import tr
import json
import os
import re
import time
import socket
import subprocess
import sqlite3
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
import psutil
import hardware
import children
import system
import share

# The name people see; the command, the files and the folders keep the technical name imurd.
NAME = tr("Искин")
VERSION = "0.1.0-alpha.4"
ROOT = Path(__file__).resolve().parent
# Personal data: settings.json, logs, the results database and the saved selection. The program folder by
# default; IMURD_HOME moves them, so the self-checks never read or change the settings of the person.
HOME = Path(os.environ.get("IMURD_HOME") or ROOT)
SETTINGS = HOME / "settings.json"
EXAMPLE = ROOT / "settings.example.json"


class SettingsError(ValueError):
    """settings.json cannot be read. The program must not start and must not overwrite it."""


def commit(root=None):
    """The commit a folder of the program was taken from, 7 characters; "" in an archive, which has no .git."""
    git = Path(root or ROOT) / ".git"
    try:
        head = (git / "HEAD").read_text(encoding="utf8").strip()
        if not head.startswith("ref: "):
            return head[:7]
        ref = head[5:]
        if (git / ref).is_file():
            return (git / ref).read_text(encoding="utf8").strip()[:7]
        for line in (git / "packed-refs").read_text(encoding="utf8").splitlines():
            if line.endswith(" " + ref):
                return line[:7]
    except OSError:
        pass
    return ""


def load_settings(path=SETTINGS):
    """Settings of the person, or the example before the first start. Reads only: init() writes the file."""
    try:
        return json.loads((path if path.exists() else EXAMPLE).read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise SettingsError(
            tr(
                "settings.json повреждён ({e}). Исправьте его или удалите: при запуске он будет создан заново из settings.example.json, свои профили придётся добавить снова.",
                e=e,
            )
        ) from None


# Importing this module reads settings and creates nothing. A broken settings.json does not stop the import: the
# example stands in, SETTINGS_ERROR keeps the reason, init() reports it and save_settings() refuses to write.
SETTINGS_ERROR = None
try:
    CFG = load_settings()
except SettingsError as e:
    SETTINGS_ERROR = str(e)
    CFG = load_settings(EXAMPLE)
PORT = CFG["port"]
URL = f"http://127.0.0.1:{PORT}"
LOGS = HOME / "logs"
DB = HOME / "results.db"
STATE = HOME / "state.json"
PROFILES = CFG["profiles"]
# Profiles defined in code. They are not written to settings.json unless the user changed them.
TEMPLATES = {}


def template(name, args, replace=False):
    if replace or name not in PROFILES:
        PROFILES[name] = list(args)
    TEMPLATES[name] = list(args)


for n in (8, 12, 16, 24):
    template(f"4K · {n}T", ["--fit", "on", "--fit-target", "1024", "-c", "4096", "-t", str(n)])
template("Diagnostic 4K", PROFILES["Auto 4K"] + ["--verbose"])
template("Резерв 1536", ["--fit", "on", "--fit-target", "1536", "-c", "4096", "-t", "12"])
template("Coding 16K", ["--fit", "on", "--fit-target", "1536", "-c", "16384", "-t", "12"])
# Large window for OpenCode. The q8_0 KV cache halves its memory; suits MoE and hybrid models such as Qwen3.6/3.8 35B-A3B.
template(
    "Coding 64K", ["-c", "65536", "--fit", "on", "--fit-target", "1024", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]
)
TUNE = [f"4K · {n}T" for n in (8, 12, 16, 24)] + ["Резерв 1536", "MoE CPU 4K"]


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def init():
    """Start of a program: stop on a broken settings.json, else create it from the example and the logs folder."""
    if SETTINGS_ERROR:
        raise SystemExit(SETTINGS_ERROR)
    HOME.mkdir(parents=True, exist_ok=True)
    if not SETTINGS.exists():
        SETTINGS.write_bytes(EXAMPLE.read_bytes())
    LOGS.mkdir(exist_ok=True)


def save_settings():
    if SETTINGS_ERROR:
        raise SettingsError(SETTINGS_ERROR)
    save(SETTINGS, dict(CFG, profiles={k: v for k, v in PROFILES.items() if TEMPLATES.get(k) != v}))


# Projectors and draft heads for speculative decoding are published next to models but are not chat models.
# Not chat models: projectors, drafters and the embedding model of the document search (docsearch.py).
AUXILIARY = ("mmproj", "mtp-", "dflash-", "dspark-", "eagle3-", "qwen3-embedding")
# A large model published in parts: name-00001-of-00003.gguf … llama.cpp is given the first part and finds the rest.
PART = re.compile(r"-(\d{5})-of-(\d{5})\.gguf$", re.I)


def parts(p):
    """All files of the model p: its parts in order when p is the first part of a split model, else [p]."""
    m = PART.search(p.name)
    if not m:
        return [p]
    stem = p.name[: m.start()]
    found = sorted(q for q in p.parent.glob(f"{stem}-*-of-{m[2]}.gguf") if PART.search(q.name))
    return found or [p]


def complete(p):
    """False for a split model with a part missing: llama.cpp would refuse it."""
    m = PART.search(p.name)
    return not m or len(parts(p)) == int(m[2])


def resident_size(p):
    """Bytes of the model p kept in memory: its files without the tensors read from disk on demand (gguf.LAZY)."""
    import gguf

    return model_size(p) - gguf.local_lazy(parts(p))


def model_size(p):
    return sum(q.stat().st_size for q in parts(p) if q.is_file())


def snapshot(p):
    """The revision folder of a model downloaded from Hugging Face (…/snapshots/<rev>), else None."""
    return next((a for a in Path(p).parents if a.parent.name == "snapshots"), None)


def projector(p):
    """The mmproj file that lets the model p read pictures: the only one beside it, or in the root of its revision
    when the model sits in a folder of the repository (Q4_K_M/…). The model must be the only one in its folder:
    in a folder of several models the projector could belong to another one, and llama.cpp would refuse to start."""
    first = lambda q: not PART.search(q.name) or PART.search(q.name)[1] == "00001"
    try:
        chats = [q for q in p.parent.glob("*.gguf") if not q.name.lower().startswith(AUXILIARY) and first(q)]
        if len(chats) != 1:
            return None
        snap = snapshot(p)
        for folder in [p.parent, *([snap] if snap and snap != p.parent else [])]:
            found = [q for q in folder.glob("*.gguf") if q.name.lower().startswith("mmproj")]
            if len(found) == 1:
                return found[0]
            if found:
                return None
    except OSError:
        return None
    return None


SPEC_FLAGS = {"--spec-type", "--model-draft", "-md", "--spec-draft-model", "--spec-default"}
# Of several sidecars of one repository (BF16, Q8_0, Q4_0) the one closest to the model's own precision is fine: Q8_0.
SIDECAR_ORDER = ("q8_0", "q4_0", "bf16", "f16")


def drafter(p):
    """How the model p can draft its own next tokens (multi-token prediction): ('embedded', None) when its files carry
    the MTP layer, ('sidecar', path) for an mtp-*.gguf beside it, else None. Same folder rules as projector()."""
    try:
        import gguf

        for q in parts(p):
            with q.open("rb") as h:
                if any(".nextn." in n for n in gguf.read_header(lambda n: (h.seek(0), h.read(n))[1], q.stat().st_size)):
                    return ("embedded", None)
        snap = snapshot(p)
        chats = [
            q
            for q in p.parent.glob("*.gguf")
            if not q.name.lower().startswith(AUXILIARY)
            and (not PART.search(q.name) or PART.search(q.name)[1] == "00001")
        ]
        if len(chats) != 1:
            return None
        for folder in [p.parent, *([snap] if snap and snap != p.parent else [])]:
            found = [q for q in folder.glob("*.gguf") if q.name.lower().startswith("mtp-")]
            if found:
                rank = lambda q: next(
                    (i for i, k in enumerate(SIDECAR_ORDER) if k in q.name.lower()), len(SIDECAR_ORDER)
                )
                return ("sidecar", min(found, key=lambda q: (rank(q), q.name)))
    except (OSError, ValueError):
        return None
    return None


def speculation(model, profile):
    """llama-server arguments for drafting: MTP when the model has the layer, unless settings.json says "mtp": false,
    and n-gram drafting from the text already in the conversation, unless it says "ngram": false.
    MTP is on by default since the ISTA Q3_K bench: 28/30 with it against 26/30 without, tasks 11-13 % faster.
    N-gram drafting (bench/spec_speed.py): a file given back with a small change came 6.1 times faster on gemma-4-E4B
    and 2 times on ISTA Q3_K, 1.33 times on top of MTP; new text kept its speed. That is what an agent does when it
    rewrites a file. A profile with its own speculative settings is left alone. Every drafted token is checked by the
    model itself, so the quality is the same; the wording may differ a little, since a checked batch rounds differently."""
    if SPEC_FLAGS & set(profile):
        return []
    found = drafter(model) if CFG.get("mtp", True) else None
    kinds = (["draft-mtp"] if found else []) + (["ngram-mod"] if CFG.get("ngram", True) else [])
    if not kinds:
        return []
    return [
        "--spec-type",
        ",".join(kinds),
        *(["--spec-draft-n-max", str(int(CFG.get("mtp_draft", 3)))] if found else []),
        *(["--model-draft", str(found[1])] if found and found[0] == "sidecar" else []),
    ]


def models():
    # Models of LM Studio and Ollama are run in place: no copy, no second download.
    own = [
        p
        for base in [Path(CFG["cache"]).expanduser(), ROOT / "models"]
        for p in base.glob("models--*/snapshots/*/**/*.gguf")
        if p.is_file() and not p.name.lower().startswith(AUXILIARY)
    ]
    # A hard link shared with LM Studio is one file: keep our path, skip the second name.
    seen = {(s.st_dev, s.st_ino) for s in map(Path.stat, own)}
    other = [p for p in share.foreign() if (p.stat().st_dev, p.stat().st_ino) not in seen]
    seen |= {(p.stat().st_dev, p.stat().st_ino) for p in other}
    # Files the person added by path (Другие модели…): run in place.
    added = [
        p for p in map(Path, CFG.get("models", [])) if p.is_file() and (p.stat().st_dev, p.stat().st_ino) not in seen
    ]
    # Of a split model only the first part is listed; later parts are loaded by llama.cpp with it.
    every = [p for p in [*own, *other, *added] if not (PART.search(p.name) and PART.search(p.name)[1] != "00001")]
    return sorted(every, key=model_size)


def model_label(p):
    label = share.foreign().get(p)
    m = PART.search(p.name)
    tags = "".join(
        [tr("  /  частей: {m}", m=m[2].lstrip("0")) if m else "", tr("  /  картинки") if projector(p) else ""]
    )
    size = f"{model_size(p) / 2**30:.2f} GiB"
    return f"{label}  /  {size}{tags}" if label else f"{p.name}  /  {size}{tags}  /  {p.parent.name[:8]}"


def servers():
    own = [Path(CFG["server"])] if CFG.get("server") else []
    return [*own, *sorted((ROOT / "versions").glob("*/" + system.SERVER), reverse=True)]


def owner():
    try:
        for c in psutil.net_connections("tcp"):
            if c.status == "LISTEN" and c.laddr.port == PORT and c.pid:
                return psutil.Process(c.pid)
    except psutil.Error:
        pass


def api(path, data=None, timeout=1, stream=None):
    req = Request(URL + path, json.dumps(data).encode() if data else None, {"Content-Type": "application/json"})
    with urlopen(req, timeout=timeout) as r:
        if not stream:
            return json.load(r)
        for line in r:
            if not line.startswith(b"data:"):
                continue
            payload = line[5:].strip()
            if payload == b"[DONE]":
                break
            stream(json.loads(payload))


def ready():
    try:
        return api("/health").get("status") == "ok"
    except Exception:
        return False


def gpu():
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "-i",
                "0",
                "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw",
                "--format=csv,noheader,nounits",
            ],
            timeout=3,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        if len(out.split(",")) != 5:
            return [None] * 5
        return [float(v) if re.fullmatch(r"[0-9.]+", v.strip()) else None for v in out.split(",")]
    except Exception:
        return [None] * 5


class Server:
    proc = None
    active = None
    log = None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, selection):
        exe, model, name = selection
        if self.alive():
            raise ValueError(tr("Сервер уже работает"))
        if not exe.is_file() or not model.is_file():
            raise FileNotFoundError(tr("Проверьте пути"))
        with socket.socket() as s:
            s.settimeout(0.35)
            if s.connect_ex(("127.0.0.1", PORT)) == 0:
                raise ValueError(tr("Порт занят. Настройки и тесты → Порт, CUDA и экспорт настроек"))
        profile = PROFILES[name]
        device = []
        if not {"-dev", "--device"} & set(profile):
            chosen = hardware.pick_devices(hardware.devices_for(exe))
            if chosen:
                device = ["--device", chosen]
        # A projector beside the model lets it read pictures (in the browser chat of llama-server).
        proj = projector(model) if not {"--mmproj", "-mm", "--no-mmproj"} & set(profile) else None
        if not complete(model):
            raise ValueError(tr("Не хватает частей модели ") + model.name + tr(": скачайте её заново"))
        args = [
            str(exe),
            "-m",
            str(model),
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
            "-np",
            "1",
            *device,
            *(["--mmproj", str(proj)] if proj else []),
            *speculation(model, profile),
            *([] if "-fa" in profile or "--flash-attn" in profile else ["-fa", "auto"]),
            *profile,
        ]
        LOGS.mkdir(parents=True, exist_ok=True)
        self.log = LOGS / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".log")
        with self.log.open("wb") as f:
            self.proc = subprocess.Popen(
                args, cwd=exe.parent, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, **children.options()
            )
        children.bind(self.proc)
        self.active = selection
        self.command = subprocess.list2cmdline(args)

    def stop(self):
        if self.alive():
            self.proc.terminate()
            try:
                self.proc.wait(6)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc = None
        self.active = None


def sample(n, abort):
    start = time.monotonic()
    first = None
    timings = {}

    def collect(data):
        nonlocal first
        if abort.is_set():
            raise InterruptedError(tr("Прервано"))
        if first is None and data.get("content"):
            first = time.monotonic() - start
        timings.update(data.get("timings") or {})

    api(
        "/completion",
        {
            "prompt": "Write a long technical guide on Linux memory management.",
            "stream": True,
            "temperature": 0,
            "seed": 42,
            "cache_prompt": False,
            "ignore_eos": True,
            "n_predict": n,
        },
        180,
        collect,
    )
    if timings.get("predicted_n") != n or not timings.get("predicted_per_second"):
        raise ValueError(tr("Нет полного замера timings"))
    return [timings["predicted_per_second"], timings.get("prompt_per_second", 0), 1000 * (first or 0)]


def history(row=None):
    with sqlite3.connect(DB) as db:
        db.execute("CREATE TABLE IF NOT EXISTS runs (stamp,model,engine,profile,args,speed,prompt,ttft,samples)")
        if row:
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?)", row)
        return db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 100").fetchall()

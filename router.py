"""Several models behind one llama-server (router mode): its web chat gets a list of models, each named with what it is
good for, and loads the chosen one on demand, one at a time. The launch options of the console apply to every model
that can use them. Only the models of this program are listed: the shared cache of llama.cpp is left out."""

import json
import re
import socket
import subprocess
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

import children
import core
import hardware
from i18n import tr

PRESET = "models.ini"
# Short llama-server options of the profiles and their long names, which a preset uses as keys.
LONG = {
    "-c": "ctx-size",
    "-ctk": "cache-type-k",
    "-ctv": "cache-type-v",
    "-fa": "flash-attn",
    "-t": "threads",
    "-tb": "threads-batch",
    "-np": "parallel",
    "-ngl": "gpu-layers",
    "-b": "batch-size",
    "-ub": "ubatch-size",
    "-md": "model-draft",
    "-mm": "mmproj",
    "-dev": "device",
}


def short_name(path):
    """Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf → Qwen4 35B A3B · Q4_K_M."""
    stem = core.PART.sub("", Path(path).name)
    stem = re.sub(r"\.gguf$", "", stem, flags=re.I)
    quant = re.search(r"[-_.]((?:I?Q\d[\w]*)|MXFP\d+|F16|BF16|F32)$", stem, re.I)
    base = stem[: quant.start()] if quant else stem
    return base.replace("-", " ").replace("_", " ").strip() + (" · " + quant[1] if quant else "")


def entry_of(path):
    """The catalog entry of a downloaded model, or None for a model of another source."""
    name = core.PART.sub("", Path(path).name)
    return next((e for e in hardware.CATALOG if core.PART.sub("", e["file"]) == name), None)


def model_id(path):
    """The model's name in the chat's list: Latin letters only. The chat page sends it in an HTTP header, which a
    browser refuses to send with other letters, and shows "Unable to connect to server"."""
    text = short_name(path).replace(" · ", " ")
    text = re.sub(r"[^A-Za-z0-9 ._+()-]", " ", text)
    return re.sub(r" +", " ", text).strip() or "model"


ENGLISH = None


def english(text):
    """The English of a text of the program (lang/en.json), else the text."""
    global ENGLISH
    if ENGLISH is None:
        import i18n

        ENGLISH = i18n.load("en")
    return ENGLISH.get(text, text)


def tags(path):
    """What the model is for and how fresh its knowledge is, as tags under its name in the chat's list.
    In English and plain letters: llama-server reads models.ini in the ANSI code page of Windows and spoils other
    letters; a comma separates tags, ";" and "#" start a comment."""
    entry = entry_of(path)
    suits = hardware.suits(Path(path).name)
    parts = [english(suits[0])] if suits else []
    if entry:
        parts += english(entry["note"]).split(" · ")
    dates = hardware.knowledge_dates(Path(path).name)
    if dates:
        parts.append(f"knowledge to {dates[0]}" if dates[0] else f"knowledge date not stated (released {dates[1]})")
    out = []
    for part in parts:
        part = part.replace("–", "-").replace("—", "-").replace(",", " /").replace("≈", "~")
        part = re.sub(r"[^\x20-\x7e]|[;#\[\]]", "", part)
        part = re.sub(r" +", " ", part).strip()
        if part and part not in out:
            out.append(part)
    return out


def context_use(log, limit=4 * 2**20):
    """How full the context window of the model loaded last is, from the router's log: {"name", "used", "ctx",
    "cut"} after its last answer, or None before one. cut: the server dropped the start of the conversation to make
    room (truncated = 1) or refused a request larger than the window; after either a model often loses the thread."""
    try:
        with open(log, "rb") as f:
            f.seek(max(0, Path(log).stat().st_size - limit))
            text = f.read().decode("utf8", errors="replace")
    except (OSError, TypeError):
        return None
    name = port = None
    ctx, last, cut = {}, {}, {}
    for line in text.splitlines():
        spawned = re.search(r"spawning server instance with name=(.*?) on port (\d+)", line)
        if spawned:
            name, port = spawned[1], spawned[2]
            last.pop(port, None)
            cut.pop(port, None)
            continue
        own = re.match(r"\[(\d+)\]", line)
        if not own:
            continue
        size = re.search(r"n_ctx_slot = (\d+)", line)
        if size:
            ctx[own[1]] = int(size[1])
        if "exceeds the available context size" in line:
            # The request did not fit at all: the server refused it, which is worse than a cut.
            cut[own[1]] = True
            continue
        done = re.search(r"stop processing: n_tokens = (\d+), truncated = (\d)", line)
        if done:
            last[own[1]] = int(done[1])
            cut[own[1]] = cut.get(own[1], False) or done[2] == "1"
    if port is None or port not in last or port not in ctx:
        return None
    return {"name": name, "used": last[port], "ctx": ctx[port], "cut": cut[port]}


def options(args):
    """A profile as preset lines: -c 32768 → ctx-size = 32768, a flag without a value → name = true."""
    lines, i = [], 0
    while i < len(args):
        key = args[i]
        nxt = args[i + 1] if i + 1 < len(args) else None
        # A value follows unless the next item is an option; -1 is a value.
        value = nxt if nxt is not None and (not nxt.startswith("-") or re.fullmatch(r"-\d+(\.\d+)?", nxt)) else None
        name = LONG.get(key, key.lstrip("-"))
        lines.append(f"{name} = {value if value is not None else 'true'}")
        i += 2 if value is not None else 1
    return lines


def preset(entries):
    """The text of models.ini for [(title, model path, llama-server arguments)]."""
    blocks = []
    for name, path, args in entries:
        blocks.append("\n".join([f"[{name}]", f"model = {path}", *options(args)]))
    return "\n\n".join(blocks) + "\n"


def model_args(model, profile, picture=False):
    """Arguments of one model as core.Server would start it: its profile, MTP and n-gram; the picture projector only
    with picture. A projector in video memory took a fifth of the text speed of Qwen4 on 8 GB (56 to 44 tokens/s):
    llama.cpp keeps a larger margin and a smaller batch, so the agent works on the entry without it."""
    proj = core.projector(model) if picture and not {"--mmproj", "-mm", "--no-mmproj"} & set(profile) else None
    return [
        "-np",
        "1",
        *(["--mmproj", str(proj)] if proj else []),
        *core.speculation(model, profile),
        *([] if "-fa" in profile or "--flash-attn" in profile else ["-fa", "auto"]),
        *profile,
    ]


# The keyless Exa search of OpenCode and of the research, here for the browser chat. Exa answers browsers itself
# (Access-Control-Allow-Origin: *), so the page talks to it directly: no proxy through llama-server.
EXA = "https://mcp.exa.ai/mcp"


def chat_settings(web):
    """Defaults of llama.cpp's chat: Exa among its MCP servers, on with the web option. The chat takes them on its first
    visit only, for the settings the person has not changed; later the switch is in the chat's settings, MCP."""
    # The page sends no header of its own to Exa; its key goes in the address, which Exa reads as well.
    exa_key = str(core.CFG.get("exa_key") or "").strip()
    url = EXA + "?" + urllib.parse.urlencode({"exaApiKey": exa_key}) if exa_key else EXA
    servers = [{"id": "exa", "name": "Exa", "url": url, "enabled": bool(web)}]
    return {"enableMcp": True, "mcpServers": json.dumps(servers)}


class Router:
    """llama-server in router mode, started and stopped like core.Server."""

    proc = None
    log = None

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self, exe, entries, chat=None):
        """chat: settings of the browser chat (chat_settings), for builds that take --webui-config."""
        with socket.socket() as s:
            s.settimeout(0.35)
            if s.connect_ex(("127.0.0.1", core.PORT)) == 0:
                raise ValueError(tr("Порт {port} занят другой программой.", port=core.PORT))
        path = core.HOME / PRESET
        path.write_text(preset(entries), encoding="utf8")
        # An empty folder as the cache of llama.cpp: its list holds only the models of this program.
        cache = core.HOME / "router-cache"
        cache.mkdir(parents=True, exist_ok=True)
        args = [
            str(exe),
            "--models-preset",
            str(path),
            "--models-max",
            "1",
            "--host",
            "127.0.0.1",
            "--port",
            str(core.PORT),
            *(["--webui-config", json.dumps(chat, ensure_ascii=False)] if chat else []),
        ]
        core.LOGS.mkdir(parents=True, exist_ok=True)
        self.log = core.LOGS / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-router.log")
        env = dict(__import__("os").environ, LLAMA_CACHE=str(cache))
        with self.log.open("wb") as f:
            self.proc = subprocess.Popen(
                args,
                cwd=Path(exe).parent,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=f,
                stderr=subprocess.STDOUT,
                **children.options(),
            )
        children.bind(self.proc)

    def stop(self):
        if self.alive():
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc = None


def listed():
    """{name: status} of the models the router knows."""
    out = {}
    for m in core.api("/v1/models", None, 5)["data"]:
        status = m.get("status", {})
        # A model whose server exited (a wrong option, too little memory) stays "unloaded" with failed set.
        out[m["id"]] = "failed" if status.get("failed") else status.get("value")
    return out


def load(name, wait=300, report=lambda text: None, alive=lambda: True):
    """Loads a model of the list and waits until it answers."""
    core.api("/models/load", {"model": name}, 30)
    start = time.monotonic()
    while time.monotonic() - start < wait:
        if not alive():
            raise RuntimeError(tr("Сервер остановился"))
        state = listed().get(name)
        if state == "loaded":
            return
        if state in ("failed", "error"):
            raise RuntimeError(tr("Модель не запустилась: ") + short(name))
        report(int(time.monotonic() - start))
        time.sleep(1)
    raise TimeoutError(tr("Модель не загрузилась за {s} с: ", s=wait) + short(name))


def short(name):
    """The model's name without its description, for messages."""
    return name.split(" — ")[0]


def context(name):
    props = core.api("/props?model=" + urllib.parse.quote(name), None, 10)
    return int(props.get("default_generation_settings", {}).get("n_ctx") or props.get("n_ctx") or 0)


def ready():
    try:
        return isinstance(core.api("/v1/models", None, 2).get("data"), list)
    except (OSError, ValueError, json.JSONDecodeError):
        return False

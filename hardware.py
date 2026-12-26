"""Hardware detection and llama.cpp build choice. Read-only: the registry on Windows, /sys and lspci on Linux,
nvidia-smi and psutil."""

from i18n import tr
import re
import subprocess
import platform
from pathlib import Path
import psutil
import system

VENDORS = {"10de": "NVIDIA", "1002": "AMD", "8086": "Intel"}
BACKENDS = (
    {"metal": "Apple Silicon · Metal", "cpu": tr("Только процессор")}
    if system.MAC
    else {
        **{k: "NVIDIA · CUDA " + k[5:7] for k, _ in system.CUDA},
        "vulkan": "Vulkan · AMD, Intel, NVIDIA",
        "cpu": tr("Только процессор"),
    }
)
# The device name --list-devices prints for a working build of each backend.
# Metal's device name differs between llama.cpp versions, so a Metal build is only checked to start.
DEVICE = {**{k: "CUDA0" for k, _ in system.CUDA}, "vulkan": "Vulkan0", "metal": None, "cpu": None}
CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"


def integrated(vendor, name):
    if vendor == "Intel":
        return not re.search(r"Arc.*\b[AB]\d{3}", name)
    if vendor == "AMD":
        return bool(re.search(r"Radeon\(TM\)( \d+M)? Graphics|Vega \d+ Graphics|Radeon Graphics", name))
    return False


def registry_gpus():
    try:
        import winreg
    except ImportError:
        return []
    out = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASS)
    except OSError:
        return []
    with root:
        i = 0
        while True:
            try:
                key = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            if not key.isdigit():
                continue
            try:
                with winreg.OpenKey(root, key) as sub:

                    def get(name):
                        try:
                            return winreg.QueryValueEx(sub, name)[0]
                        except OSError:
                            return None

                    ven = re.search(r"ven_([0-9a-f]{4})", (get("MatchingDeviceId") or "").lower())
                    if not ven or ven[1] not in VENDORS:
                        continue
                    size = get("HardwareInformation.qwMemorySize") or get("HardwareInformation.MemorySize") or 0
                    if isinstance(size, bytes):
                        size = int.from_bytes(size[:8], "little")
                    out.append(dict(vendor=VENDORS[ven[1]], name=get("DriverDesc") or "?", vram_mib=int(size) // 2**20))
            except OSError:
                continue
    return out


def sysfs_gpus(root=Path("/sys/class/drm")):
    """GPUs of a Linux machine: PCI vendor from sysfs, name from lspci, VRAM where the driver reports it (amdgpu)."""
    out = []
    for card in sorted(root.glob("card[0-9]*")):
        dev = card / "device"
        if "-" in card.name or not (dev / "vendor").is_file():
            continue
        vendor = (dev / "vendor").read_text().strip().lower().removeprefix("0x")
        if vendor not in VENDORS:
            continue
        device = (dev / "device").read_text().strip().lower().removeprefix("0x") if (dev / "device").is_file() else ""
        name = VENDORS[vendor] + " " + device
        try:
            line = subprocess.run(
                ["lspci", "-mm", "-d", f"{vendor}:{device}"], capture_output=True, text=True, timeout=5
            ).stdout.splitlines()
            fields = re.findall(r'"([^"]*)"', line[0]) if line else []
            if len(fields) >= 3:
                name = fields[1].split(" [")[0] + " " + fields[2]
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            vram = int((dev / "mem_info_vram_total").read_text()) // 2**20
        except (OSError, ValueError):
            vram = 0
        out.append(dict(vendor=VENDORS[vendor], name=name, vram_mib=vram))
    return out


def nvidia():
    """Exact VRAM per NVIDIA GPU and the CUDA version the driver supports."""
    try:
        head = subprocess.run(["nvidia-smi"], capture_output=True, text=True, timeout=8).stdout
        rows = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=8,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return [], None
    m = re.search(r"CUDA (?:UMD )?Version:\s*(\d+)\.(\d+)", head)
    gpus = []
    for line in rows.splitlines():
        name, _, mem = line.rpartition(",")
        if mem.strip().isdigit():
            gpus.append(dict(vendor="NVIDIA", name=name.strip(), vram_mib=int(mem)))
    return gpus, (int(m[1]), int(m[2])) if m else None


def apple_gpu(ram_gib):
    """Apple Silicon: the GPU shares the RAM; macOS lets it use about two thirds of it."""
    try:
        name = subprocess.run(
            ["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True, timeout=5
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        name = ""
    return dict(vendor="Apple", name=name or "Apple Silicon", vram_mib=int(ram_gib * 1024 * 2 / 3), integrated=False)


def detect():
    if system.MAC:
        ram = psutil.virtual_memory().total / 2**30
        gpus = [apple_gpu(ram)] if platform.machine().lower() == "arm64" else []
        return dict(
            gpus=gpus,
            cuda=None,
            ram_gib=round(ram, 1),
            cores=psutil.cpu_count(False) or 4,
            threads=psutil.cpu_count() or 4,
            arch=platform.machine().lower(),
        )
    found, cuda = nvidia()
    for g in registry_gpus() if system.WINDOWS else sysfs_gpus():
        if g["vendor"] == "NVIDIA" and found:
            continue
        found.append(g)
    for g in found:
        g["integrated"] = integrated(g["vendor"], g["name"])
    ram = psutil.virtual_memory()
    return dict(
        gpus=found,
        cuda=cuda,
        ram_gib=round(ram.total / 2**30, 1),
        cores=psutil.cpu_count(False) or psutil.cpu_count() or 4,
        threads=psutil.cpu_count() or 4,
        arch=platform.machine().lower(),
    )


def choose(hw):
    """Best build for this machine and the GPU it targets."""
    apple = next((g for g in hw["gpus"] if g["vendor"] == "Apple"), None)
    if apple:
        return "metal", apple
    dgpu = [g for g in hw["gpus"] if not g["integrated"]]
    nv = max((g for g in dgpu if g["vendor"] == "NVIDIA"), key=lambda g: g["vram_mib"], default=None)
    if nv and hw["cuda"]:
        for backend, need in system.CUDA:
            if tuple(hw["cuda"]) >= need:
                return backend, nv
    best = max(dgpu, key=lambda g: g["vram_mib"], default=None)
    if best:
        return "vulkan", best
    # Integrated graphics shares system RAM. The CPU build is the reliable default; Vulkan can be chosen manually.
    return "cpu", None


def build_backend(folder):
    """Backend of an installed llama.cpp folder, judged by the ggml libraries next to llama-server."""
    if not (folder / system.SERVER).is_file():
        return None
    names = {
        p.name.lower()
        for p in folder.iterdir()
        if ".dll" in p.name.lower() or ".so" in p.name.lower() or p.suffix == ".dylib"
    }
    if system.MAC:
        return "metal" if any("metal" in n for n in names) or any(folder.glob("*.dylib")) else "cpu"
    cuda13 = any(n.startswith(("cudart64_13", "libcudart.so.13")) for n in names)
    if names & {"ggml-cuda.dll", "libggml-cuda.so"}:
        return system.CUDA[0][0] if cuda13 else system.CUDA[1][0]
    if names & {"ggml-vulkan.dll", "libggml-vulkan.so"}:
        return "vulkan"
    return "cpu"


def parse_devices(text):
    return [(m[1], m[2], int(m[3])) for m in re.finditer(r"^\s*(\w+\d+): (.+?) \((\d+) MiB", text, re.M)]


def device_vendor(name):
    low = name.lower()
    return (
        "NVIDIA" if "nvidia" in low else "AMD" if "amd" in low or "radeon" in low else "Intel" if "intel" in low else ""
    )


def pick_devices(devices):
    """--device value that keeps the model off integrated graphics when a discrete GPU exists. None means all."""
    discrete = [d for d in devices if not integrated(device_vendor(d[1]), d[1])]
    if not discrete or len(discrete) == len(devices):
        return None
    return ",".join(d[0] for d in discrete)


_devices = {}


def devices_for(exe):
    s = exe.stat()
    key = (str(exe), s.st_mtime_ns)
    if key not in _devices:
        try:
            out = subprocess.run(
                [str(exe), "--list-devices"],
                cwd=exe.parent,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=30,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        _devices[key] = parse_devices(out)
    return _devices[key]


GIB = 2**30
# GGUF from ggml-org (official llama.cpp conversions), one from ISTA-DASLab. active_gib: weights read per token,
# lower for MoE. parts and saved: the files of a split model in the repository and their names on disk.
# lazy_gib: per-layer embeddings that stay on disk (gguf.LAZY), read from the headers of these files.
CATALOG = [
    dict(
        repo="ggml-org/Qwen3.5-0.8B-GGUF",
        file="Qwen3.5-0.8B-Q8_0.gguf",
        gib=0.78,
        active_gib=0.78,
        note=tr("очень слабый ПК · короткие ответы"),
    ),
    dict(
        repo="ggml-org/gemma-4-E2B-it-GGUF",
        file="gemma-4-E2B-it-Q4_0.gguf",
        gib=2.65,
        lazy_gib=1.23,
        active_gib=1.42,
        note=tr("8 ГБ ОЗУ без видеокарты"),
    ),
    dict(
        repo="ggml-org/Qwen3.5-4B-GGUF",
        file="Qwen3.5-4B-Q4_K_M.gguf",
        gib=2.82,
        active_gib=2.82,
        note=tr("8 ГБ ОЗУ · чат и код"),
    ),
    dict(
        repo="ggml-org/gemma-4-E4B-it-GGUF",
        file="gemma-4-E4B-it-Q4_0.gguf",
        gib=4.28,
        lazy_gib=1.48,
        active_gib=2.8,
        note=tr("12–16 ГБ ОЗУ"),
    ),
    dict(
        repo="ggml-org/gemma-4-12B-it-GGUF",
        file="gemma-4-12B-it-Q4_0.gguf",
        gib=6.72,
        active_gib=6.72,
        note=tr("видеокарта 8 ГБ"),
    ),
    dict(
        repo="ggml-org/gpt-oss-20b-GGUF",
        file="gpt-oss-20b-MXFP4.gguf",
        gib=11.28,
        active_gib=2.0,
        note=tr("MoE · 16 ГБ ОЗУ, быстро и на процессоре"),
    ),
    dict(
        repo="ggml-org/gemma-4-26B-A4B-it-GGUF",
        file="gemma-4-26B-A4B-it-Q4_0.gguf",
        gib=13.61,
        active_gib=2.3,
        note=tr("MoE · 24 ГБ ОЗУ"),
    ),
    dict(
        repo="ggml-org/Qwen3.6-35B-A3B-GGUF",
        file="Qwen3.6-35B-A3B-Q4_K_M.gguf",
        gib=19.13,
        active_gib=1.8,
        note=tr("MoE · 32 ГБ ОЗУ + видеокарта"),
    ),
    # Not ggml-org: the GSQ-RCO quantization of ISTA-DASLab (IST Austria). 28 of 30 agent tasks with MTP, about two
    # minutes a task on an RTX 4070 Laptop. Its n-gram table is kept once in ngram/ and saved as part 2 (saved=).
    dict(
        repo="ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF",
        file="Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf",
        parts=["Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf", "ngram/Qwen4-35B-A3B-ngram-Q8_0.gguf"],
        saved=["Qwen4-35B-A3B-GSQ-RCO-Q3_K-00001-of-00002.gguf", "Qwen4-35B-A3B-GSQ-RCO-Q3_K-00002-of-00002.gguf"],
        gib=35.74,
        lazy_gib=20.27,
        # Pictures: the projector of the same model from ggml-org, 0.6 GB.
        mmproj="mmproj-Qwen4-35B-A3B-Q8_0.gguf",
        mmproj_repo="ggml-org/Qwen4-35B-A3B-GGUF",
        active_gib=1.33,
        note=tr("MoE · 24–32 ГБ ОЗУ + видеокарта · лучший в замере, нужен SSD"),
    ),
    dict(
        repo="ggml-org/Qwen3.8-27B-GGUF",
        file="Qwen3.8-27B-Q4_K_M.gguf",
        gib=18.07,
        active_gib=18.07,
        note=tr("видеокарта от 24 ГБ"),
    ),
    dict(
        # Recommended only where all of it fits in video memory (gpu_only): on an 8 GB card it solved as many tasks as
        # the ISTA Q3_K (28 of 30) at five times the time. Its MTP layer is a file beside it.
        repo="ggml-org/Qwen4-35B-A3B-GGUF",
        file="Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf",
        parts=[
            "Qwen4-35B-A3B-Q4_K_M-00001-of-00003.gguf",
            "Qwen4-35B-A3B-Q4_K_M-00002-of-00003.gguf",
            "Qwen4-35B-A3B-Q4_K_M-00003-of-00003.gguf",
            "mtp-Qwen4-35B-A3B-Q8_0.gguf",
        ],
        gib=32.52,
        active_gib=1.9,
        gpu_only=True,
        note=tr("MoE · видеокарта от 40 ГБ: целиком в ней, 4 бита вместо 3; на 8 ГБ в 5 раз медленнее Q3_K"),
    ),
    # A niche model is never the recommended default and is not offered to download on its own: it is reached through
    # its profile. WhiteRabbitNeo is a Qwen 2.5 Coder 7B fine-tuned on offensive and defensive security data; it does
    # not refuse to write an exploit or analyse a vulnerability. Only for authorized testing: your own systems or a
    # bug-bounty scope. Apache-2.0 on the GGUF repository, with the vendor's own usage restrictions on top.
    dict(
        repo="mitkox/WhiteRabbitNeo-2.5-Qwen-2.5-Coder-7B-Q4_0-GGUF",
        file="whiterabbitneo-2.5-qwen-2.5-coder-7b-q4_0.gguf",
        gib=4.13,
        active_gib=4.13,
        niche="security",
        note=tr("пентест и баг-баунти · только авторизованные цели · видеокарта 8 ГБ"),
    ),
]
RESERVE_GIB = 2.5

# What to give a model of this size: (billions of parameters below, suitable, not suitable). A guide by size: own
# measurements exist for the 35B-A3B models (Qwen3.8 20-21, Qwen4 28, the ISTA Q3_K of Qwen4 26-28 of 30 small
# tasks) and, much fewer, for Qwen3.5-4B.
# What a model knows ends at its training data. (pattern of the file name, knowledge cutoff, release), months.
# Stated by the vendor for Gemma and gpt-oss; Qwen publishes no cutoff, only the release, which is an upper bound.
# Sources (checked 2026-12-24): huggingface.co/google/gemma-4-E4B-it ("cutoff date of January 2025"),
# ai.google.dev/gemma/docs/core/model_card_3 (August 2024), the gpt-oss model card of OpenAI (June 2024),
# github.com/QwenLM release logs (Qwen3.5 2026-03, Qwen3.6 2026-04, Qwen3.8 2026-08, Qwen4 2026-12).
KNOWLEDGE = [
    (r"gemma-4", "2025-01", "2026-03"),
    (r"gemma-3", "2024-08", "2025-03"),
    (r"gpt-oss", "2024-06", "2025-08"),
    (r"qwen4", None, "2026-12"),
    (r"qwen3\.8", None, "2026-08"),
    (r"qwen3\.6", None, "2026-04"),
    (r"qwen3\.5", None, "2026-03"),
]


def knowledge_dates(name):
    """(cutoff, release) as "MM.YYYY" (cutoff None when not published), or None for a model the table does not know."""
    found = next((k for k in KNOWLEDGE if re.search(k[0], name, re.I)), None)
    if not found:
        return None
    month = lambda ym: ym[5:] + "." + ym[:4] if ym else None
    return month(found[1]), month(found[2])


def knowledge(name):
    """How fresh the model's knowledge is, for its description; None for a model the table does not know."""
    dates = knowledge_dates(name)
    if not dates:
        return None
    cutoff, released = dates
    month = lambda m: m
    return (
        tr("знания до {m}", m=month(cutoff)) if cutoff else tr("дата знаний не указана, выпуск {m}", m=month(released))
    )


SUITS = [
    (
        3,
        tr("проверить, что всё запускается, короткие вопросы в чате"),
        tr("задания с кодом: для них модель слишком слаба"),
    ),
    (
        9,
        tr("чат, объяснить код, правка в одном файле"),
        tr("новые приложения, правки в нескольких файлах; факты проверяйте, может выдумывать"),
    ),
    (20, tr("чат, правки в одном-двух файлах, тесты по описанию"), tr("большие переделки")),
    (
        10**6,
        tr("небольшие правки, тесты, простые страницы и программы"),
        tr("большие переделки, серверы и безопасность без проверки человеком"),
    ),
]


def suits(name):
    """(suitable, not suitable) by the size in the model's file name, or None when the name does not tell it."""
    size = re.search(r"(?<![\w.])[a-z]?(\d+(?:\.\d+)?)b(?![a-z])", name, re.I)
    return next((yes, no) for limit, yes, no in SUITS if float(size[1]) < limit) if size else None


def budget(hw, backend):
    """Memory a model may use: most of the RAM plus VRAM of the target GPU."""
    gpu = 0 if backend == "cpu" else (choose(hw)[1] or {}).get("vram_mib", 0) / 1024
    ram = hw["ram_gib"] - RESERVE_GIB - max(0, hw["ram_gib"] - 16) * 0.1
    # Unified memory: what the GPU takes is not available to the CPU side any more.
    if backend == "metal":
        ram -= gpu
    return max(0.5, ram), gpu


def resident(entry):
    """GiB the model keeps in memory: its files without the tensors llama.cpp reads from disk on demand."""
    return entry["gib"] - (entry.get("lazy_gib") or 0)


def rate(entry, hw, backend):
    """(fits, fast, explanation). Speed is limited by the memory the active weights are read from."""
    ram, vram = budget(hw, backend)
    need = resident(entry) * 1.1 + 0.75
    if need > ram + vram * 0.9:
        return False, False, tr("нужно ≈{need:.0f} ГиБ памяти", need=need)
    on_gpu = vram and resident(entry) * 1.1 <= vram * 0.9
    if on_gpu:
        return True, True, tr("целиком в видеопамяти")
    # Weights spill to RAM: dense models become slow, MoE stays usable because few weights are read per token.
    fast = entry["active_gib"] <= (3.0 if vram else 2.9)
    return True, fast, (tr("часть в ОЗУ") if vram else tr("в ОЗУ")) + ("" if fast else tr(" · медленно"))


def cache_ram(ram_gib):
    """MiB of llama-server's prompt cache in memory for this much RAM, or None for its own 8 GiB. The default took up to
    8 GiB beside a model that already filled 32 GiB of RAM, and the whole PC lagged; 64 MiB a GiB keeps it near 6 %.
    Unknown RAM (0) keeps the default."""
    mib = int(ram_gib) * 64
    return mib if 0 < mib < 8192 else None


def recommend(hw, backend):
    rated = [(e, *rate(e, hw, backend)) for e in CATALOG]
    ram, vram = budget(hw, backend)
    # The recommendation leaves room for at least an 8K context.
    # A niche model (security) is never the default: it is chosen through its profile, not recommended on its own.
    good = [
        r for r in rated if r[1] and r[2] and not r[0].get("niche") and ram + vram * 0.9 - resident(r[0]) * 1.1 >= 2.5
    ]
    # A gpu_only model is the best only where all of it fits in video memory with room for the context; elsewhere a
    # smaller quant of it does as well, faster.
    whole = [r for r in good if r[0].get("gpu_only") and vram and resident(r[0]) * 1.1 + 2.5 <= vram * 0.9]
    good = whole or [r for r in good if not r[0].get("gpu_only")]
    best = max(good, key=lambda r: r[0]["gib"], default=None) or next((r for r in rated if r[1]), None)
    return rated, best[0] if best else CATALOG[0]


def profile(hw, backend, model_gib):
    """Launch arguments for this machine: context from spare memory, quantized KV cache when memory is tight."""
    ram, vram = budget(hw, backend)
    spare = ram + vram * 0.9 - model_gib * 1.1
    # Jobs need 24K with OpenCode (12K with pi): its own prompt takes about 9K, and below 24K it compacts the history
    # at once and a small model loops instead of working (measured on gemma-4-E2B, bench/RESULTS.md, 2026-12-26). A
    # q8_0 KV cache for 24K is about 1 GiB, so it fits once about 2 GiB of memory is spare; a tighter PC gets less and
    # OpenCode is out of reach there anyway (window_advice warns).
    ctx = 32768 if spare >= 8 else 24576 if spare >= 2 else 8192 if spare >= 1 else 4096
    args = ["-c", str(ctx)]
    if backend == "cpu":
        args += ["-t", str(hw["cores"]), "-tb", str(hw["threads"])]
    else:
        args += ["--fit", "on", "--fit-target", "1024"]
    if spare < 6 or hw["ram_gib"] <= 16:
        args += ["-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]
    return tr("Этот ПК · {ctx}K", ctx=ctx // 1024), args


def describe(hw):
    gpus = ", ".join(
        tr("{name} · {vram_mib:.0f} ГиБ", name=g["name"], vram_mib=g["vram_mib"] / 1024)
        + (tr(" (встроенная)") if g["integrated"] else "")
        for g in hw["gpus"]
    ) or tr("видеокарта не найдена")
    cuda = tr(" · драйвер CUDA {v}.{v2}", v=hw["cuda"][0], v2=hw["cuda"][1]) if hw["cuda"] else ""
    return tr(
        "{gpus}{cuda} · ОЗУ {ram_gib:.0f} ГиБ · ядер {cores}/{threads}",
        gpus=gpus,
        cuda=cuda,
        ram_gib=hw["ram_gib"],
        cores=hw["cores"],
        threads=hw["threads"],
    )

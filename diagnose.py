"""Non-destructive checks only. No model download or version replacement."""

from i18n import tr
import subprocess
import shutil
import sys
from pathlib import Path
import core
import updates
import lab
import companions

f = core.ROOT / "diagnostics.txt"


def log(s):
    print(s, flush=True)
    with f.open("a", encoding="utf-8") as out:
        out.write(str(s) + "\n")


def check(label, fn):
    try:
        log(f"{label} · {fn()}")
    except Exception as e:
        log(tr("{label} · ошибка · {kind} · {e}", label=label, kind=type(e).__name__, e=e))


def device():
    exe = str(next(iter(core.servers()), "llama-server.exe"))
    c = subprocess.run(
        [exe, "--list-devices"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=Path(exe).parent, timeout=25
    )
    return tr("код {returncode} · ", returncode=c.returncode) + c.stdout.decode(errors="replace")[-1200:]


def versions():
    seen = set()
    for path in core.models():
        try:
            name = updates.repo(path)
        except Exception:
            continue
        if (
            name
            not in (
                "ggml-org/Qwen3.6-35B-A3B-GGUF",
                "empero-ai/Qwen3.8-35B-A3B-Distill-GGUF",
                "ggml-org/gemma-3-1b-it-GGUF",
            )
            or name in seen
        ):
            continue
        seen.add(name)
        check(name, lambda: updates.model_meta(path)[3])  # noqa: B023


if __name__ == "__main__":
    log(f"{core.NAME} {core.VERSION} · " + core.datetime.now().isoformat(timespec="seconds"))
    if core.SETTINGS_ERROR:
        log(core.SETTINGS_ERROR)
    log("Python " + sys.version.split()[0])
    companions.activate()
    for tool in ["git", "docker", "opencode", "nvidia-smi"]:
        log(tool + (tr(" · найден") if shutil.which(tool) else tr(" · нет в PATH")))
    check("CUDA", device)
    check("GPU % / MiB / MiB / °C / W", core.gpu)
    check("GGUF", lambda: len(core.models()))
    if core.ready():
        check(tr("Контекст"), lab.context)
        check(tr("Модели API"), lambda: len(core.api("/v1/models")["data"]))
    else:
        log(tr("API не запущен или не готов"))
    check("GitHub CUDA 12", lambda: updates.engine_meta()[0])
    versions()
    log(tr("Завершено"))

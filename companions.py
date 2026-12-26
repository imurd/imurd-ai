"""Git and OpenCode for people who have neither: official archives of fixed versions, checked by SHA-256, unpacked into
the program's own folder. Nothing is installed into the system, and a copy the user already has in PATH is preferred."""

from i18n import tr
import os
import platform
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path
import core
import system
import updates

NAMES = {"git": "Git", "opencode": "OpenCode"}
# OpenCode comes from its npm packages: GitHub keeps no release of the version the program is tested with. The regular
# Windows build is the very file the program was measured with. The baseline builds are for processors without AVX2,
# which old weak computers have.
OPENCODE = "2.0.15"
NPM = "https://registry.npmjs.org/@opencode/cli-{0}/-/cli-{0}-" + OPENCODE + ".tgz"
PINS = {
    ("git", "win32", "amd64"): (
        "https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip",
        "e9a9cad9be796c049d2bf709aadb728d85615011675b8e0c67548bda66f30d28",
        52686313,
        "cmd/git.exe",
    ),
    ("opencode", "win32", "amd64"): (
        NPM.format("windows-x64-baseline"),
        "d073c1cd323527237af8d6eaec14da94e9d4a78366681229d07c854d030f214e",
        91070456,
        "package/bin/opencode.exe",
    ),
    ("opencode", "win32", "amd64", "avx2"): (
        NPM.format("windows-x64"),
        "07e3d752ec451bf3d88d6931bb6fd1731fde796ab7781955ad23467c762cc170",
        91070382,
        "package/bin/opencode.exe",
    ),
    ("opencode", "linux", "x86_64", "avx2"): (
        NPM.format("linux-x64"),
        "5ba4e87d9ee5dd5ce3aa45acdba1c6d37acdd282d450d6b65fb45226d6da44cc",
        88825239,
        "package/bin/opencode",
    ),
    ("opencode", "linux", "x86_64"): (
        NPM.format("linux-x64-baseline"),
        "dc5f317ed0668d2a96a3e8efab2dbe7005f9d0fba45cc2da7f952af0aa669b85",
        88825320,
        "package/bin/opencode",
    ),
    ("opencode", "darwin", "arm64"): (
        NPM.format("darwin-arm64"),
        "0659fc72036898f765c8a7b75e25f87c19355cfb11e24943ddc40c749cf05642",
        76072194,
        "package/bin/opencode",
    ),
}


def home():
    return core.ROOT / "companions"


def avx2():
    """Whether the processor has AVX2: the regular OpenCode builds need it."""
    try:
        if system.WINDOWS:
            import ctypes

            return bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))
        return " avx2" in Path("/proc/cpuinfo").read_text(errors="replace")
    except (OSError, AttributeError):
        return False


def pin(name):
    import sys

    key = (name, sys.platform, platform.machine().lower())
    return PINS.get(key + ("avx2",)) if avx2() and key + ("avx2",) in PINS else PINS.get(key)


def folder(name):
    """Named after the archive: a new pinned version gets a folder of its own."""
    return home() / f"{name}-{pin(name)[1][:12]}"


def wsl():
    """Linux in WSL: Windows programs are on its PATH too."""
    if os.name == "nt":
        return False
    return "microsoft" in platform.release().lower() or Path("/proc/sys/fs/binfmt_misc/WSLInterop").exists()


def without_windows(path):
    """PATH without the folders of Windows drives (/mnt/c/…): in WSL they hold Windows programs, and OpenCode, Git,
    node or python from there would run as Windows programs, in Windows folders."""
    # Only for Linux, whose separator is ":": the checks run on Windows too, where os.pathsep is ";".
    keep = [p for p in path.split(":") if not (len(p) > 6 and p.startswith("/mnt/") and p[5].isalpha() and p[6] == "/")]
    return ":".join(keep)


def activate():
    """Adds the program's own copies to the end of PATH of this process, so the rest of the code finds them as usual.
    In WSL the folders of Windows drives are taken off it first."""
    if wsl():
        os.environ["PATH"] = without_windows(os.environ.get("PATH", ""))
    for name in NAMES:
        if not pin(name):
            continue
        exe = folder(name) / pin(name)[3]
        path = os.environ.get("PATH", "")
        if exe.is_file() and str(exe.parent) not in path.split(os.pathsep):
            os.environ["PATH"] = path + os.pathsep + str(exe.parent) if path else str(exe.parent)


def missing():
    return [name for name in NAMES if not shutil.which(name)]


def offer():
    """(names that can be installed here, MiB to download, what to do by hand for the rest)."""
    gone = missing()
    ready = [n for n in gone if pin(n)]
    hand = []
    if "git" in gone and "git" not in ready:
        hand.append(
            "Git: "
            + (
                tr("выполните в терминале xcode-select --install")
                if system.MAC
                else tr("установите пакет git, например sudo apt install git")
            )
        )
    if "opencode" in gone and "opencode" not in ready:
        hand.append("OpenCode 2.x: https://opencode.ai")
    return ready, round(sum(pin(n)[2] for n in ready) / 2**20), hand


def install(report):
    """Installs what is missing and returns the names."""
    ready, _, hand = offer()
    for name in ready:
        url, digest, size, exe = pin(name)
        home().mkdir(exist_ok=True)
        # Kept after a broken connection: the next attempt continues it.
        archive = home() / f"{name}-{digest[:12]}.part"
        updates.download(url, archive, digest, size, report)
        report(tr("Распаковка · ") + NAMES[name])
        with tempfile.TemporaryDirectory(dir=home(), ignore_cleanup_errors=True) as tmp:
            stage = Path(tmp) / "stage"
            if url.endswith(".zip"):
                with zipfile.ZipFile(archive) as z:
                    z.extractall(stage)
            else:
                with tarfile.open(archive) as t:
                    t.extractall(stage, filter="data")
            if not system.WINDOWS:
                (stage / exe).chmod(0o755)
            report(tr("Проверка запуска · ") + NAMES[name])
            try:
                check = subprocess.run([str(stage / exe), "--version"], capture_output=True, timeout=120)
            except (OSError, subprocess.SubprocessError) as e:
                raise ValueError(tr("{names} не запускается на этом компьютере: {e}", names=NAMES[name], e=e)) from e
            if check.returncode:
                raise ValueError(
                    tr("{names} не запускается на этом компьютере · ", names=NAMES[name])
                    + check.stderr.decode(errors="replace")[-300:]
                )
            if folder(name).exists():
                shutil.rmtree(folder(name))
            stage.rename(folder(name))
        # Also what an earlier pinned version left behind.
        for old in home().glob(name + "-*"):
            if old.suffix == ".part":
                old.unlink(missing_ok=True)
            elif old != folder(name):
                shutil.rmtree(old, ignore_errors=True)
    activate()
    if hand:
        raise ValueError(tr("Осталось установить вручную. ") + ". ".join(hand))
    return ready

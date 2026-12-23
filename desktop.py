"""Desktop integration: notifications, folder dialog, desktop shortcut, VS Code. On Windows text reaches PowerShell
through environment variables only, never through the script itself. On Linux: notify-send, zenity or kdialog,
.desktop files."""

from i18n import tr
import os
import shutil
import subprocess
import sys
from pathlib import Path

POWERSHELL = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def powershell(script, env=None, wait=True, timeout=None):
    args = [str(POWERSHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script]
    full = dict(os.environ, **(env or {}))
    if not wait:
        return subprocess.Popen(
            args,
            env=full,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
    return subprocess.run(args, env=full, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)


TOAST = r"""$m=[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
$x=$m::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t=$x.GetElementsByTagName('text')
$null=$t.Item(0).AppendChild($x.CreateTextNode($env:IMURD_TITLE))
$null=$t.Item(1).AppendChild($x.CreateTextNode($env:IMURD_TEXT))
$m::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe').Show([Windows.UI.Notifications.ToastNotification]::new($x))"""


def toast(title, text):
    """Notification in the corner of the screen. Does not wait and never raises."""
    try:
        if os.name == "nt":
            powershell(TOAST, dict(IMURD_TITLE=title[:120], IMURD_TEXT=text[:250]), wait=False)
        elif sys.platform == "darwin":
            # Text goes to AppleScript as arguments, never into the script itself.
            subprocess.Popen(
                [
                    "osascript",
                    "-e",
                    "on run argv",
                    "-e",
                    "display notification (item 2 of argv) with title (item 1 of argv)",
                    "-e",
                    "end run",
                    title[:120],
                    text[:250],
                ],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        elif shutil.which("notify-send"):
            subprocess.Popen(
                ["notify-send", "--", title[:120], text[:250]],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
    except OSError:
        pass


FOLDER = r"""Add-Type -AssemblyName System.Windows.Forms
$d=New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description=$env:IMURD_TITLE
$d.ShowNewFolderButton=$true
if($env:IMURD_START -and (Test-Path -LiteralPath $env:IMURD_START)){$d.SelectedPath=$env:IMURD_START}
$f=New-Object System.Windows.Forms.Form
$f.TopMost=$true
if($d.ShowDialog($f) -eq 'OK'){[Console]::OutputEncoding=[Text.Encoding]::UTF8;[Console]::Write($d.SelectedPath)}"""


def pick_folder(title, start=""):
    """Standard folder dialog. Empty string when cancelled."""
    if sys.platform == "darwin":
        return pick_folder_mac(title)
    if os.name != "nt":
        return pick_folder_linux(title, start)
    r = powershell(FOLDER, dict(IMURD_TITLE=title, IMURD_START=str(start or "")))
    if r.returncode:
        raise ValueError(tr("Диалог недоступен. Вставьте путь вручную."))
    return r.stdout.decode("utf8", errors="replace").strip()


SHORTCUT = r"""$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:IMURD_LINK)
$s.TargetPath=$env:IMURD_TARGET
$s.WorkingDirectory=$env:IMURD_DIR
$s.Description=$env:IMURD_TITLE
$s.IconLocation=$env:IMURD_ICON
$s.Save()"""


def pick_folder_mac(title):
    r = subprocess.run(
        [
            "osascript",
            "-e",
            "on run argv",
            "-e",
            "POSIX path of (choose folder with prompt (item 1 of argv))",
            "-e",
            "end run",
            title,
        ],
        capture_output=True,
        text=True,
        errors="replace",
    )
    # Cancel ends the script with an error.
    return r.stdout.strip().rstrip("/") if r.returncode == 0 else ""


def pick_folder_linux(title, start):
    base = str(Path(start)) + "/" if start and Path(start).is_dir() else str(Path.home()) + "/"
    if shutil.which("zenity"):
        args = ["zenity", "--file-selection", "--directory", "--title", title, "--filename", base]
    elif shutil.which("kdialog"):
        args = ["kdialog", "--getexistingdirectory", base, "--title", title]
    else:
        raise ValueError(tr("Нет zenity или kdialog для диалога выбора папки. Вставьте путь вручную."))
    r = subprocess.run(args, capture_output=True, text=True, errors="replace")
    # Both return 1 when the dialog is cancelled.
    return r.stdout.strip() if r.returncode == 0 else ""


def desktop():
    if sys.platform == "darwin":
        return Path.home() / "Desktop"
    if os.name != "nt":
        try:
            path = subprocess.run(
                ["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=10
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            path = ""
        path = Path(path) if path else Path.home() / "Desktop"
        if not path.is_dir():
            raise ValueError(tr("Не найден рабочий стол"))
        return path
    r = powershell(
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;[Console]::Write([Environment]::GetFolderPath('Desktop'))",
        timeout=20,
    )
    path = r.stdout.decode("utf8", errors="replace").strip()
    if r.returncode or not path:
        raise ValueError(tr("Не найден рабочий стол"))
    return Path(path)


def shortcut(name, target, description, icon=None):
    """Desktop shortcut to target. Returns the .lnk path; on Linux a .desktop file for the .sh twin of a .bat."""
    if sys.platform == "darwin":
        return mac_shortcut(name, Path(target).with_suffix(".sh"))
    if os.name != "nt":
        return linux_shortcut(name, Path(target).with_suffix(".sh"), description)
    link = desktop() / (name + ".lnk")
    r = powershell(
        SHORTCUT,
        dict(
            IMURD_LINK=str(link),
            IMURD_TARGET=str(target),
            IMURD_DIR=str(Path(target).parent),
            IMURD_TITLE=description,
            IMURD_ICON=str(icon or os.environ.get("SystemRoot", r"C:\Windows") + r"\System32\shell32.dll,13"),
        ),
        timeout=30,
    )
    if r.returncode or not link.exists():
        raise ValueError(tr("Не удалось создать ярлык: ") + r.stderr.decode("utf8", errors="replace")[-300:])
    return link


def mac_shortcut(name, target):
    """A .command file on the desktop: Finder opens it in Terminal."""
    import shlex

    link = desktop() / (name.replace("/", "-") + ".command")
    link.write_text("#!/bin/sh\nexec " + shlex.quote(str(target)) + "\n", encoding="utf8")
    link.chmod(0o755)
    return link


def linux_shortcut(name, target, description):
    """A .desktop entry in the applications menu and a copy on the desktop, marked trusted where GNOME asks for it."""
    entry = "\n".join(
        [
            "[Desktop Entry]",
            "Type=Application",
            "Name=" + name,
            "Comment=" + description,
            'Exec="' + str(target).replace('"', '\\"') + '"',
            "Path=" + str(target.parent),
            "Terminal=true",
            "Icon=utilities-terminal",
            "",
        ]
    )
    apps = Path.home() / ".local/share/applications"
    apps.mkdir(parents=True, exist_ok=True)
    file = name.replace("/", "-") + ".desktop"
    (apps / file).write_text(entry, encoding="utf8")
    link = desktop() / file
    link.write_text(entry, encoding="utf8")
    link.chmod(0o755)
    if shutil.which("gio"):
        subprocess.run(["gio", "set", str(link), "metadata::trusted", "true"], capture_output=True, timeout=10)
    return link


def vscode():
    return shutil.which("code")


def open_in_vscode(folder):
    """New VS Code window with the folder. A job copy is a Git repository, so the edits show in Source Control."""
    code = vscode()
    if not code:
        return False
    args = (
        ["cmd.exe", "/d", "/c", "call", code, "-n", str(folder)]
        if code.lower().endswith((".cmd", ".bat"))
        else [code, "-n", str(folder)]
    )
    subprocess.Popen(
        args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW
    )
    return True

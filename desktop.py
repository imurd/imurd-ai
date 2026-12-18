"""Windows integration: notifications, folder dialog, desktop shortcut, VS Code. Text reaches PowerShell
through environment variables only, never through the script itself."""
import os,shutil,subprocess
from pathlib import Path

POWERSHELL=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
NO_WINDOW=getattr(subprocess,'CREATE_NO_WINDOW',0)

def powershell(script,env=None,wait=True,timeout=None):
    args=[str(POWERSHELL),'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-Command',script]
    full=dict(os.environ,**(env or {}))
    if not wait:
        return subprocess.Popen(args,env=full,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=NO_WINDOW)
    return subprocess.run(args,env=full,capture_output=True,timeout=timeout,creationflags=NO_WINDOW)

TOAST=r"""$m=[Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
$x=$m::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t=$x.GetElementsByTagName('text')
$null=$t.Item(0).AppendChild($x.CreateTextNode($env:IMURD_TITLE))
$null=$t.Item(1).AppendChild($x.CreateTextNode($env:IMURD_TEXT))
$m::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe').Show([Windows.UI.Notifications.ToastNotification]::new($x))"""

def toast(title,text):
    """Windows notification in the corner of the screen. Does not wait and never raises."""
    if os.name!='nt':return
    try:powershell(TOAST,dict(IMURD_TITLE=title[:120],IMURD_TEXT=text[:250]),wait=False)
    except OSError:pass

FOLDER=r"""Add-Type -AssemblyName System.Windows.Forms
$d=New-Object System.Windows.Forms.FolderBrowserDialog
$d.Description=$env:IMURD_TITLE
$d.ShowNewFolderButton=$true
if($env:IMURD_START -and (Test-Path -LiteralPath $env:IMURD_START)){$d.SelectedPath=$env:IMURD_START}
$f=New-Object System.Windows.Forms.Form
$f.TopMost=$true
if($d.ShowDialog($f) -eq 'OK'){[Console]::OutputEncoding=[Text.Encoding]::UTF8;[Console]::Write($d.SelectedPath)}"""

def pick_folder(title,start=''):
    """Standard Windows folder dialog. Empty string when cancelled."""
    r=powershell(FOLDER,dict(IMURD_TITLE=title,IMURD_START=str(start or '')))
    if r.returncode:raise ValueError('Диалог недоступен. Вставьте путь вручную.')
    return r.stdout.decode('utf8',errors='replace').strip()

SHORTCUT=r"""$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:IMURD_LINK)
$s.TargetPath=$env:IMURD_TARGET
$s.WorkingDirectory=$env:IMURD_DIR
$s.Description=$env:IMURD_TITLE
$s.IconLocation=$env:IMURD_ICON
$s.Save()"""

def desktop():
    r=powershell("[Console]::OutputEncoding=[Text.Encoding]::UTF8;[Console]::Write([Environment]::GetFolderPath('Desktop'))",timeout=20)
    path=r.stdout.decode('utf8',errors='replace').strip()
    if r.returncode or not path:raise ValueError('Не найден рабочий стол')
    return Path(path)

def shortcut(name,target,description,icon=None):
    """Desktop shortcut to target. Returns the .lnk path."""
    link=desktop()/(name+'.lnk')
    r=powershell(SHORTCUT,dict(IMURD_LINK=str(link),IMURD_TARGET=str(target),IMURD_DIR=str(Path(target).parent),
        IMURD_TITLE=description,IMURD_ICON=str(icon or os.environ.get('SystemRoot',r'C:\Windows')+r'\System32\shell32.dll,13')),timeout=30)
    if r.returncode or not link.exists():raise ValueError('Не удалось создать ярлык: '+r.stderr.decode('utf8',errors='replace')[-300:])
    return link

def vscode():
    return shutil.which('code')

def open_in_vscode(folder):
    """New VS Code window with the folder. A job copy is a Git repository, so the edits show in Source Control."""
    code=vscode()
    if not code:return False
    args=['cmd.exe','/d','/c','call',code,'-n',str(folder)] if code.lower().endswith(('.cmd','.bat')) else [code,'-n',str(folder)]
    subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=NO_WINDOW)
    return True

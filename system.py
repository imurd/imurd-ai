"""What differs between Windows and Linux: names of executables, the layout of a virtual environment, opening a file
or folder with the desktop's program, and the llama.cpp release assets of this platform."""
import os,shutil,subprocess
from pathlib import Path

WINDOWS=os.name=='nt'
EXE='.exe' if WINDOWS else ''
SERVER='llama-server'+EXE
# Release asset names: llama-<tag>-bin-<PLATFORM>-<backend>-x64.zip on Windows, .tar.gz on Linux.
PLATFORM='win' if WINDOWS else 'ubuntu'
ARCHIVE='.zip' if WINDOWS else '.tar.gz'
# CUDA builds published for each platform, newest first, with the lowest driver CUDA version they need.
CUDA=[('cuda-13.5',(13,0)),('cuda-12.4',(12,4))] if WINDOWS else [('cuda-13.5',(13,0)),('cuda-12.8',(12,8))]

def venv_python(folder):
    """Interpreter of a virtual environment folder (.venv, venv, env)."""
    return folder/('Scripts/python.exe' if WINDOWS else 'bin/python')

def venv_tool(python,name):
    """A console script installed next to an interpreter of a virtual environment, e.g. ruff."""
    return Path(python).parent/(name+EXE)

def open_path(path):
    """Opens a file or folder with the program the desktop associates with it."""
    if WINDOWS:
        os.startfile(str(path))
        return
    opener=shutil.which('xdg-open') or shutil.which('gio')
    if not opener:
        raise ValueError('Не найден xdg-open: откройте вручную '+str(path))
    args=[opener,str(path)] if opener.endswith('xdg-open') else [opener,'open',str(path)]
    subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)

def terminal(args):
    """Popen arguments that show args in a new terminal window. Windows opens a console by itself."""
    if WINDOWS:
        return dict(args=args,creationflags=subprocess.CREATE_NEW_CONSOLE)
    for name,prefix in [('x-terminal-emulator',['-e']),('gnome-terminal',['--wait','--']),('konsole',['-e']),('xfce4-terminal',['-x']),('xterm',['-e'])]:
        found=shutil.which(name)
        if found:return dict(args=[found,*prefix,*args])
    raise ValueError('Не найден эмулятор терминала (gnome-terminal, konsole, xterm). Запустите OpenCode в папке копии вручную.')

def shell(command):
    """argv or command line that runs one shell command of a project check."""
    # A string, not a list: list2cmdline would escape the quotes inside the command, and cmd does not undo that.
    # /s makes cmd strip only the outer pair of quotes.
    return f'cmd.exe /d /s /c "{command}"' if WINDOWS else ['sh','-c',command]

"""Mock servers and CLIs of the self-checks are Python scripts with a shebang. Windows cannot execute them
directly, so on Windows they are started through the base interpreter."""
import os,sys,subprocess

SCRIPTS=set()
_Popen=subprocess.Popen
# In a venv python.exe is a launcher with the real interpreter as a child: terminating it would leave the
# mock server running. Mocks need only the standard library, so the base interpreter runs them.
PYTHON=getattr(sys,'_base_executable',sys.executable)

class Popen(_Popen):
    def __init__(self,args,*a,**k):
        if isinstance(args,(list,tuple)) and args and str(args[0]) in SCRIPTS:
            args=[PYTHON,*map(str,args)]
        super().__init__(args,*a,**k)

def script(path,source,command=None):
    """Write an executable mock. command: name under which it is found in PATH."""
    path.write_text(source,encoding='utf8')
    path.chmod(0o755)
    if os.name=='nt':
        SCRIPTS.add(str(path))
        subprocess.Popen=Popen
        if command:
            path.with_name(command+'.cmd').write_text(f'@"{PYTHON}" "{path}" %*\r\n',encoding='utf8')
    return path

def isolate():
    """Checks must not see models of the real LM Studio and Ollama on this computer."""
    import share
    from pathlib import Path
    share.lmstudio_dirs=lambda:[]
    share.ollama_dir=lambda:Path(os.devnull)
    share._cache=(0.0,{})

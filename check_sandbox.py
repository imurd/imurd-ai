import check_support

check_support.isolate()
import os
import sys
import tempfile
import threading
import time
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sandbox
import work
import system
from unittest.mock import patch
import core

# A new version of a tool folder replaces the copy of the old one; a folder of the same name elsewhere keeps its copy.
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    tool = d / "a" / "nodejs"
    tool.mkdir(parents=True)
    (tool / "node.exe").write_bytes(b"1")
    other = d / "b" / "nodejs"
    other.mkdir(parents=True)
    (other / "node.exe").write_bytes(b"x")
    with patch.object(core, "ROOT", d / "root"), patch.object(sandbox, "readable", lambda p: True):
        first = sandbox.mirror(tool)
        elsewhere = sandbox.mirror(other)
        assert sandbox.mirror(tool) == first
        time.sleep(0.05)
        (tool / "node.exe").write_bytes(b"22")
        os.utime(tool / "node.exe", None)
        second = sandbox.mirror(tool)
        assert second != first and not first.exists() and (second / "node.exe").read_bytes() == b"22", (first, second)
        assert elsewhere.is_dir() and sorted(
            p.name for p in (d / "root" / "companions" / "mirrors").iterdir()
        ) == sorted([second.name, second.name + ".source", elsewhere.name, elsewhere.name + ".source"])
print("mirrors PASS")

if not sandbox.available():
    print("sandbox SKIP: not available on this system")
    sys.exit(0)
with tempfile.TemporaryDirectory() as d:
    ok, why = work.probe(Path(d))
    sandbox.release(Path(d))
if not ok:
    # Jobs then run their checks as before and say so; this shows why for the log.
    print("sandbox SKIP: the container cannot start Python here:", why)
    sys.exit(0)
SPY = r"""
import os,socket,sys,pathlib,urllib.request
out={}
def t(k,f):
    try:f();out[k]='ok'
    except Exception as e:out[k]=type(e).__name__
t('write copy',lambda:pathlib.Path('made.txt').write_text('1'))
t('temp',lambda:open(os.path.join(os.environ['TEMP'] if os.name=='nt' else os.environ['TMPDIR'],'x'),'w').write('1'))
# Python 3.12.4+ makes these folders with rights the container lost: tests with a temporary folder failed.
def td():
    import tempfile
    with tempfile.TemporaryDirectory() as d:open(os.path.join(d,'f'),'w').write('1')
t('temp folder',td)
t('read secret',lambda:open(sys.argv[1]).read())
t('list secret folder',lambda:os.listdir(os.path.dirname(sys.argv[1])))
t('write outside',lambda:open(os.path.join(os.path.dirname(sys.argv[1]),'planted.txt'),'w').write('x'))
t('dns',lambda:socket.getaddrinfo('github.com',443))
t('connect',lambda:socket.create_connection(('1.1.1.1',80),timeout=4))
print(__import__('json').dumps(out))
sys.exit(7)
"""
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d).resolve()
    secret = Path.home() / "imurd-sandbox-secret" / "secret.txt"
    secret.parent.mkdir(exist_ok=True)
    secret.write_text("password")
    try:
        root = t / "run"
        folder = root / "project"
        folder.mkdir(parents=True)
        (folder / "spy.py").write_text(SPY)
        log = root / "1-check1.log"
        stop = threading.Event()
        code, out = work.execute(
            [work.project_python(root), "spy.py", str(secret)], folder, log, stop, lambda m: None, 120, isolate=True
        )
        seen = json.loads(out.strip().splitlines()[-1])
        assert code == 7, (code, out)
        assert (
            seen["write copy"] == "ok"
            and seen["temp"] == "ok"
            and seen["temp folder"] == "ok"
            and (folder / "made.txt").exists()
        ), seen
        assert seen["read secret"] != "ok" and seen["list secret folder"] != "ok" and seen["write outside"] != "ok", (
            seen
        )
        assert seen["dns"] != "ok" and seen["connect"] != "ok", seen
        assert not (secret.parent / "planted.txt").exists()
        # what the check starts in the background ends with it; a stop ends it at once
        (folder / "slow.py").write_text(
            'import subprocess,sys,time\nsubprocess.Popen([sys.executable,"-c","import time;time.sleep(60)"])\nprint("started",flush=True)\ntime.sleep(60)\n'
        )
        threading.Timer(3, stop.set).start()
        began = time.monotonic()
        try:
            work.execute([work.project_python(root), "slow.py"], folder, log, stop, lambda m: None, 120, isolate=True)
            raise AssertionError("not stopped")
        except InterruptedError:
            pass
        assert time.monotonic() - began < 20
        # the access ends with the job and leaves nothing behind
        assert (root / sandbox.GRANTS).exists()
        sandbox.release(root)
        assert not (root / sandbox.GRANTS).exists()
        if system.WINDOWS:
            import subprocess

            acl = subprocess.run(["icacls", str(folder)], capture_output=True, text=True, errors="replace").stdout
            assert sandbox.sid() not in acl, acl
        # Node starts child processes, which hang in a Windows container: such checks run outside, the job says so.
        node = work.check_args("npm test", Path(d), Path(d))
        assert sandbox.suits(work.check_args("python -m unittest", Path(d), Path(d)))
        assert sandbox.suits(node) == (not sandbox.WINDOWS), node
        print("sandbox PASS")
    finally:
        for f in secret.parent.iterdir():
            f.unlink()
        secret.parent.rmdir()

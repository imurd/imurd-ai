import check_support

check_support.isolate()
import os
import sys
import tempfile
from pathlib import Path

import lab

# tokens of a job: only the server log after the job started counts
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    log = Path(d) / "server.log"
    line = "I slot print_timing: id  0 | task {} | {} time =    10.00 ms /  {} tokens (    1 ms per token)\n"
    log.write_text(line.format(1, "prompt eval", 999) + line.format(1, "       eval", 999), encoding="utf8")
    offset = log.stat().st_size
    with log.open("a", encoding="utf8") as f:
        for task, (p, g) in enumerate([(1109, 111), (200, 50)]):
            f.write(line.format(task, "prompt eval", p) + line.format(task, "       eval", g))
    assert lab.server_tokens(log, offset) == (1309, 161), lab.server_tokens(log, offset)
    assert lab.server_tokens(None, 0) == (None, None)
    print("tokens PASS")

# a crash of the program must not leave the model server running: children are tied to a job object
import subprocess
import children
import psutil

if os.name == "nt":
    p = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"])
    assert children.bind(p)
    p.kill()
elif sys.platform != "darwin":
    # A parent that exits at once: the kernel must end its child with it.
    code = 'import subprocess,sys,children;p=subprocess.Popen([sys.executable,"-c","import time;time.sleep(30)"],**children.options());print(p.pid)'
    pid = int(
        subprocess.run(
            [sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).resolve().parent
        ).stdout
    )
    try:
        psutil.Process(pid).wait(5)
    except psutil.NoSuchProcess:
        pass
    assert not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE, (
        "child survived its parent"
    )
print("children PASS")

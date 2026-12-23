import check_support

check_support.isolate()
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manager
import core
import work
import projects
import jobs


async def wait(p, app, cond, steps=200):
    for _ in range(steps):
        if cond():
            return True
        await p.pause(0.1)
    return cond()


async def main(t):
    work.RUNS = t / "runs"
    work.PREF = t / "projects.json"
    core.DB = t / "db"
    core.STATE = manager.STATE = t / "state.json"
    core.CFG["cache"] = str(t / "cache")
    f = t / "cache/models--a--b/snapshots/abc/m.gguf"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"GGUF")
    core.CFG["server"] = str(t / "server.exe")
    Path(core.CFG["server"]).touch()
    projects.state_path = lambda: t / "last.json"
    bindir = t / "bin"
    bindir.mkdir()
    check_support.script(
        bindir / "opencode.py",
        """#!/usr/bin/env python3
import time
from pathlib import Path
time.sleep(float(Path('LOCALAI_JOB.md').read_text(encoding='utf8').split('sleep=')[1].split()[0]))
Path('result.txt').write_text('ok')
print('agent reply')
""",
        "opencode",
    )
    os.environ["PATH"] = str(bindir) + os.pathsep + os.environ["PATH"]
    folders = []
    for name in ("alpha", "beta", "gamma"):
        p = t / name
        p.mkdir()
        (p / "main.py").write_text("x=1\n")
        folders.append(p)
    app = manager.Manager()
    async with app.run_test(size=(150, 60)) as p:
        w = app.w
        await p.pause(0.4)
        app.s.active = app.selection()
        app.running_args = manager.PROFILES[app.s.active[2]]
        with (
            patch.object(app.s, "alive", return_value=True),
            patch("manager.ready", return_value=True),
            patch("lab.context", return_value=32768),
            patch("core.api", return_value={"data": [{"id": "qwen"}]}),
        ):
            for project, sleep in zip(folders, ("6", "0.2", "0.2"), strict=False):
                w("src").value = str(project)
                w("jobtext").load_text(f"task {project.name} sleep={sleep}")
                await p.pause(0.7)
                await app.dispatch("runjobs")
            assert app.job is not None and len(app.jobq) == 2, (app.job, app.jobq)
            # server commands are refused while jobs are active
            started = app.s.active
            await app.dispatch("restart")
            assert app.s.active == started
            # remove the last queued job
            app.selected_job = app.jobq[-1].key
            await app.dispatch("killjob")
            assert [j.source.name for j in app.jobq] == ["beta"]
            assert await wait(p, app, lambda: not app.jobs_active())
            runs = {
                json.loads((r / "status.json").read_text(encoding="utf8"))["source"]: r
                for r in work.RUNS.iterdir()
                if (r / "status.json").exists()
            }
            assert sorted(Path(s).name for s in runs) == ["alpha", "beta"], runs
            for _s, root in runs.items():
                status = json.loads((root / "status.json").read_text(encoding="utf8"))
                assert (
                    status["state"] == "done" and (root / "project/result.txt").exists() and status.get("finished")
                ), status
            # stop a running job
            w("src").value = str(folders[2])
            w("jobtext").load_text("task gamma sleep=30")
            await p.pause(0.7)
            await app.dispatch("runjobs")
            assert await wait(p, app, lambda: app.job is not None and app.job.root is not None)
            app.selected_job = app.job.root.name
            await app.dispatch("killjob")
            assert await wait(p, app, lambda: not app.jobs_active(), 100)
            gamma = json.loads(
                (app.selected_job and work.RUNS / app.selected_job / "status.json").read_text(encoding="utf8")
            )
            assert gamma["state"] == "stopped", gamma
            assert w("jobtable").row_count == 3
            # the person sees an outcome, the technical log stays folded
            done = next(r for s, r in runs.items() if Path(s).name == "beta")
            app.selected_job = done.name
            app.refresh_jobs()
            await p.pause(0.2)
            info = str(w("jobinfo").content)
            assert (
                "никто не проверял" in info and "result.txt" in info and "agent reply" in info and "Что дальше" in info
            ), info
            assert w("jobdetails").collapsed and w("hidejob").display
            # out of the list, still on the disk
            await app.dispatch("hidejob")
            assert (
                w("jobtable").row_count == 2
                and (done / "project/result.txt").exists()
                and (done / "hidden.txt").exists()
            )
            # the report opens for reading; nothing of the project is in it and nothing is sent
            with (
                patch("jobs.system.open_path") as opened,
                patch("jobs.webbrowser.open") as page,
                patch.object(core, "ROOT", t),
            ):
                await app.dispatch("problem")
            text = (t / "problem-report.txt").read_text(encoding="utf-8-sig")
            assert opened.called and page.call_args[0][0].endswith("/issues/new"), app.lastmsg
            assert (
                "stopped" in text
                and "task alpha" not in text
                and "agent reply" not in text
                and str(t) not in text
                and Path.home().name not in text
            ), text
            print("jobs PASS")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d).resolve()))

# tokens of a job: only the server log after the job started counts
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    log = Path(d) / "server.log"
    line = "I slot print_timing: id  0 | task {} | {} time =    10.00 ms /  {} tokens (    1 ms per token)\n"
    log.write_text(line.format(1, "prompt eval", 999) + line.format(1, "       eval", 999), encoding="utf8")
    offset = log.stat().st_size
    with log.open("a", encoding="utf8") as f:
        for task, (p, g) in enumerate([(1109, 111), (200, 50)]):
            f.write(line.format(task, "prompt eval", p) + line.format(task, "       eval", g))
    assert jobs.tokens(log, offset) == (1309, 161), jobs.tokens(log, offset)
    assert jobs.tokens(None, 0) == (None, None)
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

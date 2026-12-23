"""Hidden checks of a bench task, the same for every tool: hidden.py (Python unittest), hidden.test.mjs (node --test)
or hidden_page.js (a script appended to the page, run in the headless browser at phone width).
judge(folder, task_dir) -> (hidden passed, visible checks passed, short output)."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import preview
import work


def run(args, cwd, timeout=180):
    return subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, errors="replace", timeout=timeout, shell=isinstance(args, str)
    )


def visible(folder, python=sys.executable):
    """The project's own checks: python tests or the npm test script. A project without them passes."""
    if (folder / "package.json").is_file():
        r = run("npm test", folder)
        return r.returncode == 0
    if work.has_python_tests(folder):
        return run([python, "-B", "-m", "unittest", "discover", "-q"], folder).returncode == 0
    return True


def python_for(task_dir):
    """The task's own environment (project/.venv, made by bench setup for tasks with packages) or this Python."""
    import system

    venv = system.venv_python(task_dir / "project" / ".venv")
    return str(venv) if venv.is_file() else sys.executable


def setup(task_dir):
    """Creates project/.venv for a task with requirements.txt; the hidden checks may also need bench-requirements.txt."""
    import system

    project = task_dir / "project"
    reqs = [f for f in (project / "requirements.txt", task_dir / "bench-requirements.txt") if f.is_file()]
    if not reqs or system.venv_python(project / ".venv").is_file():
        return
    subprocess.run([sys.executable, "-m", "venv", str(project / ".venv")], check=True)
    py = str(system.venv_python(project / ".venv"))
    for f in reqs:
        subprocess.run([py, "-m", "pip", "install", "-q", "-r", str(f)], check=True)


def judge(folder, task_dir):
    if (task_dir / "hidden.py").is_file():
        (folder / "test_zz_hidden.py").write_bytes((task_dir / "hidden.py").read_bytes())
        h = run([python_for(task_dir), "-B", "-m", "unittest", "-q", "test_zz_hidden"], folder, 600)
        (folder / "test_zz_hidden.py").unlink()
        return h.returncode == 0, visible(folder, python_for(task_dir)), (h.stdout + h.stderr)[-600:]
    if (task_dir / "hidden.test.mjs").is_file():
        target = folder / "zz_hidden.test.mjs"
        target.write_bytes((task_dir / "hidden.test.mjs").read_bytes())
        h = run(["node", "--test", target.name], folder)
        target.unlink()
        return h.returncode == 0, visible(folder), (h.stdout + h.stderr)[-600:]
    if (task_dir / "hidden_page.js").is_file():
        return page(folder, task_dir)
    raise ValueError("Нет скрытой проверки в " + str(task_dir))


def page(folder, task_dir):
    exe = preview.browser()
    if not exe:
        raise ValueError("Для проверки страницы нужен Edge, Chrome или Chromium")
    with tempfile.TemporaryDirectory() as tmp:
        site = Path(tmp) / "site"
        shutil.copytree(folder, site, ignore=shutil.ignore_patterns(".git", "node_modules"))
        index = site / "index.html"
        if not index.is_file():
            return False, True, "нет index.html"
        (site / "zz_hidden.js").write_bytes((task_dir / "hidden_page.js").read_bytes())
        html = index.read_text(encoding="utf8", errors="replace")
        html = (
            html.replace("</body>", '<script src="zz_hidden.js"></script></body>')
            if "</body>" in html
            else html + '<script src="zz_hidden.js"></script>'
        )
        index.write_text(html, encoding="utf8")
        url, server = preview.serve(site)
        try:
            console = preview.shoot(exe, url, Path(tmp) / "shot.png", 390, 844)
        finally:
            server.shutdown()
    result = next((m for m in console if "HIDDEN-RESULT" in m), "")
    errors = [m for m in console if work.PAGE_ERROR.search(m) and "HIDDEN-RESULT" not in m]
    try:
        data = json.loads(re.search(r"HIDDEN-RESULT (\{.*\})", result)[1].replace('\\"', '"'))
    except (TypeError, ValueError):
        data = {}
    ok = bool(data) and all(data.values()) and not errors
    return (
        ok,
        not errors,
        json.dumps(data, ensure_ascii=False) + (" · ошибки консоли: " + "; ".join(errors[:3]) if errors else ""),
    )

"""The self-checks (check_*.py) as pytest tests, one test per script, each in its own interpreter: the scripts
patch module globals and must not see each other. pytest -n auto runs them in parallel."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = sorted(p.name for p in ROOT.glob("check*.py") if p.name != "check_support.py")


@pytest.mark.parametrize("script", SCRIPTS)
def test_check(script, tmp_path):
    env = dict(os.environ, PYTHONUTF8="1", IMURD_HOME=str(tmp_path))
    run = subprocess.run(
        [sys.executable, script],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf8",
        errors="replace",
        timeout=900,
    )
    assert run.returncode == 0, (run.stdout + run.stderr)[-4000:]

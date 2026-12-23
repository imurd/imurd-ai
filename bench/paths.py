"""Where measurements keep their data: copies the model edits, logs and results. Not inside the program's folder when there
is a separate one: the IMURD_BENCH variable, else imurd-bench next to the program, else bench/results (ignored by git)."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def results():
    home = Path(os.environ["IMURD_BENCH"]) if os.environ.get("IMURD_BENCH") else ROOT.parent / "imurd-bench"
    return home / "results" if home.is_dir() or os.environ.get("IMURD_BENCH") else ROOT / "bench" / "results"

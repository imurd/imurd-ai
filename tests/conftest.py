"""pytest setup: the program modules live in the repository root, and every test gets its own data folder so
nothing reads or writes the settings of the person."""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("IMURD_LANG", "ru")
os.environ.setdefault("IMURD_HOME", tempfile.mkdtemp(prefix="imurd-home-"))

"""Settings are read on import without side effects; init() creates the files; a broken settings.json is never
overwritten. core is imported in a fresh interpreter for each case, because it reads settings at import."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = json.loads((ROOT / "settings.example.json").read_text(encoding="utf-8-sig"))


def run(home, code):
    env = dict(os.environ, IMURD_HOME=str(home), IMURD_LANG="ru", PYTHONUTF8="1")
    return subprocess.run(
        [sys.executable, "-c", "import core\n" + code], cwd=ROOT, env=env, capture_output=True, text=True
    )


@pytest.mark.parametrize(
    "content, port, broken",
    [
        (None, EXAMPLE["port"], False),
        (json.dumps(dict(EXAMPLE, port=9123)), 9123, False),
        ("\ufeff" + json.dumps(dict(EXAMPLE, port=9124)), 9124, False),
        ("{not json", EXAMPLE["port"], True),
    ],
    ids=["missing", "valid", "bom", "broken"],
)
def test_import_reads_only(tmp_path, content, port, broken):
    if content is not None:
        (tmp_path / "settings.json").write_text(content, encoding="utf8")
    before = sorted(p.name for p in tmp_path.iterdir())
    out = run(tmp_path, "print(core.PORT, bool(core.SETTINGS_ERROR))")
    assert out.returncode == 0, out.stderr
    assert out.stdout.split() == [str(port), str(broken)]
    assert sorted(p.name for p in tmp_path.iterdir()) == before


def test_init_creates_settings_and_logs(tmp_path):
    assert run(tmp_path, "core.init()").returncode == 0
    assert json.loads((tmp_path / "settings.json").read_text(encoding="utf8")) == EXAMPLE
    assert (tmp_path / "logs").is_dir()


@pytest.mark.parametrize("call", ["core.init()", "core.save_settings()"])
def test_broken_settings_are_kept(tmp_path, call):
    (tmp_path / "settings.json").write_text("{not json", encoding="utf8")
    out = run(tmp_path, call)
    assert out.returncode != 0
    assert "settings.json" in out.stderr
    assert (tmp_path / "settings.json").read_text(encoding="utf8") == "{not json"

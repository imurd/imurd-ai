import check_support

check_support.isolate()
import tempfile
from pathlib import Path
from unittest.mock import patch

import brief
import work

# A brief given to prepare() becomes the copy's AGENTS.md; the source folder and the edits stay without it.
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    src = Path(d) / "src"
    src.mkdir()
    (src / "app.py").write_text("x = 1\n", encoding="utf8")
    work.RUNS = Path(d) / "jobs"
    with patch("work.shutil.which", return_value="x"):
        folder = work.prepare(src, "m", "http://x", 4096, "dev", "task", lambda m: None, "no", "## Назначение\n")
    assert (folder / "AGENTS.md").read_text(encoding="utf8") == "## Назначение\n" and not (src / "AGENTS.md").exists()
    assert "AGENTS.md" not in work.changes(folder)
    print("prepare PASS")

# the 'Проверка' section of a generated AGENTS.md holds the commands found in the project, not the model's guess
with tempfile.TemporaryDirectory() as d:
    src = Path(d)
    (src / "test_a.py").write_text("")
    text = brief.with_checks("# P\n## Проверка\n`make test`\n## Нельзя\n- `x.py`\n", src)
    assert "make test" not in text and "- `python -m unittest discover`" in text, text
    assert text.index("## Проверка") < text.index("## Нельзя") and work.protected(text) == ["x.py"], text
    assert work.project_checks(src, text) == ["python -m unittest discover"]
    (src / "test_a.py").unlink()
    assert work.project_checks(src, brief.with_checks("# P\n", src)) == []
    print("brief checks PASS")

# a plan is a JSON list of steps; garbage falls back to the task as one step
from unittest.mock import patch as _patch

with tempfile.TemporaryDirectory() as d:
    with _patch.object(
        brief, "ask", return_value='Вот план:\n["Убедись, что тесты есть", "Добавь функцию parse в app.py"]'
    ):
        assert brief.plan("задача", "# P", Path(d)) == ["Сделай так: тесты есть", "Добавь функцию parse в app.py"]
    with _patch.object(brief, "ask", return_value="не понял"):
        assert brief.plan("задача", "# P", Path(d)) == ["задача"]
    print("plan PASS")

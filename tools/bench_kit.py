"""Builds dist/imurd-bench-kit-<version>.zip: the measurement a person runs on their own computer and sends back
(tools/bench_kit/README.txt). It holds the runner, the bench harness and 9 tasks with their hidden checks:
4 child tasks made from the starters, whose page checks live in the bench data outside the program
(IMURD_BENCH or ../imurd-bench/kids-start), and 5 agent tasks of bench/tasks.
  python tools/bench_kit.py"""

import os
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("IMURD_LANG", "ru")
import core
import starters

AGENT = ["config", "duration", "sales", "todo", "words"]
BENCH = ["harness_ab.py", "judge.py", "paths.py"]


def main():
    data = Path(os.environ.get("IMURD_BENCH") or ROOT.parent / "imurd-bench")
    kids = data / "kids-start"
    if not all((kids / s / "hidden_page.js").is_file() for _, s, _ in starters.STARTERS[:4]):
        sys.exit(f"No page checks of the child tasks in {kids}")
    out = ROOT / "dist" / "imurd-bench-kit"
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(ROOT / "tools" / "bench_kit", out)
    (out / "bench").mkdir()
    for f in BENCH:
        shutil.copyfile(ROOT / "bench" / f, out / "bench" / f)
    for i, (_, slug, task) in enumerate(starters.STARTERS[:4]):
        d = out / "tasks" / "kids" / slug
        d.mkdir(parents=True)
        shutil.copyfile(kids / slug / "hidden_page.js", d / "hidden_page.js")
        folder, task = starters.create(i, d / "_new")
        folder.rename(d / "project")
        (d / "_new").rmdir()
        (d / "task.txt").write_text(task + "\n", encoding="utf8")
    for t in AGENT:
        shutil.copytree(
            ROOT / "bench" / "tasks" / t,
            out / "tasks" / "agent" / t,
            ignore=shutil.ignore_patterns("__pycache__", ".venv"),
        )
    archive = ROOT / "dist" / f"imurd-bench-kit-{core.VERSION}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, Path("imurd-bench-kit") / f.relative_to(out))
    print(archive, round(archive.stat().st_size / 1024), "KiB")


if __name__ == "__main__":
    main()

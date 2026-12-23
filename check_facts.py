import check_support

check_support.isolate()
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import facts
import work

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d)
    p = t / "shop"
    (p / "app").mkdir(parents=True)
    (p / "k8s").mkdir()
    (p / "node_modules/x").mkdir(parents=True)
    (p / "requirements.txt").write_text("fastapi==0.115\nsqlalchemy>=2\n# comment\npsycopg[binary]\n")
    (p / "app/main.py").write_text(
        "class Shop:\n    def list(self):pass\n    def _hidden(self):pass\nasync def health():pass\n"
    )
    (p / "app/test_main.py").write_text("def test_x():pass\n")
    (p / "k8s/deploy.yaml").write_text("apiVersion: apps/v1\nkind: Deployment\n")
    (p / "node_modules/x/huge.yaml").write_text("kind: Deployment\n")
    (p / "Dockerfile").write_text("FROM python:3.12\n")
    (p / "AGENTS.md").write_text("## Нельзя\n- `k8s/`\n", encoding="utf8")
    text = facts.collect(p)
    assert "fastapi, sqlalchemy, psycopg" in text and "манифесты Kubernetes" in text and "Dockerfile" in text, text
    assert "- app/main.py: Shop(list), health()" in text and "_hidden" not in text, text
    assert "- `k8s/`" in text and "тесты: app/test_main.py" in text and "node_modules" not in text, text
    assert "- k8s/deploy.yaml: Deployment" in text, text
    assert text == facts.collect(p), "the same project gives the same facts"
    # the budget holds for a large project
    big = t / "big"
    big.mkdir()
    for i in range(400):
        (big / f"module_{i:03}.py").write_text("".join(f"def function_number_{j}():pass\n" for j in range(30)))
    assert len(facts.collect(big)) <= facts.BUDGET and "остальные файлы" in facts.collect(big)
    print("facts PASS")

    # a job with facts: the task stays word for word at the top, the facts follow it
    work.RUNS = t / "jobs"
    (t / "bin").mkdir()
    check_support.script(
        t / "bin/fake.py", "import pathlib\npathlib.Path('sample.py').write_text('x=2')\nprint('ok')\n", "opencode"
    )
    os.environ["PATH"] = str(t / "bin") + os.pathsep + os.environ["PATH"]
    folder = work.prepare(p, "m", "http://x", 16384, "dev", "Добавь эндпоинт /items", lambda m: None, facts=True)
    assert (folder.parent / "facts.md").read_text(encoding="utf8") == facts.collect(p)
    assert not (folder / "facts.md").exists(), "facts stay outside the copy"
    work.run_job(folder, "Добавь эндпоинт /items", 1, "dev", "no", threading.Event(), lambda m: None)
    job = (folder / "LOCALAI_JOB.md").read_text(encoding="utf8")
    assert job.startswith("Добавь эндпоинт /items\n\n---\n# Факты о проекте"), job[:120]
    folder = work.prepare(p, "m", "http://x", 16384, "dev", "task", lambda m: None)
    assert not (folder.parent / "facts.md").exists()
    print("facts in job PASS")

    # window advice: small projects fit, a large one gets a hint for a bigger window
    assert facts.window_advice(p, 32768) == "" and facts.window_advice(p, 16384, "pi") == ""
    assert facts.window_advice(p, 16384) != "", "OpenCode needs 24K"
    assert "Coding 64K" in facts.window_advice(big, 32768) and facts.window_advice(big, 10**7) == ""
    print("window advice PASS")

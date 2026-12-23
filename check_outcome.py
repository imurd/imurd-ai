import check_support

check_support.isolate()
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import outcome

E = "\x1b[0m"
LOG = f"""{E}
> build · C:\\models\\m.gguf
{E}✗ {E}Read AGENTS.md failed
\x1b[91m\x1b[1mError: {E}File not found: C:\\x\\AGENTS.md
{E}→ {E}Read main.py
{E}← {E}Edit main.py
Index: main.py
===================================================================
--- main.py
+++ main.py
@@ -1,2 +1,2 @@
 def f():
-    return 1
+    return 2

Функция исправлена.

- `f` возвращает 2
"""
assert outcome.answer(LOG) == "Функция исправлена.\n\n- `f` возвращает 2", outcome.answer(LOG)
assert outcome.answer("Просто ответ\r\nвторая строка") == "Просто ответ\nвторая строка"
assert outcome.answer("→ Read a.py\n") == "" and outcome.answer("") == ""
assert outcome.shorten("a\n\nb") == "a\nb" and outcome.shorten("\n".join("abcdefghijkl")).endswith(" …")
with tempfile.TemporaryDirectory() as d:
    root = Path(d)
    (root / "1-1-agent.log").write_text(LOG, encoding="utf8")
    (root / "changes.txt").write_text(
        " main.py | 2 +-\n имя файла.py | 1 +\n 2 files changed, 2 insertions(+), 1 deletion(-)\n", encoding="utf8"
    )
    text = "\n".join(outcome.describe(root, dict(state="done", tests_passed=True, result="Тесты прошли · OK")))
    assert (
        "проверки прошли" in text
        and "main.py, имя файла.py" in text
        and "Функция исправлена" in text
        and "File not found" not in text
    ), text
    text = "\n".join(outcome.describe(root, dict(state="failed", tests_passed=False, error="После трёх попыток")))
    assert text.startswith("Не получилось.\nПричина: После трёх попыток"), text
    assert outcome.describe(root, dict(state="nochange", result="x"))[0] == "Агент ничего не изменил."
# The agent's Markdown reads as plain text; a power like 2**3 and a lone ** stay.
assert outcome.plain("- **было:** `x`\n## Итог\n__a b__ и 2**3 и **") == "- было: `x`\nИтог\na b и 2**3 и **"
import work

# A passed run is named by its count, not by a cut of the last characters of the output.
assert (
    work.tests_summary("test_a (t.T.test_a) ... ok\r\n\r\n------\r\nRan 3 tests in 0.000s\r\n\r\nOK") == "выполнено 3"
)
assert (
    work.tests_summary("..\n5 passed in 0.12s") == "прошло 5"
    and work.tests_summary("готово\n") == "готово"
    and work.tests_summary("") == "без вывода"
)
known = [("C:\\Work\\shop", "<проект>")]
line = outcome.scrub("Ошибка в c:/work/SHOP/a.py, C:\\Users\\Иван\\x, /home/ivan/y, ivan@mail.ru", known)
assert line == "Ошибка в <проект>/a.py, C:\\Users\\<имя>\\x, /home/<имя>/y, <почта>", line
print("outcome PASS")

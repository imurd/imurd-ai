"""Every Russian text of the interface is translated, with the same placeholders, and a program started in English shows no Russian."""

import ast
import json
import os
import re
import string
import subprocess
import sys
from pathlib import Path
import i18n

ROOT = Path(__file__).resolve().parent
RUSSIAN = re.compile("[а-яёА-ЯЁ]")
# Texts that are keys or patterns in the code. Keys are translated where they are shown.
KEYS = {
    "16K · потоки",
    "Контекст · 16T",
    "KV и FA · 16K",
    "Все серии",
    "Текущий профиль",
    "Резерв 1536",
    "Быстрый",
    "Чат",
    "Код",
    "Модуль",
    "Рефакторинг",
    "Агент",
    "Стресс",
    "Длинный ответ",
    "Холодный",
    "Повтор",
    "Правка 50%",
    "Цикл",
    "Запрос",
}
PATTERNS = ("html|страниц", "Правка", "Checks?", "Do not", "Убедись", "Русский", "Перезапустите программу")


def fields(text):
    return sorted((n, s) for _, n, s, _ in string.Formatter().parse(text) if n is not None)


def sources():
    """(texts inside tr(...) with whether they take values, Russian texts outside tr)"""
    wrapped = {}
    bare = []
    for path in sorted(ROOT.glob("*.py")):
        if path.name.startswith("check"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        seen = {
            id(n.body[0].value)
            for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and isinstance(n.body[0], ast.Expr)
        }
        for n in ast.walk(tree):
            if (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Name)
                and n.func.id == "tr"
                and isinstance(n.args[0], ast.Constant)
            ):
                wrapped[n.args[0].value] = bool(n.keywords) or wrapped.get(n.args[0].value, False)
                seen.add(id(n.args[0]))
        bare += [
            f"{path.name}:{n.lineno} {n.value[:60]}"
            for n in ast.walk(tree)
            if isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and id(n) not in seen
            and RUSSIAN.search(n.value)
            and n.value not in KEYS
            and not any(p in n.value for p in PATTERNS)
        ]
    return wrapped, bare


ENGLISH = """
import io
from pathlib import Path
import check_support
check_support.isolate()
from rich.console import Console
import console, hardware, router, ui
ui.console = Console(file=io.StringIO(), width=200, color_system=None)
hw = {"ram_gib": 32, "cores": 8, "threads": 16, "cuda": None,
      "gpus": [{"name": "NVIDIA GeForce RTX 4070", "vram_mib": 8192, "integrated": False}]}
here = [Path(e["file"]) for e in hardware.CATALOG[:3]]
missing = hardware.CATALOG[3:6]
console.core.model_size = lambda p: 2**30
console.shelf.offer = lambda hw, b: (missing[0], None, here, {here[1]: here[0]}, missing)
items, rows = console.model_rows(hw, "cuda", here[0])
options = console.Options.__new__(console.Options)
options.model, options.moe, options.mtp = here[0], True, True
options.flags = "--moe-cache-fit --cache-disk"
options.state = {"moe": True, "mtp": True, "ngram": True, "q8": True, "disk": False, "web": False, "ctx": 32768}
out = [console.short_pc(hw)] + [r.plain for r in rows] + [ui.footer(console.KEYS).plain]
out += [t + " " + g for _, t, g in options.rows()]
for name in [p.name for p in here] + [e["file"] for e in missing]:
    out += [console.purpose(Path(name)), " ".join(router.tags(Path(name)))]
print("\\n".join(out))
"""


def main():
    texts, bare = sources()
    assert not bare, "not translated: " + "; ".join(bare)
    english = json.loads((ROOT / "lang" / "en.json").read_text(encoding="utf8"))
    missing = [t for t in [*texts, *KEYS] if t not in english]
    assert not missing, f"{len(missing)} texts without English: {missing[:5]}"
    extra = [t for t in english if t not in texts and t not in KEYS]
    assert not extra, f"{len(extra)} unused translations: {extra[:5]}"
    for text, value in english.items():
        assert not RUSSIAN.search(value), value
        lead = lambda s: (s[: len(s) - len(s.lstrip())], s[len(s.rstrip()) :])
        assert lead(text) == lead(value), (text, value)
        if texts.get(text):
            assert fields(text) == fields(value), (text, value)
    print("dictionary PASS", len(english))
    assert (
        i18n.choose({"language": "en"}, lambda: "ru") == "en" and i18n.choose({"language": "ru"}, lambda: "en") == "ru"
    )
    assert (
        i18n.choose({}, lambda: "ru") == "ru"
        and i18n.choose({}, lambda: "de") == "en"
        and i18n.choose({"language": "xx"}, lambda: "de") == "en"
    )
    assert i18n.tr("нет такого {a}", a=1) == "нет такого 1"
    r = subprocess.run(
        [sys.executable, "-c", ENGLISH],
        cwd=ROOT,
        env=dict(os.environ, IMURD_LANG="en", PYTHONUTF8="1"),
        capture_output=True,
        text=True,
        encoding="utf8",
        timeout=180,
    )
    assert r.returncode == 0, r.stderr[-2000:]
    left = [l for l in r.stdout.splitlines() if RUSSIAN.search(l) and l.strip() != "Русский"]
    assert len(r.stdout.splitlines()) > 15 and not left, left[:10]
    print("screens PASS")


if __name__ == "__main__":
    main()

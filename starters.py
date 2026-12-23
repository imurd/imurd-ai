"""Starters: a new project whose index.html already works, with a small part of the task done right, and a task to
build on it. The browser calls a small model gets wrong when it writes them itself are there and correct: Web Audio
(gemma-4 wrote linearRampToValue for linearRampToValueAtTime), strokes on a canvas (lines of zero length draw
nothing), animation frames, keys. A library of helpers was tried first and did worse: the model made up functions
of it (2 of 8 child tasks against 4 of 8 without); extending code that works is what small models do best."""

from i18n import tr
import re
import shutil
from pathlib import Path

KIT = Path(__file__).resolve().parent / "starters"
# name, folder of the starter, task
STARTERS = [
    (
        tr("Фейерверк по клику"),
        "fireworks",
        tr(
            "Сделай из этой страницы фейерверк: по клику мышкой в этом месте взрывается разноцветный фейерверк из множества искр, которые падают вниз и гаснут."
        ),
    ),
    (
        tr("Пианино"),
        "piano",
        tr(
            "Сделай из этой страницы пианино на 8 клавиш: по нажатию мышкой или клавишами A S D F G H J K играет нота (до, ре, ми, фа, соль, ля, си, до), клавиша подсвечивается. Крупные цветные клавиши с буквами."
        ),
    ),
    (
        tr("Рисовалка"),
        "paint",
        tr(
            "Сделай из этой страницы рисовалку: 6 цветов, толщина кисти, кнопки «Очистить» и «Радуга» (кисть меняет цвет на ходу)."
        ),
    ),
    (
        tr("Игра «Змейка»"),
        "snake",
        tr(
            "Сделай из этой страницы игру «Змейка»: есть яблоки, змейка растёт, счёт и рекорд, при столкновении со стеной или с собой «Игра окончена» и кнопка «Ещё раз»."
        ),
    ),
    (tr("Своя страница или игра"), "page", tr("Сделай из этой страницы: <что на ней и как с ней играть>.")),
]


def home():
    """Where new projects go: Documents/imurd AI projects, or the home folder when there is no Documents."""
    docs = Path.home() / "Documents"
    return (docs if docs.is_dir() else Path.home()) / "imurd AI projects"


def create(index, base=None, lang="ru"):
    """Makes the project of starter index in a new folder under base and returns (folder, task)."""
    name, slug, task = STARTERS[index]
    base = Path(base) if base else home()
    base.mkdir(parents=True, exist_ok=True)
    n = 1
    while (base / (slug if n == 1 else f"{slug}-{n}")).exists():
        n += 1
    folder = base / (slug if n == 1 else f"{slug}-{n}")
    folder.mkdir()
    shutil.copyfile(KIT / "AGENTS.md", folder / "AGENTS.md")
    html = (KIT / slug / "index.html").read_text(encoding="utf8")
    html = re.sub(r"<title>.*?</title>", "<title>" + re.sub(r'[<>&"]', "", name) + "</title>", html, count=1)
    # The words of the page starter in the language of the program.
    words = {"@@HELLO@@": tr("Привет!"), "@@PRESS@@": tr("Нажми меня"), "@@COUNT@@": tr("Нажатий: ")}
    html = html.replace('<html lang="ru">', f'<html lang="{lang}">')
    for mark, word in words.items():
        html = html.replace(mark, word)
    (folder / "index.html").write_text(html, encoding="utf8")
    return folder, task

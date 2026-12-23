"""Interface language. The sources hold the Russian text; lang/<code>.json maps it to another language.
settings.json "language" decides, else the language of the system: Russian stays Russian, any other gets English.
A text without a translation is shown in Russian, never lost. The language is chosen once, at start."""

import json
import locale
import os
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
LANGUAGES = {"ru": "Русский", "en": "English"}


def system_language():
    """Two-letter code of the user's interface language."""
    if os.name == "nt":
        import ctypes

        try:
            return (locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage()) or "en")[:2].lower()
        except (AttributeError, OSError):
            return "en"
    for key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(key):
            return os.environ[key][:2].lower()
    return "en"


def choose(settings, system=system_language):
    """The language to use: settings.json, then the system."""
    wanted = settings.get("language") if isinstance(settings, dict) else None
    if wanted in LANGUAGES:
        return wanted
    return "ru" if system() in ("ru", "be", "kk", "uk") else "en"


def start():
    # IMURD_LANG is for the self-checks, which compare Russian texts on any computer.
    if os.environ.get("IMURD_LANG") in LANGUAGES:
        return os.environ["IMURD_LANG"]
    try:
        settings = json.loads(
            (Path(os.environ.get("IMURD_HOME") or FOLDER) / "settings.json").read_text(encoding="utf-8-sig")
        )
    except (OSError, ValueError):
        settings = {}
    return choose(settings)


def load(language):
    if language == "ru":
        return {}
    try:
        return json.loads((FOLDER / "lang" / (language + ".json")).read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


LANG = start()
TEXTS = load(LANG)


def tr(text, /, **values):
    """The text in the chosen language. {name} in it takes values[name]; braces are doubled only then, as in format()."""
    found = TEXTS.get(text, text)
    return found.format(**values) if values else found

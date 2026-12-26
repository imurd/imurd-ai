"""The chat page of imurd AI, served by llama-server itself (--path) on the address of the model: no server of its own,
no npm, no internet. The page lives in webchat/ of the program; each start copies it to webchat-page in the home
folder with config.js, the settings of this start (language, system message, the model chosen in imurd).
settings.json "webchat": "llama" brings back llama.cpp's own chat."""

import json
import shutil

import core
import i18n

SOURCE = core.ROOT / "webchat"


def wanted():
    """Whether imurd's page replaces llama.cpp's chat."""
    return str(core.CFG.get("webchat") or "imurd").lower() != "llama"


def prepare(model, system, photo):
    """The folder llama-server serves: the page and its config.js. Returns it."""
    # Not "webchat": the home folder is the program's own by default, and the page's source is there.
    target = core.HOME / "webchat-page"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(SOURCE, target)
    settings = dict(lang=i18n.LANG, system=system, model=model, photo=photo)
    (target / "config.js").write_bytes(
        ("window.IMURD = " + json.dumps(settings, ensure_ascii=False) + ";\n").encode("utf8")
    )
    return target

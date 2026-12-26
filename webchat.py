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


def prepare(model, system, photo, web=False, embed=None):
    """The folder llama-server serves: the page and its config.js. Returns it. web: the first value of the page's web
    switch, imurd's web option; the page searches through Exa itself, with the person's key from "exa_key". embed: the
    address of the embedding server for the workspaces (docsearch.py), None without it."""
    # Not "webchat": the home folder is the program's own by default, and the page's source is there.
    target = core.HOME / "webchat-page"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(SOURCE, target)
    exa_key = str(core.CFG.get("exa_key") or "").strip()
    settings = dict(lang=i18n.LANG, system=system, model=model, photo=photo, web=bool(web), exaKey=exa_key, embed=embed)
    (target / "config.js").write_bytes(
        ("window.IMURD = " + json.dumps(settings, ensure_ascii=False) + ";\n").encode("utf8")
    )
    return target

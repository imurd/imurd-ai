"""The whole way a person goes: the console's model list, the router, the chat page in a real browser, a message,
an answer. Not part of the quick tests: it needs a build, a small model and Edge or Chrome, and takes about a minute.

    uvx --with playwright --with psutil==7.2.2 --with textual==8.2.8 python tests/e2e/chat_e2e.py [screenshots folder]

It uses a temporary IMURD_HOME and port 8091: the person's settings and a running imurd are not touched."""

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = Path(tempfile.mkdtemp(prefix="imurd-e2e-"))
example = json.loads((ROOT / "settings.example.json").read_text(encoding="utf-8-sig"))
(HOME / "settings.json").write_text(json.dumps(dict(example, port=8091)), encoding="utf8")
os.environ["IMURD_HOME"] = str(HOME)
sys.path.insert(0, str(ROOT))

import console  # noqa: E402
import core  # noqa: E402
import hardware  # noqa: E402
import router  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else HOME / "shots"


def main():
    core.init()
    exe = next(iter(core.servers()), None)
    small = next((p for p in core.models() if "gemma-3-1b" in p.name.lower()), None)
    if not exe or not small:
        print("SKIP: needs a build and gemma-3-1b")
        return 0
    hw = hardware.detect()
    options = console.Options(hw, exe, small, hardware.build_backend(exe.parent) or "cpu")
    entries = console.chat_list(options, small)[:3]
    server = router.Router()
    SHOTS.mkdir(parents=True, exist_ok=True)
    try:
        console.start_router(server, exe, entries, entries[0][0])
        with sync_playwright() as p:
            browser = next(
                (
                    b
                    for b in (lambda: p.chromium.launch(channel="msedge"), lambda: p.chromium.launch(channel="chrome"))
                    if _try(b)
                ),
                None,
            )
            browser = browser() if browser else None
            if browser is None:
                print("SKIP: no Edge or Chrome")
                return 0
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            errors = []
            page.on("console", lambda m: m.type == "error" and errors.append(m.text))
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("response", lambda r: r.status >= 400 and errors.append(f"{r.status} {r.url}"))
            page.goto(core.URL)
            page.wait_for_timeout(2500)
            page.screenshot(path=str(SHOTS / "1-open.png"))
            # The message field is an editable block with the label "Type a message...".
            box = page.locator('[contenteditable="true"]').first
            box.click()
            page.keyboard.type("Ответь одним словом: столица Франции?")
            page.keyboard.press("Enter")
            start = time.monotonic()
            answer = ""
            while time.monotonic() - start < 90:
                page.wait_for_timeout(1000)
                if page.get_by_text("Unable to connect").count():
                    break
                text = page.inner_text("body")
                if "Париж" in text or "Paris" in text:
                    answer = "Paris"
                    break
            page.screenshot(path=str(SHOTS / "2-answer.png"))
            # What a person sees beside the answer: the list of models, then the chats on the left.
            page.mouse.click(918, 758)  # the model name in the message field
            page.wait_for_timeout(800)
            page.screenshot(path=str(SHOTS / "3-models.png"))
            page.keyboard.press("Escape")
            page.mouse.click(37, 37)
            page.wait_for_timeout(800)
            page.screenshot(path=str(SHOTS / "4-sidebar.png"))
            browser.close()
        print("answer:", answer or "NONE", "| page errors:", errors[:3])
        print("shots:", SHOTS)
        return 0 if answer else 1
    finally:
        server.stop()
        shutil.rmtree(HOME / "router-cache", ignore_errors=True)


def _try(launch):
    try:
        launch().close()
        return True
    except Exception:  # noqa: BLE001 the next browser is tried
        return False


if __name__ == "__main__":
    sys.exit(main())

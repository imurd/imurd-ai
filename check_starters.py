import check_support

check_support.isolate()
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import starters
import work

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d)
    folders = [starters.create(i, t)[0] for i in range(len(starters.STARTERS))]
    assert [f.name for f in folders] == ["fireworks", "piano", "paint", "snake", "page"], folders
    again, task = starters.create(1, t)
    assert again.name == "piano-2" and "A S D F G H J K" in task, (again, task)
    for f in folders:
        assert {p.name for p in f.iterdir()} == {"index.html", "AGENTS.md"}
        html = (f / "index.html").read_text(encoding="utf8")
        assert '<meta charset="utf-8">' in html and "http" not in html.lower().replace("<!doctype html>", ""), f
    # The program passes its own language; the words come from it.
    import i18n

    i18n.TEXTS, saved = i18n.load("en"), i18n.TEXTS
    try:
        english, _ = starters.create(4, t / "en", lang="en")
    finally:
        i18n.TEXTS = saved
    html = (english / "index.html").read_text(encoding="utf8")
    assert 'lang="en"' in html and "Press me" in html and "Presses: " in html and "Нажми" not in html, html
    # The calls a small model gets wrong are written right in the starters.
    piano = (folders[1] / "index.html").read_text(encoding="utf8")
    assert "exponentialRampToValueAtTime" in piano and "linearRampToValue(" not in piano
    assert not any("@@" in (f / "index.html").read_text(encoding="utf8") for f in folders)
    print("starters PASS")
    import preview

    exe = preview.browser()
    if not exe:
        print("starter pages SKIP: no Chromium-based browser")
    else:
        # Every starter works as it is: no console errors on loading, nor when the page check presses everything.
        from concurrent.futures import ThreadPoolExecutor

        def errors(f):
            url, server = preview.serve(f)
            try:
                loaded = preview.shoot(exe, url, f / "shot.png", 900, 640)
            finally:
                server.shutdown()
            (f / "shot.png").unlink()
            return [m for m in loaded + preview.exercise(f, exe) if work.PAGE_ERROR.search(m)]

        with ThreadPoolExecutor(5) as ex:
            for f, found in zip(folders, ex.map(errors, folders), strict=False):
                assert not found, (f.name, found)
        print("starter pages PASS")

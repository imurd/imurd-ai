import check_support

check_support.isolate()
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preview

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t = Path(d)
    folder = t / "project"
    folder.mkdir()
    assert preview.target(folder) is None
    (folder / "docs").mkdir()
    (folder / "docs/index.html").write_text("<h1>x</h1>")
    assert preview.target(folder) == ("static", folder / "docs")
    (folder / "index.html").write_text("<h1>root</h1>")
    assert preview.target(folder) == ("static", folder / "")
    (folder / "package.json").write_text(json.dumps({"scripts": {"build": "x", "start": "node s.js", "dev": "vite"}}))
    assert preview.target(folder) == ("npm", "dev"), "a dev server beats static files: it builds the page"
    (folder / "package.json").unlink()
    print("target PASS")

    exe = preview.browser()
    if not exe:
        print("screenshots SKIP: no Chromium-based browser")
    else:
        (folder / "index.html").write_text(
            '<html><body><h1>Привет</h1><script>console.error("page-error")</script></body></html>', encoding="utf8"
        )
        r = preview.run(t)
        assert [p.name for p in r["images"]] == ["desktop.png", "phone.png"] and all(
            p.stat().st_size > 1000 for p in r["images"]
        ), r
        assert any("page-error" in m for m in r["console"]), r["console"]
        print("screenshots PASS")
        import work

        # A page that loads cleanly but breaks at the first press: the check plays with it and the agent hears of it.
        (folder / "index.html").write_text(
            '<html><head><meta charset="utf-8"></head><body><button id="b">Играть</button><canvas width="400" height="300"></canvas>'
            "<script>b.onclick=()=>{const g=new AudioContext().createGain();g.gain.linearRampToValue(0,1)};"
            'document.querySelector("canvas").onmousedown=()=>{};</script></body></html>',
            encoding="utf8",
        )
        code, out = work.page_errors(t, lambda m: None)
        assert code == 1 and "ломается" in out and "linearRampToValue" in out, out
        (folder / "index.html").write_text(
            '<html><body><button id="b">Ok</button><script>b.onclick=()=>document.title="ok";'
            'document.addEventListener("keydown",e=>{if(e.key==="ArrowUp")document.title="up"})</script></body></html>',
            encoding="utf8",
        )
        assert work.page_errors(t, lambda m: None) == (0, "")
        import subprocess

        real = preview.shoot

        def hung(*a, **k):
            raise subprocess.TimeoutExpired("edge", 90)

        preview.shoot = hung
        try:
            assert work.page_errors(t, lambda m: None) == (1, work.HANG), (
                "a page that hangs the browser goes back to the agent"
            )
        finally:
            preview.shoot = real
        print("page exercise PASS")
        if shutil.which("npm"):
            # The source of the run lives elsewhere; named as the copy, so the copy keeps its name.
            src = t / "origin" / "project"
            (src / "node_modules").mkdir(parents=True)
            (t / "source.txt").write_text(str(src))
            (folder / "package.json").write_text(json.dumps({"scripts": {"dev": "node server.js"}}))
            (folder / "server.js").write_text(
                "require('http').createServer((q,r)=>{r.setHeader('Content-Type','text/html');"
                "r.end('<h1>dev</h1><script>console.log(\"dev-page\")</script>')}).listen(process.env.PORT,()=>console.log('Local: http://localhost:'+process.env.PORT+'/'))"
            )
            r = preview.run(t)
            assert any("dev-page" in m for m in r["console"]) and not (folder / "node_modules").exists(), r
            print("dev server PASS")

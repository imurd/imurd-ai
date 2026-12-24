"""Preview of a job copy for the person: serves the page or starts the project's dev server, takes screenshots at
desktop and phone width with a headless browser and collects the page's console messages and the server output.
The browser runs with an empty profile of its own; the user's browser profile is never touched."""

from i18n import tr
import functools
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import system
import work
import packages

SIZES = [("desktop", 1280, 800), ("phone", 390, 844)]
SCRIPTS = ("dev", "start", "preview")
STATIC = ("", "public", "dist", "build", "docs", "site")
URL = re.compile(r'https?://(?:localhost|127\.0\.0\.1|\[::1\]|0\.0\.0\.0):\d+[^\s\'"]*')


def browser():
    """A Chromium-based browser that can take headless screenshots: Edge is part of Windows."""
    if system.WINDOWS:
        for base in (
            os.environ.get("ProgramFiles(x86)"),
            os.environ.get("ProgramFiles"),
            os.environ.get("LOCALAPPDATA"),
        ):
            for rel in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
                if base and (Path(base) / rel).is_file():
                    return str(Path(base) / rel)
        return None
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "microsoft-edge"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def target(folder):
    """('npm', script) for a project with a dev server script, ('static', folder with index.html) or None."""
    package = folder / "package.json"
    if package.is_file():
        import json

        try:
            scripts = json.loads(package.read_text(encoding="utf8")).get("scripts") or {}
        except ValueError:
            scripts = {}
        for name in SCRIPTS:
            if name in scripts:
                return "npm", name
    for rel in STATIC:
        if (folder / rel / "index.html").is_file():
            return "static", folder / rel
    return None


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def serve(folder):
    """A static file server on a free local port. Returns (url, server)."""
    handler = functools.partial(QuietHandler, directory=str(folder))
    server = ThreadingHTTPServer(("127.0.0.1", free_port()), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}/", server


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def start_dev(folder, root, script, log, report=lambda m: None):
    """npm run <script> with the job's copy of the packages. Returns (url, process, packages)."""
    if not work.link_modules_possible(root):
        raise ValueError(tr("Для предпросмотра через npm установите пакеты в исходном проекте (npm install)."))
    report(tr("Предпросмотр · готовлю пакеты"))
    modules = work.attach_modules(folder, root, report)
    port = free_port()
    env = dict(os.environ, PORT=str(port), BROWSER="none", FORCE_COLOR="0", NO_COLOR="1")
    out = log.open("wb")
    proc = subprocess.Popen(
        system.shell(f"npm run {script}"),
        cwd=folder,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=out,
        stderr=subprocess.STDOUT,
    )
    proc.log_file = out
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        text = log.read_text(encoding="utf8", errors="replace")
        found = URL.search(text)
        if found:
            return found[0].replace("0.0.0.0", "127.0.0.1"), proc, modules
        if proc.poll() is not None:
            break
        time.sleep(0.5)
    work.stop_tree(proc)
    out.close()
    packages.detach(modules)
    raise ValueError(tr("npm run {script} не показал адрес за 90 с. Журнал: {log}", script=script, log=log))


def shoot(exe, url, png, width, height):
    """Screenshot and the console messages of the page itself."""
    # Hosts without unprivileged user namespaces (CI runners, some containers) cannot start Chrome's sandbox.
    # Turning it off is an explicit choice of that host, never a fallback: the page is code the agent wrote.
    sandbox = ["--no-sandbox"] if os.environ.get("IMURD_BROWSER_NO_SANDBOX") == "1" else []
    with tempfile.TemporaryDirectory(prefix="imurd-browser-") as profile:
        r = subprocess.run(
            [
                exe,
                "--headless=new",
                *sandbox,
                "--disable-gpu",
                "--no-first-run",
                "--disable-extensions",
                "--hide-scrollbars",
                f"--user-data-dir={profile}",
                "--enable-logging=stderr",
                "--v=0",
                "--virtual-time-budget=4000",
                f"--window-size={width},{height}",
                f"--screenshot={png}",
                url,
            ],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=90,
        )
    console = [m[1] for m in re.finditer(r"CONSOLE[^\]]*\] (.+?), source: (?!chrome-extension)", r.stderr)]
    if not png.is_file():
        raise ValueError(tr("Браузер не сделал снимок: ") + r.stderr[-300:])
    return console


# Plays with a page the way a person would: a click in the middle, the arrows, space and letters, a stroke on the
# largest canvas, a press of each visible button. Errors that show only then (a sound that never plays, a click
# handler on a layer that lets clicks through) reach the console like those of loading. Each action is guarded,
# so the script itself adds nothing to the console.
EXERCISE = r"""window.addEventListener('load',()=>setTimeout(()=>{
const tryit=(f)=>{try{f();}catch(e){}};
const mouse=(el,type,x,y)=>{const o={bubbles:true,cancelable:true,clientX:x,clientY:y,button:0,buttons:1,pointerId:1,isPrimary:true};
 tryit(()=>el.dispatchEvent(new PointerEvent(type.replace('mouse','pointer'),o)));tryit(()=>el.dispatchEvent(new MouseEvent(type,o)));};
const cx=innerWidth/2,cy=innerHeight/2,mid=document.elementFromPoint(cx,cy)||document.body;
['mousedown','mouseup','click'].forEach(t=>mouse(mid,t,cx,cy));
for(const k of ['ArrowUp','ArrowRight','ArrowDown','ArrowLeft',' ','Enter','a','s','d','f'])
 for(const t of ['keydown','keyup'])tryit(()=>document.dispatchEvent(new KeyboardEvent(t,{key:k,code:k===' '?'Space':k.length>1?k:'Key'+k.toUpperCase(),bubbles:true})));
const canvas=[...document.querySelectorAll('canvas')].sort((a,b)=>b.width*b.height-a.width*a.height)[0];
if(canvas){const r=canvas.getBoundingClientRect();mouse(canvas,'mousedown',r.left+r.width/3,r.top+r.height/3);
 for(let i=1;i<8;i++)mouse(canvas,'mousemove',r.left+r.width/3+i*6,r.top+r.height/3+i*4);mouse(canvas,'mouseup',r.left+r.width/2,r.top+r.height/2);}
[...document.querySelectorAll('button,[role=button]')].filter(b=>b.getClientRects().length&&!(b.form&&b.type!=='button')).slice(0,12)
 .forEach(b=>{const r=b.getBoundingClientRect();['mousedown','mouseup'].forEach(t=>mouse(b,t,r.left+2,r.top+2));tryit(()=>b.click());});
},300));"""


def exercise(folder, exe, script=EXERCISE):
    """Console messages of a static page while script (EXERCISE: plays with it) runs in a copy of it; [] for other projects."""
    kind = target(folder)
    if not kind or kind[0] != "static":
        return []
    with tempfile.TemporaryDirectory(prefix="imurd-exercise-") as tmp:
        site = Path(tmp) / "site"
        shutil.copytree(kind[1], site, ignore=shutil.ignore_patterns(".git", "node_modules"))
        (site / "zz_imurd_exercise.js").write_text(script, encoding="utf8")
        index = site / "index.html"
        html = index.read_text(encoding="utf8", errors="replace")
        tag = '<script src="zz_imurd_exercise.js" charset="utf-8"></script>'
        index.write_text(
            html.replace("</body>", tag + "</body>", 1) if "</body>" in html else html + tag, encoding="utf8"
        )
        url, server = serve(site)
        try:
            return shoot(exe, url, Path(tmp) / "exercise.png", 1280, 800)
        finally:
            server.shutdown()


def run(root, report=lambda m: None):
    """Screenshots of the job copy in root/preview. Returns dict(images, console, url, log)."""
    import work

    folder = work.copy_folder(root)
    exe = browser()
    if not exe:
        raise ValueError(tr("Нужен браузер на основе Chromium: Edge, Chrome или Chromium."))
    kind = target(folder)
    if not kind:
        raise ValueError(tr("Нечего показать: нет index.html и скриптов dev, start или preview в package.json."))
    out = root / "preview"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    log = out / "server.log"
    proc = modules = server = None
    try:
        if kind[0] == "static":
            report(tr("Предпросмотр · раздаю ") + str(kind[1].relative_to(folder) or "."))
            url, server = serve(kind[1])
        else:
            report(tr("Предпросмотр · npm run {kind}", kind=kind[1]))
            url, proc, modules = start_dev(folder, root, kind[1], log, report)
        images = []
        console = []
        for name, width, height in SIZES:
            report(tr("Предпросмотр · снимок {name} {width}×{height}", name=name, width=width, height=height))
            png = out / f"{name}.png"
            console += shoot(exe, url, png, width, height)
            images.append(png)
        console = list(dict.fromkeys(console))
        (out / "console.txt").write_text("\n".join(console), encoding="utf8")
        return dict(images=images, console=console, url=url, log=log if log.exists() else None)
    finally:
        if server:
            server.shutdown()
        if proc:
            work.stop_tree(proc)
            proc.log_file.close()
        packages.detach(modules)

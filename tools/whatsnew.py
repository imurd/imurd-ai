"""What a llama.cpp build can do that the last one could not: options of llama-server --help, compared.
  python tools/whatsnew.py                      the newest build in versions/ against the last snapshot
  python tools/whatsnew.py OLD.exe NEW.exe      two servers
  python tools/whatsnew.py OLD.txt NEW.exe      a saved --help against a server
Snapshots go to tools/llama-help/<build>.txt, so the next build is compared with this one. It prints new and removed
options, new values in their lists (such as the kinds of --spec-type) and changed defaults; the report also goes to
results/whatsnew-<old>-<new>.md. Nothing is switched on: a new option earns a default only after a bench."""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SNAPSHOTS = ROOT / "tools" / "llama-help"
# An option line: two-space indent at most, then -x or --long names separated by commas.
OPTION = re.compile(r"^\s{0,6}(-{1,2}[A-Za-z0-9][\w.-]*(?:[ ,]+-{1,2}[A-Za-z0-9][\w.-]*)*)(.*)$")
DEFAULT = re.compile(r"\(default:\s*([^)]*)\)", re.S)


def help_text(source):
    """The --help of a server binary, or the text of a saved one."""
    p = Path(source)
    if p.suffix.lower() == ".txt":
        return p.read_text(encoding="utf8")
    r = subprocess.run([str(p), "--help"], capture_output=True, text=True, errors="replace", timeout=60)
    return r.stdout + r.stderr


def options(text):
    """{name: (all names, description)} for each option; the longest --name is the key."""
    out = {}
    current = None
    for line in text.splitlines():
        m = OPTION.match(line)
        if m and not line.startswith(" " * 8):
            names = [n for n in re.split(r"[ ,]+", m[1]) if n.startswith("-")]
            current = max(names, key=len)
            # The rest of the line: a value placeholder, then the description after two spaces.
            out[current] = [names, m[2].strip()]
        elif current and line.strip():
            if line.startswith(" " * 8):
                out[current][1] += " " + line.strip()
            else:
                current = None
        elif not line.strip():
            current = None
    return {k: (v[0], re.sub(r"\s+", " ", v[1]).strip()) for k, v in out.items()}


def values(description):
    """Words of comma lists: 'none,draft-simple,draft-mtp' gives {'none','draft-simple','draft-mtp'}."""
    return {w for chunk in re.findall(r"\b[\w.-]+(?:,[\w.-]+)+\b", description) for w in chunk.split(",")}


def compare(old, new):
    """Markdown lines: what is new, gone and changed in new against old."""
    lines = []
    added = [k for k in new if k not in old]
    gone = [k for k in old if k not in new]
    if added:
        lines.append(f"## New options ({len(added)})")
        lines += [f"- `{', '.join(new[k][0])}` {new[k][1]}" for k in added]
    if gone:
        lines.append(f"## Removed options ({len(gone)})")
        lines += [f"- `{k}`" for k in gone]
    changed = []
    for k in new:
        if k not in old or old[k][1] == new[k][1]:
            continue
        a, b = old[k][1], new[k][1]
        more = sorted(values(b) - values(a))
        less = sorted(values(a) - values(b))
        da = DEFAULT.findall(a)
        db = DEFAULT.findall(b)
        parts = []
        if more:
            parts.append("new values: " + ", ".join(more))
        if less:
            parts.append("values gone: " + ", ".join(less))
        if da != db:
            parts.append(f"default {', '.join(da) or 'none'} → {', '.join(db) or 'none'}")
        changed.append(
            f"- `{k}`: "
            + ("; ".join(parts) if parts else "description changed")
            + (f"\n  - now: {b[:300]}" if not parts else "")
        )
    if changed:
        lines.append(f"## Changed options ({len(changed)})")
        lines += changed
    return lines or ["No changes in the options."]


def newest_build():
    builds = sorted(
        (ROOT / "versions").glob("b*"),
        key=lambda p: int(re.match(r"b(\d+)", p.name)[1]) if re.match(r"b(\d+)", p.name) else 0,
    )
    for b in reversed(builds):
        exe = b / ("llama-server.exe" if sys.platform == "win32" else "llama-server")
        if exe.is_file():
            return b.name, exe
    sys.exit("No llama.cpp build in versions/")


def build_name(source):
    m = re.search(r"b\d+", str(source))
    return m[0] if m else Path(source).stem


def main():
    args = sys.argv[1:]
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    if len(args) == 2:
        old_src, new_src = args
        old_name, new_name = build_name(old_src), build_name(new_src)
    elif not args:
        new_name, new_src = newest_build()
        new_name = build_name(new_name)
        earlier = sorted(
            (p for p in SNAPSHOTS.glob("b*.txt") if build_name(p) != new_name), key=lambda p: int(build_name(p)[1:])
        )
        if not earlier:
            (SNAPSHOTS / f"{new_name}.txt").write_text(help_text(new_src), encoding="utf8")
            print(f"Saved the options of {new_name}; the next build will be compared with it.")
            return
        old_src = earlier[-1]
        old_name = build_name(old_src)
    else:
        sys.exit(__doc__)
    new_text = help_text(new_src)
    if new_name.startswith("b"):
        (SNAPSHOTS / f"{new_name}.txt").write_text(new_text, encoding="utf8")
    report = [f"# llama-server {old_name} → {new_name}", "", *compare(options(help_text(old_src)), options(new_text))]
    out = Path("C:/imurd-bench/results") if Path("C:/imurd-bench").is_dir() else ROOT / "results"
    try:
        import paths

        out = paths.results()
    except ImportError:
        pass
    out.mkdir(parents=True, exist_ok=True)
    (out / f"whatsnew-{old_name}-{new_name}.md").write_text("\n".join(report) + "\n", encoding="utf8")
    print("\n".join(report))


if __name__ == "__main__":
    main()

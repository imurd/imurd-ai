"""How much multi-token prediction (MTP) speeds up a model here, before it is switched on by default.
For each model with an MTP layer it starts llama-server without drafting and with --spec-draft-n-max 2, 3 and 4, asks the
same coding questions greedily and reports generation speed, the share of drafted tokens the model accepted, video
memory after loading and whether the answers are the same as without drafting (they must be).
  python bench/mtp_speed.py [--model NAME-PART ...] [--tokens 400]
Results go to results/mtp-<time>.json and .md. Nothing else may use the video card meanwhile."""

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import core
import paths

PORT = 8091
QUESTIONS = [
    'Write a Python function that parses a duration like "1h30m15s" into seconds, with a docstring and three doctests.',
    "Refactor this JavaScript into a small class with methods add, remove and total:\n"
    "let items=[];function add(n,p){items.push({n,p})}\nfunction remove(n){items=items.filter(i=>i.n!==n)}\n"
    "function total(){let s=0;for(const i of items)s+=i.p;return s}",
    "Explain in plain words what a race condition is and show a minimal Python example with threading and its fix.",
]


def vram():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=20,
        ).stdout
        return sum(int(x) for x in out.split())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def ask(question, tokens):
    body = json.dumps(
        {
            "messages": [{"role": "user", "content": question}],
            "max_tokens": tokens,
            "temperature": 0,
            "top_k": 1,
            "chat_template_kwargs": {"enable_thinking": False},
        }
    ).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/v1/chat/completions", body, {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        data = json.load(r)
    return data["choices"][0]["message"].get("content") or "", data.get("timings", {})


def run(model, draft, n, tokens, log):
    args = [
        core.CFG["server"],
        "-m",
        str(model),
        "--host",
        "127.0.0.1",
        "--port",
        str(PORT),
        "-np",
        "1",
        "-c",
        "32768",
        "-t",
        "8",
        "--fit",
        "on",
        "--fit-target",
        "1024",
        "-fa",
        "auto",
        "-ctk",
        "f16",
        "-ctv",
        "f16",
        "--load-mode",
        "none",
    ]
    if n:
        args += [
            "--spec-type",
            "draft-mtp",
            "--spec-draft-n-max",
            str(n),
            *(["--model-draft", str(draft[1])] if draft[0] == "sidecar" else []),
        ]
    with log.open("ab") as out:
        out.write(f"\n=== {model.name} n={n}\n{subprocess.list2cmdline(args)}\n".encode())
        out.flush()
        proc = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 300
        while True:
            if proc.poll() is not None:
                return {"n": n, "error": f"server exited with {proc.returncode}"}
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=5) as r:
                    if r.status == 200:
                        break
            except OSError:
                pass
            if time.monotonic() > deadline:
                return {"n": n, "error": "server did not start in 5 minutes"}
            time.sleep(1)
        memory = vram()
        ask("Say hi.", 8)
        answers = []
        made = 0
        spent = 0
        drafted = 0
        accepted = 0
        for q in QUESTIONS:
            text, t = ask(q, tokens)
            answers.append(text)
            made += t.get("predicted_n", 0)
            spent += t.get("predicted_ms", 0)
            drafted += t.get("draft_n", 0)
            accepted += t.get("draft_n_accepted", 0)
        return {
            "n": n,
            "tok_s": round(made / spent * 1000, 1) if spent else None,
            "tokens": made,
            "drafted": drafted,
            "accepted": round(accepted / drafted, 3) if drafted else None,
            "vram_mib": memory,
            "answers": answers,
        }
    finally:
        proc.kill()
        proc.wait()
        time.sleep(3)


def main():
    a = argparse.ArgumentParser()
    a.add_argument(
        "--model", action="append", help="part of the model file name; default: every model with an MTP layer"
    )
    a.add_argument("--tokens", type=int, default=400)
    a.add_argument("--draft", default="0,2,3,4", help="draft lengths, 0 is without MTP")
    o = a.parse_args()
    found = [(p, core.drafter(p)) for p in core.models()]
    found = [(p, d) for p, d in found if d and (not o.model or any(m.lower() in p.name.lower() for m in o.model))]
    if not found:
        sys.exit("No model with an MTP layer found")
    out = paths.results()
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = out / f"mtp-{stamp}.log"
    rows = []
    for model, draft in found:
        base = None
        for n in [int(x) for x in o.draft.split(",")]:
            r = run(model, draft, n, o.tokens, log)
            r["model"] = model.name
            r["drafter"] = draft[0]
            if n == 0 and "answers" in r:
                base = r
            if base and "answers" in r:
                r["same"] = r["answers"] == base["answers"]
                r["speedup"] = round(r["tok_s"] / base["tok_s"], 2) if r["tok_s"] and base["tok_s"] else None
            rows.append(r)
            print(model.name, "n=", n, {k: v for k, v in r.items() if k not in ("answers", "model")}, flush=True)
    (out / f"mtp-{stamp}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf8")
    lines = [
        "| model | MTP | draft | tok/s | speed-up | accepted | VRAM MiB | same answers |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['model']} | {r['drafter']} | {r['n'] or 'off'} | {r.get('tok_s', '—')} | {r.get('speedup', '—')} | "
            f"{r.get('accepted') or '—'} | {r.get('vram_mib', '—')} | {r.get('same', '—') if r['n'] else ''} |"
            + (f" {r['error']}" if "error" in r else "")
        )
    (out / f"mtp-{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

"""How much n-gram drafting (--spec-type ngram-mod) and KV-shift reuse of the prompt cache (--cache-reuse) help here,
alone and with MTP, before either is switched on by default.
Three workloads, greedy:
  gen   - the coding questions of mtp_speed.py: new text, little to copy;
  echo  - "change one function and give back the whole file": what an agent does when it rewrites a file;
  shift - an agent's second request after an early part of the conversation shrank (a long tool output cut, as
          OpenCode does when it prunes): the rest is the same text, moved. Prompt tokens processed and their time.
  python bench/spec_speed.py [--model NAME-PART ...]
Results go to results/spec-<time>.json and .md. Nothing else may use the video card meanwhile."""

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
from mtp_speed import PORT, QUESTIONS, vram

ROOT = Path(__file__).resolve().parents[1]
ECHO = (
    "Here is a Python module. Add a one-line comment above every function saying what it returns, change nothing else, "
    "and answer with the whole file in one code block.\n\n```python\n"
    + (ROOT / "preview.py").read_text(encoding="utf8")
    + "```"
)
LONG = [(ROOT / "work.py").read_text(encoding="utf8")[:12000], (ROOT / "hub.py").read_text(encoding="utf8")[:12000]]


def ask(messages, tokens):
    body = json.dumps(
        {
            "messages": messages,
            "max_tokens": tokens,
            "temperature": 0,
            "top_k": 1,
            "chat_template_kwargs": {"enable_thinking": False},
        }
    ).encode()
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/v1/chat/completions", body, {"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=900) as r:
        data = json.load(r)
    return data["choices"][0]["message"].get("content") or "", data.get("timings", {})


def shift_messages(first):
    """A conversation with two long tool outputs; the second request has the first one cut to a line."""
    return [
        {"role": "system", "content": "You are a coding agent. Read the files and answer briefly."},
        {"role": "user", "content": "Read work.py."},
        {"role": "assistant", "content": "Reading work.py."},
        {"role": "user", "content": "Tool output:\n" + (LONG[0] if first else "[output cut]")},
        {"role": "assistant", "content": "Done. Now hub.py."},
        {"role": "user", "content": "Tool output:\n" + LONG[1]},
        {"role": "assistant", "content": "Read both."},
        {"role": "user", "content": "Name the first function defined in hub.py. One line."},
    ]


def start(model, extra, log, name):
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
        *extra,
    ]
    with log.open("ab") as out:
        out.write(f"\n=== {model.name} {name}\n{subprocess.list2cmdline(args)}\n".encode())
        out.flush()
        proc = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    deadline = time.monotonic() + 300
    while True:
        if proc.poll() is not None:
            return proc, f"server exited with {proc.returncode}"
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=5) as r:
                if r.status == 200:
                    return proc, None
        except OSError:
            pass
        if time.monotonic() > deadline:
            return proc, "server did not start in 5 minutes"
        time.sleep(1)


def measure(model, name, extra, log):
    proc, error = start(model, extra, log, name)
    try:
        if error:
            return {"variant": name, "error": error}
        r = {"variant": name, "vram_mib": vram()}
        ask([{"role": "user", "content": "Say hi."}], 8)
        answers = []
        for work, items, tokens in (
            ("gen", [[{"role": "user", "content": q}] for q in QUESTIONS], 400),
            ("echo", [[{"role": "user", "content": ECHO}]], 3000),
        ):
            made = spent = drafted = accepted = 0
            for m in items:
                text, t = ask(m, tokens)
                answers.append(text)
                made += t.get("predicted_n", 0)
                spent += t.get("predicted_ms", 0)
                drafted += t.get("draft_n", 0)
                accepted += t.get("draft_n_accepted", 0)
            r[work + "_tok_s"] = round(made / spent * 1000, 1) if spent else None
            r[work + "_accepted"] = round(accepted / drafted, 3) if drafted else None
        ask(shift_messages(True), 16)
        text, t = ask(shift_messages(False), 16)
        r["shift_prompt_n"] = t.get("prompt_n")
        r["shift_prompt_ms"] = round(t.get("prompt_ms", 0))
        r["answers"] = answers
        return r
    finally:
        proc.kill()
        proc.wait()
        time.sleep(3)


def variants(model):
    mtp = core.drafter(model)
    m = (
        [
            "--spec-type",
            "draft-mtp",
            "--spec-draft-n-max",
            "3",
            *(["--model-draft", str(mtp[1])] if mtp and mtp[0] == "sidecar" else []),
        ]
        if mtp
        else None
    )
    out = [("base", []), ("ngram", ["--spec-type", "ngram-mod"]), ("reuse", ["--cache-reuse", "256"])]
    if m:
        both = list(m)
        both[1] = "draft-mtp,ngram-mod"
        out += [("mtp", m), ("mtp+ngram", both), ("mtp+reuse", m + ["--cache-reuse", "256"])]
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--model", action="append", required=True, help="part of the model file name")
    o = a.parse_args()
    found = [p for p in core.models() if any(x.lower() in p.name.lower() for x in o.model)]
    if not found:
        sys.exit("No such model")
    out = paths.results()
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = out / f"spec-{stamp}.log"
    rows = []
    for model in found:
        base = None
        for name, extra in variants(model):
            r = measure(model, name, extra, log)
            r["model"] = model.name
            if name == "base" and "answers" in r:
                base = r
            if base and "answers" in r and name != "base":
                r["same"] = r["answers"] == base["answers"]
            rows.append(r)
            print(model.name, {k: v for k, v in r.items() if k not in ("answers", "model")}, flush=True)
            (out / f"spec-{stamp}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf8")
    lines = [
        "| model | variant | gen tok/s | echo tok/s | echo accepted | shift prompt tokens | shift ms | VRAM MiB | same answers |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['model']} | {r['variant']} | {r.get('gen_tok_s', '—')} | {r.get('echo_tok_s', '—')} | {r.get('echo_accepted') or '—'} | "
            f"{r.get('shift_prompt_n', '—')} | {r.get('shift_prompt_ms', '—')} | {r.get('vram_mib', '—')} | {r.get('same', '')} |"
            + (f" {r['error']}" if "error" in r else "")
        )
    (out / f"spec-{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

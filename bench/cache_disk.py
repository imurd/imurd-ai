"""Two options of newer llama.cpp builds, measured before either is used (see tools/whatsnew.py):
  disk  - --cache-disk: is a long prompt read again after a restart, or loaded from the disk cache? The prompt of an
          agent (two long tool outputs) is sent, then another one so the first leaves the RAM cache, the server is
          stopped and started with the same folder, and the first prompt is sent again: tokens processed and time.
  fit   - --moe-cache-fit: the server picks the experts kept in the CPU, threads and batch sizes itself. Generation and
          prompt speed and video memory against the arguments the program gives now.
  python bench/cache_disk.py [--model NAME-PART ...]
Results go to results/cache-<time>.json and .md. Nothing else may use the video card meanwhile."""

import argparse
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import core
import paths
from mtp_speed import PORT, QUESTIONS, vram
from spec_speed import shift_messages, LONG


def other_messages():
    """A second long prompt with another beginning, so the first one leaves the slot and the small RAM cache."""
    return [
        {"role": "system", "content": "You review code."},
        {"role": "user", "content": "Review this:\n" + LONG[1] + "\n" + LONG[0][:4000]},
        {"role": "user", "content": "One line."},
    ]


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
        return json.load(r).get("timings", {})


def start(model, args, log, name):
    cmd = [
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
        *args,
    ]
    with log.open("ab") as out:
        out.write(f"\n=== {model.name} {name}\n{subprocess.list2cmdline(cmd)}\n".encode())
        out.flush()
        proc = subprocess.Popen(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    deadline = time.monotonic() + 400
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
            return proc, "server did not start"
        time.sleep(1)


def stop(proc):
    proc.terminate()
    try:
        proc.wait(30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    time.sleep(3)


OURS = ["--fit", "on", "--fit-target", "1024", "-fa", "auto", "-ctk", "q8_0", "-ctv", "q8_0", "-t", "8"]


def disk(model, log, folder):
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    args = OURS + ["--cache-ram", "512", "--cache-disk", str(folder), "--cache-disk-min-tokens", "512"]
    proc, error = start(model, args, log, "disk 1")
    try:
        if error:
            return {"test": "disk", "error": error}
        cold = ask(shift_messages(True), 16)
        ask(other_messages(), 16)
        ask([{"role": "user", "content": "Say hi."}], 8)
    finally:
        stop(proc)
    saved = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    proc, error = start(model, args, log, "disk 2")
    try:
        if error:
            return {"test": "disk", "error": "restart: " + error}
        warm = ask(shift_messages(True), 16)
    finally:
        stop(proc)
    shutil.rmtree(folder, ignore_errors=True)
    return {
        "test": "disk",
        "cold_prompt_n": cold.get("prompt_n"),
        "cold_ms": round(cold.get("prompt_ms", 0)),
        "restart_prompt_n": warm.get("prompt_n"),
        "restart_ms": round(warm.get("prompt_ms", 0)),
        "disk_mib": round(saved / 2**20, 1),
    }


def speed(model, log, name, args):
    proc, error = start(model, args, log, name)
    try:
        if error:
            return {"test": name, "error": error}
        memory = vram()
        ask([{"role": "user", "content": "Say hi."}], 8)
        g = ask([{"role": "user", "content": QUESTIONS[0]}], 300)
        p = ask(shift_messages(True), 8)
        return {
            "test": name,
            "gen_tok_s": round(g.get("predicted_per_second", 0), 1),
            "prompt_tok_s": round(p.get("prompt_per_second", 0)),
            "prompt_n": p.get("prompt_n"),
            "vram_mib": memory,
        }
    finally:
        stop(proc)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--model", action="append", required=True)
    o = a.parse_args()
    found = [p for p in core.models() if any(x.lower() in p.name.lower() for x in o.model)]
    out = paths.results()
    out.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = out / f"cache-{stamp}.log"
    rows = []
    for model in found:
        tests = [lambda: disk(model, log, out / "cache-disk-tmp"), lambda: speed(model, log, "ours", OURS)]  # noqa: B023
        if "A3B" in model.name:
            tests += [
                lambda: speed(model, log, "moe-cache-fit", OURS + ["--moe-cache-fit"]),  # noqa: B023
                lambda: speed(
                    model,  # noqa: B023
                    log,
                    "moe-cache-fit alone",
                    ["--moe-cache-fit", "-fa", "auto", "-ctk", "q8_0", "-ctv", "q8_0"],
                ),
            ]
        for t in tests:
            try:
                r = t()
            except Exception as e:
                r = {"test": "?", "error": repr(e)[:300]}
            r["model"] = model.name
            rows.append(r)
            print(r, flush=True)
            (out / f"cache-{stamp}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf8")
    lines = ["| model | test | result |", "|---|---|---|"]
    for r in rows:
        lines.append(
            f"| {r['model']} | {r['test']} | "
            + ", ".join(f"{k} {v}" for k, v in r.items() if k not in ("model", "test"))
            + " |"
        )
    (out / f"cache-{stamp}.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()

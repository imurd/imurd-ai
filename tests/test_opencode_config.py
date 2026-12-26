"""OpenCode drops what it does not know without a word: a top-level "policies", a misspelled key, a rule with an
unknown effect. These checks ask OpenCode itself (opencode debug config) what it kept of every config imurd writes,
so an OpenCode that reads them differently fails here, not in the hands of a person. CI downloads the pinned OpenCode
for them; elsewhere they are skipped without it."""

import json
import shutil
import subprocess

import pytest

import companions
import work

PINNED = companions.OPENCODE


def opencode():
    own = companions.folder("opencode") / companions.pin("opencode")[3] if companions.pin("opencode") else None
    exe = str(own) if own and own.is_file() else shutil.which("opencode")
    if not exe:
        return None
    version = subprocess.run(
        [exe, "--version"], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL
    ).stdout
    return exe if PINNED in version else None


EXE = opencode()
pytestmark = pytest.mark.skipif(not EXE, reason="OpenCode " + PINNED + " not found")

CASES = {
    "job": dict(mode="dev", test="python -m unittest discover", locked=["secret.txt"]),
    "job, read only": dict(mode="read"),
    "conversation": dict(mode="assist"),
    "conversation with the web": dict(mode="assist", web=True),
    "conversation with imurd-check": dict(mode="assist", live=True),
}


def kept(tmp_path, config):
    folder = tmp_path / "run" / "project"
    folder.mkdir(parents=True)
    (folder.parent / "opencode.json").write_bytes(json.dumps(config, ensure_ascii=False).encode("utf8"))
    env = work.environment(folder)
    out = folder.parent / "debug-config.json"
    err = folder.parent / "debug-config.err"
    # debug config starts OpenCode's background server, which keeps a pipe open: the output goes to a file, and the
    # server of this home is stopped after it. On Windows under load that server sometimes cannot rename its own
    # service.json (EPERM) and exits: a race of OpenCode, not of the config, tried again. Jobs and conversations of imurd
    # run with --standalone, without that server.
    for _ in range(3):
        try:
            with out.open("wb") as f, err.open("wb") as e:
                code = subprocess.run(
                    [EXE, "debug", "config"],
                    cwd=folder,
                    env=env,
                    stdout=f,
                    stderr=e,
                    stdin=subprocess.DEVNULL,
                    timeout=60,
                ).returncode
        finally:
            subprocess.run(
                [EXE, "service", "stop"], cwd=folder, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=30
            )
        text = out.read_bytes().decode("utf8")
        if code == 0 or b"EPERM" not in err.read_bytes():
            break
    assert text.strip(), (
        f"opencode debug config gave nothing, code {code}: " + err.read_bytes().decode(errors="replace")[-800:]
    )
    sources = json.loads(text)
    return next(s["info"] for s in sources if s["type"] == "document" and s["path"].endswith("opencode.json"))


def lost(mine, got, path=""):
    """What OpenCode did not keep of mine, as paths into it."""
    if path == ".model" and isinstance(got, dict):
        return [] if mine == got.get("providerID", "") + "/" + got.get("model", "") else [path]
    if isinstance(mine, dict):
        if not isinstance(got, dict):
            return [path]
        return [p for k, v in mine.items() for p in (lost(v, got[k], f"{path}.{k}") if k in got else [f"{path}.{k}"])]
    if isinstance(mine, list):
        if not isinstance(got, list) or len(got) != len(mine):
            return [path + f": {len(mine)} items, kept {len(got) if isinstance(got, list) else got!r}"]
        return [p for i, (a, b) in enumerate(zip(mine, got, strict=True)) for p in lost(a, b, f"{path}[{i}]")]
    return [] if mine == got else [f"{path}: {mine!r} became {got!r}"]


@pytest.mark.parametrize("case", CASES)
def test_opencode_keeps_every_setting_imurd_writes(case, tmp_path):
    config = work.settings("Qwen4-35B", "http://127.0.0.1:8080", 32768, **CASES[case])
    assert lost(config, kept(tmp_path, config)) == []


def test_the_check_sees_what_opencode_drops(tmp_path):
    config = work.settings("Qwen4-35B", "http://127.0.0.1:8080", 32768, "dev")
    config["policies"] = config["experimental"]["policies"]
    config["tool_output"]["max_byts"] = 5
    # A rule with an unknown effect is dropped; an unknown action is kept as it is, so it is not checked here.
    config["permissions"].append(dict(action="shell", resource="ls", effect="alow"))
    n = len(config["permissions"])
    assert sorted(lost(config, kept(tmp_path, config))) == [
        f".permissions: {n} items, kept {n - 1}",
        ".policies",
        ".tool_output.max_byts",
    ]

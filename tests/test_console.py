"""The console start: the checklist, the profile it gives, the choice of a model and one project."""

import signal
from pathlib import Path

import pytest

import console
import core

HW = {"ram_gib": 32, "cores": 8, "threads": 16, "gpus": [], "cuda": None}
FLAGS = "--moe-cache-fit  ...\n--cache-disk PATH ..."


@pytest.fixture
def options(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "CFG", {"profiles": {}})
    monkeypatch.setattr(core, "PROFILES", {})
    monkeypatch.setattr(core, "save_settings", lambda: None)
    monkeypatch.setattr(console, "help_text", lambda exe: FLAGS)
    monkeypatch.setattr(console.provision, "is_moe", lambda m: True)
    monkeypatch.setattr(core, "drafter", lambda m: ("embedded", None))
    monkeypatch.setattr(core, "resident_size", lambda m: 20 * 2**30)
    monkeypatch.setattr(
        console.hardware, "profile", lambda hw, b, gib: ("PC", ["--fit", "on", "-c", "24576", "-ctk", "q8_0"])
    )
    # The best model of the catalog for this PC is already here: no hint above the checklist.
    best = {"file": "m.gguf", "gib": 20, "note": "n", "repo": "r/r"}
    monkeypatch.setattr(console.hardware, "recommend", lambda hw, b: ([], best))
    monkeypatch.setattr(console.provision, "local_model", lambda e: tmp_path / "m.gguf")
    return console.Options(HW, tmp_path / "llama-server", tmp_path / "m.gguf", "cuda")


def feed(monkeypatch, *answers):
    it = iter(answers)
    monkeypatch.setattr(console, "ask", lambda prompt: next(it))
    monkeypatch.setattr(console, "say", lambda text="": None)


def test_defaults_follow_the_model_and_pc(options):
    assert [k for k, _, _ in options.rows()] == ["moe", "mtp", "ngram", "q8", "disk", "web"]
    assert options.state == {
        "moe": True,
        "mtp": True,
        "ngram": True,
        "q8": True,
        "disk": False,
        "web": False,
        "ctx": 24576,
    }
    assert options.args() == [
        "--fit",
        "on",
        "-c",
        "24576",
        "-ctk",
        "q8_0",
        "-ctv",
        "q8_0",
        "-fa",
        "on",
        "--moe-cache-fit",
    ]


@pytest.mark.parametrize(
    "answers, has, lacks",
    [
        (["1", ""], [], ["--moe-cache-fit"]),
        (["4", ""], [], ["-ctk", "q8_0"]),
        (["5", ""], ["--cache-disk", "--cache-disk-min-tokens"], []),
        (["7", ""], ["32768"], ["24576"]),
        (["7", "7", ""], ["65536"], []),
    ],
    ids=["moe-off", "q8-off", "disk-on", "ctx-up", "ctx-up-twice"],
)
def test_checklist_changes_the_profile(monkeypatch, options, answers, has, lacks):
    feed(monkeypatch, *answers)
    assert console.checklist(options) is True
    args = options.args()
    assert all(a in args for a in has), args
    assert all(a not in args for a in lacks), args


@pytest.mark.parametrize("answer, result", [("q", False), ("8", "model"), ("x", None)])
def test_checklist_quit_and_model(monkeypatch, options, answer, result):
    feed(monkeypatch, answer, "")
    assert console.checklist(options) == (True if result is None else result)


def test_options_hidden_when_build_or_model_lacks_them(monkeypatch, options):
    monkeypatch.setattr(console.provision, "is_moe", lambda m: False)
    monkeypatch.setattr(core, "drafter", lambda m: None)
    monkeypatch.setattr(console, "help_text", lambda exe: "")
    plain = console.Options(HW, options.exe, options.model, "cuda")
    assert [k for k, _, _ in plain.rows()] == ["ngram", "q8", "web"]
    assert "--moe-cache-fit" not in plain.args() and "--cache-disk" not in plain.args()


def test_choices_are_kept_per_model(monkeypatch, options):
    options.state["moe"] = False
    options.save()
    assert core.PROFILES[console.PROFILE] == options.args()
    again = console.Options(HW, options.exe, options.model, "cuda")
    assert again.state["moe"] is False
    other = console.Options(HW, options.exe, options.model.with_name("other.gguf"), "cuda")
    assert other.state["moe"] is True


def screen(monkeypatch, tmp_path, here=(), missing=(), outdated=None):
    """The models screen with what shelf.offer would give: the disk models, the downloads; the first entry is best."""
    best = (missing or [{"file": "best.gguf", "gib": 8, "repo": "r/r"}])[0]
    monkeypatch.setattr(console.shelf, "offer", lambda hw, b: (best, None, list(here), outdated or {}, list(missing)))
    return best


def test_choose_model(monkeypatch, tmp_path):
    have = tmp_path / "have.gguf"
    have.write_bytes(b"GGUF")
    own = tmp_path / "own.gguf"
    own.write_bytes(b"GGUF")
    entries = [{"file": f"m{g}.gguf", "gib": g, "note": "n", "repo": "r/r"} for g in (8, 4)]
    best = screen(monkeypatch, tmp_path, [have], entries)
    lines = []
    for answer, expected in [("", best), ("1", have), ("2", best), ("3", entries[1]), ("4", None), (str(own), own)]:
        feed(monkeypatch, answer)
        monkeypatch.setattr(console, "say", lambda text="": lines.append(text))
        assert console.choose_model(HW, "cuda", None) == expected, answer
    assert any("★" in l and "m8" in l for l in lines) and any("↓" in l for l in lines)
    feed(monkeypatch, "")
    assert console.choose_model(HW, "cuda", have) is None


@pytest.mark.parametrize("answer, removed", [("д", True), ("", False), ("н", False)])
def test_delete_models_after_yes(monkeypatch, tmp_path, answer, removed):
    old = tmp_path / "Qwen3.8-35B-A3B-Q4_K_M.gguf"
    new = tmp_path / "Qwen4-35B-A3B-Q4_K_M.gguf"
    for f in (old, new):
        f.write_bytes(b"GGUF" * 256)
    screen(monkeypatch, tmp_path, [new, old], outdated={old: new})
    monkeypatch.setattr(core, "models", lambda: [f for f in (new, old) if f.exists()])
    monkeypatch.setattr(console.storage, "removable", lambda p: None)
    stopped = []
    lines = []
    feed(monkeypatch, "у 2", answer, "")
    monkeypatch.setattr(console, "say", lambda text="": lines.append(str(text)))
    assert console.choose_model(HW, "cuda", new, lambda: stopped.append(1)) is None
    assert old.exists() is not removed and new.exists()
    assert stopped == ([1] if removed else [])
    assert any("есть новее" in l and "Qwen4" in l for l in lines)


@pytest.mark.parametrize("answer", ["у 1", "у 9", "у"])
def test_delete_refuses_the_chosen_and_wrong_numbers(monkeypatch, tmp_path, answer):
    chosen = tmp_path / "a.gguf"
    chosen.write_bytes(b"GGUF")
    screen(monkeypatch, tmp_path, [chosen])
    monkeypatch.setattr(console.storage, "remove", lambda p: pytest.fail("removed"))
    feed(monkeypatch, answer, "")
    assert console.choose_model(HW, "cuda", chosen) is None
    assert chosen.exists()


def test_better_model_is_named_once(monkeypatch, options):
    assert options.better is None
    entry = {"file": "Big-Q4_K_M.gguf", "gib": 20, "note": "n", "repo": "r/r"}
    monkeypatch.setattr(console.hardware, "recommend", lambda hw, b: ([], entry))
    monkeypatch.setattr(console.provision, "local_model", lambda e: None)
    fresh = console.Options(HW, options.exe, options.model, "cuda")
    assert fresh.better is entry
    lines = []
    feed(monkeypatch, "q")
    monkeypatch.setattr(console, "say", lambda text="": lines.append(text))
    console.checklist(fresh)
    assert sum("Big" in l and "↓" in l for l in lines) == 1


@pytest.mark.parametrize(
    "name, column",
    [("gemma-4-E4B-it-Q4_0.gguf", "01.2025"), ("Qwen4-35B-A3B-Q4_K_M.gguf", "≤ 12.2026"), ("x.gguf", "")],
)
def test_knowledge_column(name, column):
    assert console.fresh(Path(name)) == column


@pytest.mark.parametrize("answer, applied", [("д", True), ("", False), ("n", False)])
def test_project_applies_only_after_yes(monkeypatch, tmp_path, answer, applied):
    source = tmp_path / "proj"
    source.mkdir()
    copy = tmp_path / "job" / "project"
    calls = []
    monkeypatch.setattr(console.companions, "missing", lambda: [])
    monkeypatch.setattr(console.work, "prepare", lambda *a, **k: copy)
    monkeypatch.setattr(console.work, "command", lambda interactive: ["opencode"])
    monkeypatch.setattr(console.work, "environment", lambda folder: {})
    monkeypatch.setattr(console.work, "changes", lambda folder: " index.html | 3 ++-")
    monkeypatch.setattr(console.work, "apply_patch", lambda root: calls.append(root) or (source, ""))
    monkeypatch.setattr(console.time, "sleep", lambda s: None)

    def run(args, cwd, env):
        # OpenCode runs while Ctrl+C is left to it.
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN
        assert cwd == copy

    monkeypatch.setattr(console.subprocess, "run", run)
    feed(monkeypatch, str(source), answer, "n")
    before = signal.getsignal(signal.SIGINT)
    assert console.project("model", 32768) is True
    assert signal.getsignal(signal.SIGINT) is before
    assert calls == ([copy.parent] if applied else [])


def test_project_quit(monkeypatch):
    feed(monkeypatch, "q")
    assert console.project("model", 32768) is False


def test_missing_folder_is_reported(monkeypatch, tmp_path):
    feed(monkeypatch, str(tmp_path / "nope"))
    assert console.project("model", 32768) is True
    assert not Path(tmp_path / "nope").exists()


def test_chat_list_puts_the_chosen_model_first(monkeypatch, options, tmp_path):
    other = tmp_path / "a" / "m.gguf"
    third = tmp_path / "b" / "m.gguf"
    monkeypatch.setattr(core, "models", lambda: [other, options.model, third])
    monkeypatch.setattr(console.router, "model_args", lambda path, args: args)
    monkeypatch.setattr(console.provision, "is_moe", lambda m: Path(m) == options.model)
    monkeypatch.setattr(console.hardware, "profile", lambda hw, b, gib: ("PC", ["--fit", "on", "-c", "16384"]))
    entries = console.chat_list(options, options.model)
    assert [p for _, p, _ in entries] == [options.model, other, third]
    names = [n for n, _, _ in entries]
    assert len(set(names)) == 3 and names[2].endswith("(3)"), names
    for name in names:
        name.encode("ascii")
    # The chosen model keeps the window of the checklist; another one the window this PC has room for with it.
    assert "24576" in entries[0][2] and "--moe-cache-fit" in entries[0][2]
    assert "16384" in entries[1][2] and "--moe-cache-fit" not in entries[1][2]


@pytest.mark.parametrize(
    "web, mode, rule",
    [(False, "assist", "deny"), (True, "assist", "ask"), (True, "dev", "deny"), (True, "read", "deny")],
)
def test_web_reading_only_when_allowed_and_asked(web, mode, rule):
    rules = console.work.settings("m", "http://x", 8192, mode, web=web)["permissions"]
    assert [r["effect"] for r in rules if r["action"] == "webfetch"] == [rule]
    assert [r["effect"] for r in rules if r["action"] == "websearch"] == ["deny"]


ROWS = [(k, k, "") for k in ("moe", "mtp", "ngram", "q8", "disk", "web")]


@pytest.mark.parametrize(
    "answer, on, ctx, result",
    [
        ("1 2 4", {"moe", "mtp", "q8"}, 32768, None),
        ("1,3, 6", {"moe", "ngram", "web"}, 32768, None),
        ("6", {"moe", "mtp", "ngram", "q8", "web"}, 32768, None),
        ("64K", {"moe", "mtp", "ngram", "q8"}, 65536, None),
        ("16к", {"moe", "mtp", "ngram", "q8"}, 16384, None),
        ("7", {"moe", "mtp", "ngram", "q8"}, 65536, None),
        ("8", {"moe", "mtp", "ngram", "q8"}, 32768, "model"),
        ("", {"moe", "mtp", "ngram", "q8"}, 32768, "start"),
        ("Q", {"moe", "mtp", "ngram", "q8"}, 32768, "quit"),
    ],
)
def test_pick(answer, on, ctx, result):
    state = {"moe": True, "mtp": True, "ngram": True, "q8": True, "disk": False, "web": False, "ctx": 32768}
    assert console.pick(answer, ROWS, state) == result
    assert {k for k, v in state.items() if v is True} == on and state["ctx"] == ctx


@pytest.mark.parametrize("answer", ["выбрал модель, проставил галочки", "1 9", "1 7", "2K", "999K"])
def test_pick_explains_a_wrong_answer(answer):
    state = {"moe": True, "mtp": True, "ngram": True, "q8": True, "disk": False, "web": False, "ctx": 32768}
    before = dict(state)
    message = console.pick(answer, ROWS, state)
    assert isinstance(message, str) and message not in ("start", "quit", "model")
    assert state == before


class FakeServer:
    def __init__(self):
        self.running, self.stops = False, 0

    def alive(self):
        return self.running

    def stop(self):
        self.running, self.stops = False, self.stops + 1


@pytest.mark.parametrize(
    "answers, key", [(["1"], "chat"), (["2"], "project"), (["x", "4"], "models"), (["5"], "options"), (["q"], None)]
)
def test_menu(monkeypatch, options, answers, key):
    session = type("S", (), {"model": options.model, "options": options, "status": lambda self: "-"})()
    feed(monkeypatch, *answers)
    assert console.menu(session) == key


@pytest.mark.parametrize("answers, stopped", [(["2", ""], 1), ([""], 0), (["64K", ""], 1)])
def test_options_restart_the_server_only_when_changed(monkeypatch, options, answers, stopped):
    session = console.Session.__new__(console.Session)
    session.options, session.server, session.model_id = options, FakeServer(), "m"
    session.server.running = True
    feed(monkeypatch, *answers)
    assert console.options_screen(session) is None
    assert session.server.stops == stopped


def test_disk_cache_folder_is_made(monkeypatch, options, tmp_path):
    monkeypatch.setattr(core, "HOME", tmp_path / "home")
    options.state["disk"] = True
    args = options.args()
    folder = Path(args[args.index("--cache-disk") + 1])
    assert folder.is_dir()

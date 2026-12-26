"""The console start: the checklist, the profile it gives, the choice of a model and one project."""

import signal
import types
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


def keys(monkeypatch, *pressed):
    """Keys for ui.choose, as if pressed: "down", "space", "enter", a letter."""
    it = iter(pressed)
    monkeypatch.setattr(console.ui, "interactive", lambda: False)
    monkeypatch.setattr(console.ui, "line_key", lambda: next(it))


@pytest.mark.parametrize(
    "pressed, has, lacks",
    [
        (["space", "enter"], [], ["--moe-cache-fit"]),
        (["down", "down", "down", "space", "enter"], [], ["-ctk", "q8_0"]),
        (["down", "down", "down", "down", "space", "q"], ["--cache-disk", "--cache-disk-min-tokens"], []),
        (["right", "enter"], ["32768"], ["24576"]),
        (["right", "right", "enter"], ["65536"], []),
        (["left", "enter"], ["16384"], ["24576"]),
    ],
    ids=["moe-off", "q8-off", "disk-on", "ctx-up", "ctx-up-twice", "ctx-down"],
)
def test_settings_change_the_profile(monkeypatch, options, pressed, has, lacks):
    keys(monkeypatch, *pressed)
    console.settings_screen(options)
    args = options.args()
    assert all(a in args for a in has), args
    assert all(a not in args for a in lacks), args


def test_choose_moves_and_wraps(monkeypatch):
    keys(monkeypatch, "up", "enter")
    assert console.ui.choose("t", ["a", "b", "c"], [], {"enter": "go"}) == ("go", 2)
    keys(monkeypatch, "down", "x", "d")
    assert console.ui.choose("t", ["a", "b"], [], {"d": "delete"}) == ("delete", 1)
    keys(monkeypatch, "esc")
    assert console.ui.choose("t", ["a"], [], {"q": "quit"}) == ("quit", 0)
    # Without a console a number chooses that row.
    keys(monkeypatch, 1)
    assert console.ui.choose("t", ["a", "b"], [], {"enter": "go"}) == ("go", 1)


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


class FakeServer:
    def __init__(self):
        self.running, self.stops = False, 0

    def alive(self):
        return self.running

    def stop(self):
        self.running, self.stops = False, self.stops + 1


def session_for(options, tmp_path, items):
    session = console.Session.__new__(console.Session)
    session.hw, session.exe, session.backend, session.prefs = HW, options.exe, "cuda", {}
    session.model, session.options, session.server, session.model_id = options.model, options, FakeServer(), None
    session.search = FakeServer()
    return session


def test_start_screen_lists_the_disk_first_and_marks_the_best(monkeypatch, options, tmp_path):
    old = tmp_path / "Qwen3.8-35B-A3B-Q4_K_M.gguf"
    best = {"file": "Best-Q4_K_M.gguf", "gib": 20, "note": "", "repo": "r/r"}
    monkeypatch.setattr(console.core, "model_size", lambda p: 2**30)
    monkeypatch.setattr(
        console.shelf, "offer", lambda hw, b: (best, None, [options.model, old], {old: options.model}, [best])
    )
    items, rows = console.model_rows(HW, "cuda", options.model)
    assert items == [options.model, old, best]
    text = [r.plain for r in rows]
    assert "выбрана" in text[0] and "устарела: есть" in text[1] and text[2].startswith("★") and "↓ 20" in text[2]


def test_models_to_download_fold_into_one_row_but_the_best(monkeypatch, options, tmp_path):
    best = {"file": "Best-Q4_K_M.gguf", "gib": 20, "note": "", "repo": "r/r"}
    other = {"file": "Other-Q4_K_M.gguf", "gib": 9, "note": "", "repo": "r/o"}
    monkeypatch.setattr(console.core, "model_size", lambda p: 2**30)
    monkeypatch.setattr(console.shelf, "offer", lambda hw, b: (best, None, [options.model], {}, [best, other]))
    items, rows = console.model_rows(HW, "cuda", options.model)
    assert items == [options.model, best, console.MORE] and "Скачать другую модель" in rows[-1].plain
    assert console.model_rows(HW, "cuda", options.model, only_downloads=True)[0] == [best, other]
    # The first start lists everything: there is no list to come back to.
    assert console.model_rows(HW, "cuda", None, fold=False)[0] == [options.model, best, other]


def test_a_newer_model_on_the_disk_takes_its_older_one_off_the_downloads(monkeypatch, tmp_path):
    disk = tmp_path / "Qwen4-35B-A3B-Q3_K.gguf"
    old = {"file": "Qwen3.6-35B-A3B-Q4_K_M.gguf", "gib": 19, "active_gib": 2, "repo": "r/q"}
    monkeypatch.setattr(console.shelf.core, "models", lambda: [disk])
    monkeypatch.setattr(console.shelf, "provision_local", lambda e: None)
    assert console.shelf.newer(Path(old["file"]), [disk]) == disk
    assert old not in console.shelf.offer(HW, "cuda", [old])[4]


@pytest.mark.parametrize("yes, removed", [(True, True), (False, False)])
def test_delete_after_yes(monkeypatch, options, tmp_path, yes, removed):
    other = tmp_path / "other.gguf"
    other.write_bytes(b"GGUF" * 256)
    session = session_for(options, tmp_path, [])
    session.server.running = True
    monkeypatch.setattr(console.storage, "removable", lambda p: None)
    monkeypatch.setattr(console.storage, "added", lambda p: False)
    monkeypatch.setattr(console.storage, "erasable", lambda p: [p])
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default=False: yes)
    note = console.remove(session, other)
    assert other.exists() is not removed
    # The router keeps its models open: it is stopped before a removal, and only then.
    assert session.server.stops == (1 if removed else 0)
    assert (note or "").startswith("Удалено") is removed


def test_a_refused_delete_leaves_the_model_running(monkeypatch, options, tmp_path):
    other = tmp_path / "other.gguf"
    other.write_bytes(b"GGUF" * 256)
    session = session_for(options, tmp_path, [])
    session.server.running = True

    def refuse(p):
        raise ValueError("Модель сохранена для проекта.")

    monkeypatch.setattr(console.storage, "removable", refuse)
    monkeypatch.setattr(console.storage, "erasable", lambda p: [p])
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default=False: True)
    assert console.remove(session, other).startswith("Не удалено") and other.exists()
    assert session.server.stops == 0


def test_old_files_of_the_window_do_not_block_a_delete(monkeypatch, tmp_path):
    """default.json and projects.json of the removed window with tabs named models; nothing can change them now."""
    model = tmp_path / "old.gguf"
    model.write_bytes(b"GGUF")
    (tmp_path / "default.json").write_text('{"model": "%s"}' % str(model).replace("\\", "\\\\"), encoding="utf8")
    (tmp_path / "projects.json").write_text(
        '{"C:/p": {"model": "%s"}}' % str(model).replace("\\", "\\\\"), encoding="utf8"
    )
    monkeypatch.setattr(console.storage.core, "ROOT", tmp_path)
    monkeypatch.setattr(console.work, "PREF", tmp_path / "projects.json")
    monkeypatch.setattr(console.storage.core, "models", lambda: [model])
    monkeypatch.setattr(console.storage.share, "owner", lambda p: None)
    monkeypatch.setattr(console.storage.psutil, "process_iter", lambda attrs: [])
    console.storage.removable(model)


def test_after_a_removal_the_cursor_stays_on_a_downloaded_model_nearby(tmp_path):
    a, b, c = tmp_path / "a.gguf", tmp_path / "b.gguf", tmp_path / "c.gguf"
    offer = {"file": "x.gguf", "gib": 1}
    # The removed row was 2: the list now has c there; a row to download is skipped for the next downloaded one.
    assert console.near([a, b, c, offer], 2) == 2
    assert console.near([a, b, offer, offer], 2) == 1
    assert console.near([a, offer, offer, c], 1) == 0


def test_delete_refuses_the_chosen_and_not_downloaded(monkeypatch, options, tmp_path):
    session = session_for(options, tmp_path, [])
    monkeypatch.setattr(console.storage, "remove", lambda p: pytest.fail("removed"))
    assert "нельзя" in console.remove(session, options.model)
    assert "удалять нечего" in console.remove(session, {"file": "x.gguf", "gib": 1})


def test_take_downloads_after_yes_and_switches(monkeypatch, options, tmp_path):
    session = session_for(options, tmp_path, [])
    got = tmp_path / "new.gguf"
    used = []
    monkeypatch.setattr(console.provision, "model", lambda entry, report: got)
    monkeypatch.setattr(session, "use", lambda m: used.append(m), raising=False)
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default=False: False)
    assert console.take(session, {"file": "new.gguf", "gib": 5}) is False and used == []
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default=False: True)
    assert console.take(session, {"file": "new.gguf", "gib": 5}) is True and used == [got]


@pytest.mark.parametrize(
    "pressed, called",
    [(["enter"], "code"), (["c"], "chat"), (["с"], "chat"), (["t"], "task"), (["q"], None), (["й"], None)],
)
def test_start_screen_keys(monkeypatch, options, tmp_path, pressed, called):
    session = session_for(options, tmp_path, [])
    monkeypatch.setattr(console, "model_rows", lambda hw, b, cur: ([options.model], ["m"]))
    monkeypatch.setattr(console, "take", lambda s, item: True)
    calls = []
    monkeypatch.setattr(console, "code", lambda s: calls.append("code"))
    monkeypatch.setattr(console, "chat", lambda s: calls.append("chat"))
    monkeypatch.setattr(console, "run_task", lambda s: calls.append("task"))
    keys(monkeypatch, *pressed, "q")
    console.start_screen(session)
    assert calls == ([called] if called else [])


@pytest.mark.parametrize("pressed, stopped", [(["space", "enter"], 1), (["enter"], 0), (["right", "enter"], 1)])
def test_settings_restart_the_server_only_when_changed(monkeypatch, options, tmp_path, pressed, stopped):
    session = session_for(options, tmp_path, [])
    session.server.running, session.model_id = True, "m"
    monkeypatch.setattr(console, "model_rows", lambda hw, b, cur: ([options.model], ["m"]))
    keys(monkeypatch, "s", *pressed, "q")
    console.start_screen(session)
    assert session.server.stops == stopped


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
    monkeypatch.setattr(console.work, "command", lambda interactive, session=None: ["opencode"])
    monkeypatch.setattr(console.work, "environment", lambda folder: {})
    monkeypatch.setattr(console.work, "changes", lambda folder: " index.html | 3 ++-")
    monkeypatch.setattr(console.work, "apply_patch", lambda root: calls.append(root) or (source, ""))
    monkeypatch.setattr(console.time, "sleep", lambda s: None)

    def run(args, cwd, env):
        # OpenCode runs while Ctrl+C is left to it.
        assert signal.getsignal(signal.SIGINT) is signal.SIG_IGN
        assert cwd == copy

    monkeypatch.setattr(console.subprocess, "run", run)
    feed(monkeypatch, answer, "n")
    before = signal.getsignal(signal.SIGINT)
    console.project("model", 32768, False, source)
    assert signal.getsignal(signal.SIGINT) is before
    assert calls == ([copy.parent] if applied else [])


@pytest.mark.parametrize(
    "typed, where, yes",
    [("тест", "home", True), ("my site", "home", True), ("abs", "abs", True), ("тест", "home", False)],
)
def test_code_creates_a_missing_folder_after_yes(monkeypatch, options, tmp_path, typed, where, yes):
    home = tmp_path / "projects"
    folder = home / typed if where == "home" else tmp_path / "new" / typed
    answer = typed if where == "home" else str(folder)
    session = session_for(options, tmp_path, [])
    session.ctx = 32768
    monkeypatch.setattr(console.starters, "home", lambda: home)
    monkeypatch.setattr(console.companions, "missing", lambda: [])
    monkeypatch.setattr(console.ui, "ask", lambda prompt, default="": answer)
    asked = []
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default=False: asked.append(prompt) or yes)
    monkeypatch.setattr(session, "ready", lambda: None, raising=False)
    opened = []
    monkeypatch.setattr(console, "project", lambda model, ctx, web, source, conversation=None: opened.append(source))
    monkeypatch.chdir(tmp_path)
    assert console.code(session) is None
    assert len(asked) == 1 and str(folder) in asked[0]
    assert folder.is_dir() is yes
    assert opened == ([folder] if yes else [])
    assert session.prefs.get("folder") == (str(folder) if yes else None)
    # Never a folder under the current one.
    assert not (tmp_path / typed).exists()


@pytest.mark.parametrize("typed, said", [("file.txt", "файл"), ("a?b", "символов"), ('a"b', "символов")])
def test_code_refuses_a_file_and_bad_names(monkeypatch, options, tmp_path, typed, said):
    home = tmp_path / "projects"
    home.mkdir()
    (home / "file.txt").write_bytes(b"x")
    session = session_for(options, tmp_path, [])
    monkeypatch.setattr(console.starters, "home", lambda: home)
    monkeypatch.setattr(console.ui, "ask", lambda prompt, default="": typed)
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default=False: pytest.fail("asked"))
    monkeypatch.setattr(session, "ready", lambda: pytest.fail("started"), raising=False)
    assert said in console.code(session)
    assert sorted(p.name for p in home.iterdir()) == ["file.txt"]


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
    config = console.work.settings("m", "http://x", 8192, mode, web=web)
    rules = config["permissions"]
    assert [r["effect"] for r in rules if r["action"] == "webfetch"] == [rule]
    assert [r["effect"] for r in rules if r["action"] == "websearch"] == [rule]
    assert config["websearch"] == ({"provider": "exa"} if rule == "ask" else False)
    # OpenCode 2 drops a top-level "policies": only the local provider, under experimental.
    assert "policies" not in config
    assert config["experimental"]["policies"][0] == {"action": "provider.use", "resource": "*", "effect": "deny"}


def test_disk_cache_folder_is_made(monkeypatch, options, tmp_path):
    monkeypatch.setattr(core, "HOME", tmp_path / "home")
    options.state["disk"] = True
    args = options.args()
    folder = Path(args[args.index("--cache-disk") + 1])
    assert folder.is_dir()


def test_launch_folder_only_for_a_project(monkeypatch, tmp_path):
    project = tmp_path / "site"
    project.mkdir()
    for value, expected in [
        (str(project), project.resolve()),
        ("", None),
        (str(tmp_path / "missing"), None),
        (str(console.core.ROOT), None),
        (str(Path.home()), None),
        (str(Path(project.anchor)), None),
    ]:
        monkeypatch.setenv("IMURD_CWD", value)
        assert console.launch_folder() == expected, value


def test_code_uses_the_launch_folder_without_asking(monkeypatch, options, tmp_path):
    session = session_for(options, tmp_path, [])
    session.ctx = 32768
    monkeypatch.setenv("IMURD_CWD", str(tmp_path))
    monkeypatch.setattr(console.ui, "ask", lambda *a, **k: pytest.fail("asked"))
    monkeypatch.setattr(session, "ready", lambda: None, raising=False)
    # Without OpenCode (CI) the test installed it, racing other tests for the companions folder.
    monkeypatch.setattr(console.companions, "missing", lambda: [])
    monkeypatch.setattr(console.companions, "activate", lambda: None)
    got = []
    monkeypatch.setattr(console, "project", lambda model, ctx, web, source, conversation=None: got.append(source))
    assert console.code(session) is None and got == [tmp_path.resolve()]


@pytest.mark.parametrize("listed, yes, added", [(False, True, True), (False, False, False), (True, True, False)])
def test_command_is_offered_once(monkeypatch, listed, yes, added):
    monkeypatch.setattr(console.os, "name", "nt")
    monkeypatch.delenv("IMURD_CWD", raising=False)
    monkeypatch.setattr(console.userpath, "listed", lambda: listed)
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default=False: yes)
    calls = []
    monkeypatch.setattr(console.userpath, "add", lambda: calls.append(1))
    monkeypatch.setattr(console, "say", lambda text="": None)
    prefs = {}
    console.offer_command(prefs)
    console.offer_command(prefs)
    assert calls == ([1] if added else []) and prefs["command_asked"] is True


@pytest.mark.parametrize(
    "used, cut, style, advice",
    [
        (8000, False, "dim", False),
        (21000, False, "yellow", False),
        (27000, False, "bold red", True),
        (9000, True, "bold red", True),
    ],
)
def test_context_note(used, cut, style, advice):
    text, got, words = console.context_note({"name": "m", "used": used, "ctx": 32768, "cut": cut})
    assert text.startswith("контекст ") and "из 32K" in text and got == style and bool(words) is advice


def test_research_never_overwrites(tmp_path):
    first = tmp_path / "research.md"
    assert console.free_name(first) == first
    first.write_text("old", encoding="utf8")
    (tmp_path / "research-2.md").write_text("old", encoding="utf8")
    assert console.free_name(first) == tmp_path / "research-3.md"


@pytest.mark.parametrize("web, agree", [(True, None), (False, True), (False, False)])
def test_research_asks_for_the_web_and_saves_after_a_yes(monkeypatch, options, tmp_path, web, agree):
    options.state["web"] = web
    session = types.SimpleNamespace(options=options, prefs={}, ready=lambda: None, model_id="m", ctx=32768)
    monkeypatch.setattr(options, "save", lambda: None)
    answers = iter([agree] if not web else [])
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default: next(answers, True))
    monkeypatch.setattr(console.ui, "ask", lambda prompt, default: " вопрос? ")
    monkeypatch.setattr(console, "project_folder", lambda s: (tmp_path, None))
    got = []
    text = "# вопрос?\n\nОтвет.\n"
    monkeypatch.setattr(console.research_pipeline, "run", lambda q, ask, ctx, update: got.append(q) or text)
    shown = []
    monkeypatch.setattr(console.ui.console, "print", lambda *a, **k: shown.append(a))
    note = console.research(session)
    if web or agree:
        assert got == ["вопрос?"] and options.state["web"]
        assert (tmp_path / "research.md").read_text(encoding="utf8") == text and "research.md" in note
        # The question is on the screen once, as typed: the report there has no heading.
        assert [a[0].markup for a in shown if isinstance(a[0], console.Markdown)] == ["Ответ.\n"]
    else:
        assert got == [] and not options.state["web"]


@pytest.mark.parametrize("agree, action, got", [(True, None, "best"), (False, "take", "small"), (False, "quit", None)])
def test_first_model_offers_the_list_after_a_no(monkeypatch, agree, action, got):
    best = {"file": "best.gguf", "gib": 36.0}
    small = {"file": "small.gguf", "gib": 4.0}
    monkeypatch.setattr(console.hardware, "recommend", lambda hw, b: ([], best))
    monkeypatch.setattr(console.provision, "local_model", lambda e: None)
    monkeypatch.setattr(console.core, "models", lambda: [])
    monkeypatch.setattr(console.ui, "confirm", lambda prompt, default: agree)
    monkeypatch.setattr(console, "model_rows", lambda hw, b, current, fold=True: ([best, small], ["best", "small"]))
    monkeypatch.setattr(console.ui, "choose", lambda title, rows, keys, actions: (action, 1))
    monkeypatch.setattr(console.provision, "model", lambda e, update: Path(e["file"]).stem)
    assert console.first_model({}, "cpu") == got


@pytest.mark.parametrize(
    "typed, action", [("й", "quit"), ("с", "chat"), ("ы", "settings"), ("К", "research"), ("q", "quit")]
)
def test_russian_layout_keys(typed, action):
    keys = iter([typed])
    got = console.ui.choose("t", ["a", "b"], [], console.ACTIONS, key=lambda: next(keys))
    assert got == (action, 0)


def effect(config, action, resource):
    """OpenCode's answer for an action: the last matching rule, * matching anything."""
    import fnmatch

    hits = [
        r["effect"] for r in config["permissions"] if r["action"] == action and fnmatch.fnmatch(resource, r["resource"])
    ]
    return hits[-1]


@pytest.mark.parametrize(
    "action, resource, answer",
    [
        ("edit", "src/app.py", "allow"),
        ("edit", "AGENTS.md", "deny"),
        ("edit", "opencode.json", "deny"),
        ("shell", "git status", "allow"),
        ("shell", "git status > C:/Users/me/.bashrc", "ask"),
        ("shell", "pytest", "ask"),
        ("shell", "rm -rf build", "ask"),
        ("external_directory", "C:/Users/me", "deny"),
    ],
)
def test_assist_edits_freely_and_asks_before_commands(action, resource, answer):
    config = console.work.settings("m", "http://x", 32768, "assist")
    assert effect(config, action, resource) == answer


def test_the_start_screen_says_which_copy_of_imurd_runs(monkeypatch, options, tmp_path):
    session = session_for(options, tmp_path, [])
    monkeypatch.setattr(console, "model_rows", lambda hw, b, cur: ([options.model], ["m"]))
    monkeypatch.setattr(core, "commit", lambda root=None: "3fc3ebe")
    titles = []
    monkeypatch.setattr(console.ui, "choose", lambda title, *a, **k: (titles.append(title.plain), ("quit", 0))[1])
    console.start_screen(session)
    assert titles[0].startswith(f"{core.NAME} {core.VERSION} · 3fc3ebe · {core.ROOT}")


@pytest.mark.parametrize("layout", ["loose", "packed", "detached", "archive"])
def test_the_commit_of_a_folder(tmp_path, layout):
    sha = "3fc3ebe1234567890abcdef1234567890abcdef"
    git = tmp_path / ".git"
    if layout != "archive":
        (git / "refs" / "heads").mkdir(parents=True)
        (git / "HEAD").write_text(sha + "\n" if layout == "detached" else "ref: refs/heads/main\n")
    if layout == "loose":
        (git / "refs" / "heads" / "main").write_text(sha + "\n")
    if layout == "packed":
        (git / "packed-refs").write_text("# pack-refs with: peeled\n" + sha + " refs/heads/main\n")
    assert core.commit(tmp_path) == ("" if layout == "archive" else "3fc3ebe")

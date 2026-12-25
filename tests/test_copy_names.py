"""The copy of a project is named as its folder, and its OpenCode data is kept by imurd, one folder a project."""

import os
from pathlib import Path

import pytest

import work


@pytest.mark.parametrize(
    "source, name",
    [
        ("C:/code/my-app", "my-app"),
        ("C:/code/project", "project"),
        ("C:/code/preview", "project"),
        ("C:/code/.hidden", "project"),
        ("C:/code/notes.txt", "project"),
        # A drive root has no name on Windows; on Linux "C:" is an ordinary folder name.
        pytest.param("C:/", "project", marks=pytest.mark.skipif(os.name != "nt", reason="Windows drive")),
    ],
)
def test_copy_is_named_as_the_project(source, name):
    assert work.copy_name(source) == name


def test_copy_folder_of_old_and_new_runs(tmp_path):
    old = tmp_path / "old"
    (old / "project").mkdir(parents=True)
    assert work.copy_folder(old) == old / "project"
    new = tmp_path / "new"
    (new / "my-app").mkdir(parents=True)
    (new / "source.txt").write_text("C:/code/my-app", encoding="utf8")
    assert work.copy_folder(new) == new / "my-app"


def test_one_history_a_project(monkeypatch, tmp_path):
    monkeypatch.setenv("IMURD_HOME", str(tmp_path / "home"))
    runs = []
    for n, source in enumerate(["C:/code/my-app", "c:/CODE/my-app", "C:/other/my-app"]):
        run = tmp_path / str(n)
        run.mkdir()
        (run / "source.txt").write_text(source, encoding="utf8")
        runs.append(work.history(run))
    # Two runs of one folder share it; another folder of the same name has its own.
    assert runs[0] == runs[1] != runs[2]
    assert runs[0].parent == tmp_path / "home" / "history" and runs[0].name.startswith("my-app-")
    assert work.project_id("C:/code/my-app") == work.project_id("c:/code/MY-APP")
    assert work.history(tmp_path / "missing") is None


def test_opencode_data_stays_out_of_the_persons_store(monkeypatch, tmp_path):
    monkeypatch.setenv("IMURD_HOME", str(tmp_path / "home"))
    run = tmp_path / "run"
    (run / "my-app").mkdir(parents=True)
    (run / "source.txt").write_text("C:/code/my-app", encoding="utf8")
    env = work.environment(run / "my-app")
    assert Path(env["XDG_DATA_HOME"]) == work.history(run) and Path(env["XDG_DATA_HOME"]).is_dir()
    assert env["XDG_STATE_HOME"] == env["XDG_DATA_HOME"]


def test_model_shows_its_name_and_window():
    provider = work.settings("Qwen4 35B A3B", "http://x", 32768, "assist")["providers"]["localllm"]
    assert provider["name"] == "imurd"
    assert provider["models"]["Qwen4 35B A3B"]["name"] == "Qwen4 35B A3B · 32K"


def test_opencode_gets_the_notes_of_imurd(tmp_path, monkeypatch):
    monkeypatch.setenv("IMURD_HOME", str(tmp_path / "home"))
    folder = tmp_path / "jobs" / "1" / "my-app"
    folder.mkdir(parents=True)
    env = work.environment(folder)
    notes = Path(env["XDG_CONFIG_HOME"]) / "opencode" / "AGENTS.md"
    text = notes.read_text(encoding="utf8")
    assert "language the person writes in" in text and "temporary folder" in text
    assert str(tmp_path / "home" / "logs") in text and not notes.is_relative_to(folder)

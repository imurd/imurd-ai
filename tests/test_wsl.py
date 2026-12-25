"""Linux in WSL: Windows programs on its PATH are never taken for the Linux ones."""

import companions


def test_the_folders_of_windows_drives_leave_the_path():
    path = ":".join(
        ["/usr/local/bin", "/mnt/c/Users/me/AppData/Roaming/npm", "/usr/bin", "/mnt/d/tools", "/mnt/data/bin"]
    )
    assert companions.without_windows(path) == "/usr/local/bin:/usr/bin:/mnt/data/bin"


def test_only_in_wsl(monkeypatch):
    monkeypatch.setattr(companions, "wsl", lambda: True)
    monkeypatch.setenv("PATH", "/usr/bin:/mnt/c/Windows")
    monkeypatch.setattr(companions, "NAMES", [])
    companions.activate()
    assert companions.os.environ["PATH"] == "/usr/bin"
    monkeypatch.setattr(companions, "wsl", lambda: False)
    monkeypatch.setenv("PATH", "/usr/bin:/mnt/c/Windows")
    companions.activate()
    assert companions.os.environ["PATH"] == "/usr/bin:/mnt/c/Windows"

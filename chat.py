"""Browser chat without the terminal interface: starts llama-server with the saved model and profile and opens
its built-in web chat. Closing this window stops the model. Started by chat.bat and the desktop shortcut."""

from i18n import tr
import json
import sys
import time
import webbrowser
from pathlib import Path
import core
import storage


def selection():
    prefs = json.loads(core.STATE.read_text(encoding="utf8")) if core.STATE.exists() else {}
    prefs = storage.startup(prefs)
    exe = Path(prefs["exe"]) if prefs.get("exe") else next(iter(core.servers()), None)
    model = Path(prefs["model"]) if prefs.get("model") else next(iter(core.models()), None)
    profile = prefs.get("profile") if prefs.get("profile") in core.PROFILES else "Auto 8K"
    if not exe or not exe.is_file() or not model or not model.is_file():
        raise SystemExit(
            tr(
                "Модель или сборка llama.cpp не настроены. Запустите start.bat (в Linux ./start.sh) и нажмите «Скачать и настроить» на вкладке «Модель»."
            )
        )
    return exe, model, profile


def main(argv):
    core.init()
    browser = "--no-browser" not in argv
    if core.ready():
        print(tr("Сервер уже работает ·"), core.URL)
        if browser:
            webbrowser.open(core.URL)
        return
    if core.owner():
        raise SystemExit(
            tr("Порт {port} занят другой программой. Закройте её или смените порт в settings.json.", port=core.PORT)
        )
    exe, model, profile = selection()
    print(tr("{name} · загружаю {name2} · {profile}", name=core.NAME, name2=model.name, profile=profile))
    server = core.Server()
    server.start((exe, model, profile))
    try:
        while not core.ready():
            if not server.alive():
                raise SystemExit(tr("Сервер не запустился. Журнал: ") + str(server.log))
            time.sleep(1)
        print(tr("Чат открыт в браузере ·"), core.URL)
        print(tr("Закройте это окно или нажмите Ctrl+C, чтобы выключить модель."))
        if browser:
            webbrowser.open(core.URL)
        if "--once" in argv:
            return
        while server.alive():
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()


if __name__ == "__main__":
    main(sys.argv[1:])

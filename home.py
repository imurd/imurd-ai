"""The first screen: three actions instead of five tabs. Prepare picks a build and a model for this computer and
installs the tools; Ask opens the chat of llama-server in the browser; Make a project builds a page from one
sentence. The tabs stay for experienced users behind one button, or from the start with settings.json "advanced"."""

import asyncio
import webbrowser
from pathlib import Path

from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Checkbox, Static, TabbedContent, Tabs, TextArea

import companions
import core
import hardware
import i18n
import starters
from i18n import tr

# The starter of an own page: a blank index.html that already loads, the task follows the sentence of the person.
OWN_PAGE = len(starters.STARTERS) - 1
KEYS = ("homeprepare", "homeask", "homemake", "homeadvanced")


def view():
    with Vertical(id="home"):
        yield Static(id="homestatus", markup=False)
        yield Static(tr("1   Подготовка"), classes="heading")
        yield Static(
            tr(
                "Один раз: программа подберёт и скачает модель под этот компьютер и поставит инструменты для заданий. Нужен интернет."
            ),
            classes="dim",
        )
        yield Button(tr("Подготовить"), id="homeprepare", variant="success")
        yield Static(tr("2   Спросить"), classes="heading")
        yield Static(tr("Чат с моделью откроется в браузере. Работает без интернета."), classes="dim")
        yield Button(tr("Спросить"), id="homeask", variant="success")
        yield Static(tr("3   Сделать проект"), classes="heading")
        yield TextArea(id="homejob")
        yield Checkbox(
            tr("Разрешаю программе запускать и проверять код, который напишет модель"),
            value=bool(core.CFG.get("home_consent", False)),
            id="homeconsent",
        )
        with Horizontal():
            yield Button(tr("Сделать проект"), id="homemake", variant="success")
            yield Button(tr("Для опытных"), id="homeadvanced")


class Home:
    def home_init(self):
        self.w("homejob").border_title = tr("Опишите страницу или игру, например: часы с будильником")
        if not core.CFG.get("advanced", False):
            self.query_one(TabbedContent).query_one(Tabs).display = False
        self.home_tick()
        self.set_interval(3, self.home_tick)

    def home_ready(self):
        """What is missing for each action: a model with a build, the tools for code."""
        return bool(core.models()) and bool(core.servers()), not companions.missing()

    def home_tick(self):
        if not self.is_running:
            return
        model, tools = self.home_ready()
        if not model:
            text = tr("Начните с кнопки «Подготовить».")
        elif not tools:
            text = tr(
                "Модель готова, можно спрашивать. Для проектов нажмите «Подготовить» ещё раз: поставятся Git и OpenCode."
            )
        else:
            text = tr("Всё готово: спрашивайте или опишите проект.")
        self.w("homestatus").update(text)
        self.w("homeprepare").variant = "default" if model and tools else "success"

    async def home_action(self, key):
        if key == "homeadvanced":
            tabs = self.query_one(TabbedContent)
            tabs.query_one(Tabs).display = True
            # The pressed button keeps the focus, and a focused widget pulls its tab back to the front.
            self.set_focus(None)
            tabs.active = "agent"
            self.note(tr("Вкладки открыты. Главный экран остаётся первой вкладкой."))
            return
        model, tools = self.home_ready()
        if key == "homeprepare":
            if not model:
                if self.hw is None:
                    self.hw = await asyncio.to_thread(hardware.detect)
                    self.fill_wizard()
                await self.wizard_action("setup")
            if not companions.missing():
                self.note(tr("Всё готово: спрашивайте или опишите проект."))
            else:
                await self.install_tools()
            self.home_tick()
            return
        if not model:
            raise ValueError(tr("Сначала нажмите «Подготовить»."))
        if key == "homeask":
            exe, path, _ = self.selection()
            if not exe.is_file() or not path.is_file():
                raise ValueError(tr("Сначала нажмите «Подготовить»."))
            if not self.s.alive():
                self.note(tr("Модель загружается · ожидаю API"))
                self.launch(self.selection())
                core.save(core.STATE, self.prefs())
            await self.wait_ready()
            webbrowser.open(core.URL)
            self.note(tr("Чат открыт в браузере · ") + core.URL)
            return
        if key == "homemake":
            text = self.w("homejob").text.strip()
            if not text:
                raise ValueError(tr("Опишите, что сделать"))
            if not tools:
                raise ValueError(tr("Нажмите «Подготовить»: для проектов нужны Git и OpenCode."))
            if not self.w("homeconsent").value:
                raise ValueError(tr("Отметьте разрешение: модель пишет код, и программа проверяет его, запуская."))
            if not core.CFG.get("home_consent"):
                core.CFG["home_consent"] = True
                core.save_settings()
            folder, _ = await asyncio.to_thread(starters.create, OWN_PAGE, None, i18n.LANG)
            self.w("src").value = str(Path(folder))
            self.w("jobtext").load_text(tr("Сделай из этой страницы: ") + text)
            self.w("access").value = "dev"
            self.w("checks").value = "project"
            self.w("localok").value = True
            await self.run_flow()
            self.w("homejob").load_text("")
            self.note(
                tr(
                    "Проект создаётся в {folder}. Ход работы — в строке сверху, подробности на вкладке «Задача» (кнопка «Для опытных»).",
                    folder=folder,
                )
            )

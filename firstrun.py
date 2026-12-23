"""First-run setup: llama.cpp build, a model that fits this machine and a matching profile."""

from i18n import tr
import asyncio
import json
import re
from datetime import datetime
from pathlib import Path
from textual.widgets import Static, Select, Button, Collapsible, Input, Checkbox
from textual.containers import Horizontal
import core
import updates
import hardware
import companions
import system
import hub


def view():
    with Collapsible(title=tr("Подбор под этот компьютер · сборка, модель и профиль"), id="wizard"):
        yield Static(tr("Определяю оборудование…"), id="wizinfo", markup=False)
        yield Select([], id="catalog", prompt=tr("Модель из каталога"))
        with Horizontal():
            yield Button(tr("Скачать и настроить"), id="setup", variant="success")
            yield Button(tr("Профиль под этот ПК"), id="tuneprofile")
        yield Static(
            tr(
                "«Скачать и настроить» при необходимости ставит сборку llama.cpp, скачивает модель с проверкой SHA-256 и создаёт профиль. "
                "«Профиль под этот ПК» подбирает окно контекста и кеш для модели, выбранной ниже. F8 прерывает загрузку."
            ),
            classes="dim",
        )
        advanced = core.CFG.get("advanced", False)
        title = tr("Другие модели… · поиск на Hugging Face и свой файл GGUF") if advanced else tr("Свой файл GGUF…")
        with Collapsible(title=title, id="moremodels"):
            # Search on Hugging Face is for experienced users: the catalog above already picks a model for this PC.
            if advanced:
                with Horizontal():
                    yield Input(placeholder=tr("Название, например qwen coder или gemma"), id="hubquery")
                    yield Button(tr("Найти"), id="hubsearch")
                yield Checkbox(
                    tr("Только проверенные авторы (ggml-org, unsloth, bartowski, lmstudio-community и др.)"),
                    value=True,
                    id="hubtrusted",
                )
                yield Select([], id="hubrepo", prompt=tr("Найденные модели"))
                yield Select([], id="hubfile", prompt=tr("Файл модели (квант)"))
                yield Static("", id="hubinfo", markup=False)
                yield Button(tr("Скачать выбранную и настроить"), id="hubget", variant="success")
            with Horizontal():
                yield Input(placeholder=tr("Путь к своему файлу .gguf"), id="ggufpath")
                yield Button(tr("Добавить файл"), id="addgguf")
            yield Static(
                tr(
                    "Скачиваются только модели, которым не нужен вход на Hugging Face. Свой файл остаётся на месте, программа его не копирует."
                ),
                classes="dim",
            )
        yield Static(id="wiztools", markup=False)
        yield Button(tr("Установить Git и OpenCode"), id="installtools")


class Wizard:
    def target_backend(self):
        value = self.w("backend").value
        return hardware.choose(self.hw)[0] if value == "auto" or not isinstance(value, str) else value

    def fill_wizard(self):
        if self.hw is None:
            return
        backend = self.target_backend()
        rated, best = hardware.recommend(self.hw, backend)
        local = {p.name for p in core.models()}
        options = []
        for i, (e, fits, fast, why) in enumerate(rated):
            mark = "✓" if e["file"] in local else "+" if fits and fast else "~" if fits else "×"
            options.append(
                (
                    tr(
                        "{mark} {file} · {gib:.1f} ГиБ · {why} · {note}",
                        mark=mark,
                        file=e["file"],
                        gib=e["gib"],
                        why=why,
                        note=e["note"],
                    ),
                    str(i),
                )
            )
        box = self.w("catalog")
        box.set_options(options)
        box.value = str(hardware.CATALOG.index(best))
        self.wizard_text = tr(
            "{hardware}\nСборка · {v} · рекомендуется {file}\n"
            "✓ уже скачана   + подходит   ~ поместится, но медленно   × не поместится",
            hardware=hardware.describe(self.hw),
            v=hardware.BACKENDS[backend],
            file=best["file"],
        )
        self.wizard_suits()
        if not core.models():
            self.w("wizard").collapsed = False

    def tools_text(self):
        able, size, hand = companions.offer()
        text = (
            tr("Для заданий с кодом не хватает: ")
            + ", ".join(companions.NAMES[n] for n in companions.missing())
            + tr(". Чат работает и без них.")
        )
        if able:
            text += (
                tr(
                    " Программа скачает официальные архивы ({size} МиБ), сверит SHA-256 и положит в свою папку, Windows не меняется.",
                    size=size,
                )
                if system.WINDOWS
                else tr(" Программа скачает OpenCode ({size} МиБ), сверит SHA-256 и положит в свою папку.", size=size)
            )
        return text + "".join(" " + h + "." for h in hand)

    async def install_tools(self):
        def report(text):
            if self.abort.is_set():
                raise InterruptedError(tr("Загрузка отменена"))
            self.call_from_thread(self.note, text)

        done = await asyncio.to_thread(companions.install, report)
        self.note(
            tr("Установлено: ") + ", ".join(companions.NAMES[n] for n in done) + tr(". Можно давать задания.")
            if done
            else tr("Git и OpenCode уже есть.")
        )

    def wizard_suits(self):
        """Under the hardware summary: what the model chosen in the catalog can and cannot be given."""
        value = self.w("catalog").value
        suits = hardware.suits(hardware.CATALOG[int(value)]["file"]) if isinstance(value, str) else None
        self.w("wizinfo").update(
            self.wizard_text
            + (tr("\nПодходит: {suits}\nНе стоит: {suits2}", suits=suits[0], suits2=suits[1]) if suits else "")
        )

    def local_model(self, entry):
        folder = "models--" + entry["repo"].replace("/", "--")
        # The file may sit in a folder of the repository (Q4_K_M/…gguf): compare the end of the path, not the name.
        found = next(
            (p for p in core.models() if p.as_posix().endswith("/" + entry["file"]) and folder in p.parts), None
        )
        # A split model with a part missing, or a projector not there yet, is fetched again: done files are only checked.
        if found and (not core.complete(found) or (entry.get("mmproj") and core.projector(found) is None)):
            return None
        return found

    async def wizard_action(self, key):
        if self.hw is None:
            self.hw = await asyncio.to_thread(hardware.detect)
        if self.interactive is not None:
            raise ValueError(tr("Сначала закройте окно OpenCode."))

        def report(text):
            if self.abort.is_set():
                raise InterruptedError(tr("Загрузка отменена"))
            self.call_from_thread(self.note, text)

        if key == "tuneprofile":
            exe, model, _ = self.selection()
            backend = hardware.build_backend(exe.parent) or self.target_backend()
            name, args = hardware.profile(self.hw, backend, core.resident_size(model) / hardware.GIB)
            self.commit_profile(name, args)
            self.note(
                tr(
                    "Профиль «{name}» · {v} · примените через «Запустить» или «Перезапустить»",
                    name=name,
                    v=" ".join(args),
                )
            )
            return
        await self.setup_entry(hardware.CATALOG[int(self.val("catalog"))], report)

    def build_folder(self):
        current = self.w("exe").value
        return Path(current).parent if isinstance(current, str) and Path(current).is_file() else None

    async def setup_entry(self, entry, report):
        """Build if needed, the model of entry (catalog or Hugging Face), a profile for it and a speed measurement."""
        current = self.w("exe").value
        exe = Path(current) if isinstance(current, str) else None
        if exe is None or hardware.build_backend(exe.parent) is None:
            backend = self.target_backend()
            self.note(tr("Ищу сборку llama.cpp · ") + hardware.BACKENDS[backend])
            offer = await asyncio.to_thread(updates.engine_meta, backend)
            exe = await asyncio.to_thread(updates.engine, core.ROOT / "versions", report, offer)
        model = self.local_model(entry)
        if model is None:
            self.note(tr("Скачиваю ") + entry["file"])
            model = await asyncio.to_thread(
                updates.fetch_model, core.ROOT / "models", entry["repo"], entry["file"], report
            )
            parts = entry.get("parts") or []
            # A part kept once for all files of the repository is saved under the name llama.cpp looks for.
            saved = entry.get("saved") or parts
            for extra, name in [
                *zip(parts[1:], saved[1:], strict=False),
                *([(entry["mmproj"], None)] if entry.get("mmproj") else []),
            ]:
                self.note(tr("Скачиваю ") + extra)
                got = await asyncio.to_thread(
                    updates.fetch_model,
                    core.ROOT / "models",
                    entry["repo"],
                    extra,
                    report,
                    *([name] if name and name != extra else []),
                )
                # Parts and the projector must lie beside the model: a newer revision of the repository would split them.
                if core.snapshot(got) != core.snapshot(model):
                    raise ValueError(tr("Репозиторий обновился во время загрузки. Запустите скачивание ещё раз."))
        backend = hardware.build_backend(exe.parent) or "cpu"
        name, args = hardware.profile(self.hw, backend, core.resident_size(model) / hardware.GIB)
        self.commit_profile(name, args)
        prefs = dict(exe=str(exe), model=str(model), profile=name)
        core.save(core.STATE, prefs)
        self.scan(prefs)
        self.fill_wizard()
        self.note(tr("Готово · {name} · {name2} · проверяю скорость на этом ПК…", name=model.name, name2=name))
        await self.measure_speed()

    async def measure_speed(self):
        """A short measurement right after setup: the user learns at once what to expect from this machine.
        A failure here does not undo the setup."""
        sel = self.selection()
        try:
            if not self.s.alive():
                self.launch(sel)
            await self.wait_ready()
            speed, prompt, ttft = await asyncio.to_thread(core.sample, 128, self.abort)
        except (OSError, RuntimeError, TimeoutError, ValueError, InterruptedError) as e:
            self.note(
                tr(
                    "Настройка готова, скорость не измерена ({e}). Сервер можно запустить кнопкой «Запустить сервер».",
                    e=e,
                )
            )
            return None
        core.history(
            (
                datetime.now().isoformat(timespec="seconds"),
                str(sel[1]),
                str(sel[0]),
                sel[2],
                json.dumps(core.PROFILES[sel[2]]),
                speed,
                prompt,
                ttft,
                json.dumps([[speed, prompt, ttft]]),
            )
        )
        verdict = (
            tr("очень медленно: выберите модель меньше")
            if speed < 3
            else tr("медленно для заданий агента, для чата подойдёт")
            if speed < 8
            else tr("подходит и для чата, и для заданий")
        )
        self.note(
            tr(
                "Скорость на этом ПК · {speed:.1f} ток/с ответа · {prompt:.0f} ток/с чтения · {verdict}",
                speed=speed,
                prompt=prompt,
                verdict=verdict,
            )
        )
        return speed

    # Models beyond the catalog
    async def hub_search(self):
        rows = await asyncio.to_thread(hub.search, self.w("hubquery").value, self.w("hubtrusted").value)
        self.hub_rows = {r["id"]: r for r in rows}

        def label(r):
            size = tr("{params:.1f} млрд", params=r["params"]) if r["params"] else tr("размер ?")
            return " · ".join(
                filter(
                    None,
                    [
                        r["id"],
                        size,
                        r["arch"],
                        tr("скачиваний {downloads:,}", downloads=r["downloads"]).replace(",", " "),
                        tr("нужен вход") if r["gated"] else "",
                    ],
                )
            )

        self.w("hubrepo").set_options([(label(r), r["id"]) for r in rows])
        self.w("hubfile").set_options([])
        self.w("hubinfo").update("")
        self.note(
            tr("Найдено моделей: {rows}", rows=len(rows))
            if rows
            else tr("Ничего не найдено. Попробуйте другое название или снимите галочку «Только проверенные авторы».")
        )

    async def hub_files(self):
        repo = self.w("hubrepo").value
        if not isinstance(repo, str):
            return
        row = self.hub_rows[repo]
        entries = await asyncio.to_thread(hub.files, repo, row["params"])
        if row["arch"] in hub.LAZY_ARCHS and entries:
            # The on-demand share is the same table in every quantization of a repository: one header gives it for all.
            probe = hub.default(entries)
            try:
                lazy = await asyncio.to_thread(hub.lazy_gib, probe)
            except (OSError, ValueError):
                lazy = 0
            for e in entries:
                e["lazy_gib"] = round(min(lazy, e["gib"] * 0.9), 2)
        if self.hw is None:
            self.hw = await asyncio.to_thread(hardware.detect)
        backend = self.target_backend()
        self.hub_entries = {e["file"]: e for e in entries}
        options = []
        for e in entries:
            fits, fast, why = hardware.rate(e, self.hw, backend)
            mark = "+" if fits and fast else "~" if fits else "×"
            options.append(
                (
                    " · ".join(
                        filter(None, [f"{mark} {e['file']}", tr("{gib:.1f} ГиБ", gib=e["gib"]), why, e["note"]])
                    ),
                    e["file"],
                )
            )
        box = self.w("hubfile")
        box.set_options(options)
        best = hub.default([e for e in entries if hardware.rate(e, self.hw, backend)[0]]) or hub.default(entries)
        if best:
            box.value = best["file"]
        self.hub_card()
        if not entries:
            self.note(tr("В этом репозитории нет подходящих файлов: только многотомные или служебные."))

    def hub_card(self):
        repo, file = self.w("hubrepo").value, self.w("hubfile").value
        if not isinstance(repo, str) or repo not in getattr(self, "hub_rows", {}):
            return
        row = self.hub_rows[repo]
        entry = self.hub_entries.get(file) if isinstance(file, str) else None
        lines = hub.card(row, entry, self.hw, self.target_backend() if self.hw else None)
        if hub.known(self.build_folder(), row["arch"]) is False:
            lines.append(
                tr(
                    "Архитектура {arch} не найдена в установленной сборке llama.cpp: модель может не запуститься, сначала обновите сборку",
                    arch=row["arch"],
                )
            )
        self.w("hubinfo").update("\n".join(lines))

    async def hub_get(self):
        repo, file = self.w("hubrepo").value, self.w("hubfile").value
        if not isinstance(repo, str) or not isinstance(file, str):
            raise ValueError(tr("Сначала найдите модель и выберите файл"))
        row, entry = self.hub_rows[repo], self.hub_entries[file]
        if row["gated"]:
            raise ValueError(tr("Эта модель требует входа на Hugging Face, программа её не скачивает"))
        if self.hw is None:
            self.hw = await asyncio.to_thread(hardware.detect)
        if not hardware.rate(entry, self.hw, self.target_backend())[0]:
            raise ValueError(tr("Этот файл не поместится в память этого ПК: выберите квант поменьше или модель меньше"))
        if self.interactive is not None:
            raise ValueError(tr("Сначала закройте окно OpenCode."))

        def report(text):
            if self.abort.is_set():
                raise InterruptedError(tr("Загрузка отменена"))
            self.call_from_thread(self.note, text)

        await self.setup_entry(entry, report)

    async def add_gguf(self):
        path = Path(self.w("ggufpath").value.strip().strip('"')).expanduser()
        if not path.is_file() or path.suffix.lower() != ".gguf":
            raise ValueError(tr("Укажите путь к существующему файлу .gguf"))
        with path.open("rb") as f:
            if f.read(4) != b"GGUF":
                raise ValueError(tr("Это не файл GGUF"))
        if path.name.lower().startswith(core.AUXILIARY):
            raise ValueError(tr("Это служебный файл (mmproj и т. п.), а не модель для чата"))
        if re.search(r"-\d{5}-of-\d{5}\.gguf$", path.name, re.I) and not re.search(r"-00001-of-", path.name):
            raise ValueError(tr("Для модели из нескольких частей укажите первую часть (…-00001-of-…)"))
        if not core.complete(path):
            raise ValueError(tr("Рядом с первой частью нет остальных частей модели"))
        extra = [p for p in core.CFG.get("models", []) if p != str(path.resolve())]
        core.CFG["models"] = [*extra, str(path.resolve())]
        core.save_settings()
        prefs = dict(self.prefs(), model=str(path.resolve()))
        core.save(core.STATE, prefs)
        self.scan(prefs)
        self.fill_wizard()
        self.note(
            tr("Добавлена {name} · {core:.1f} ГиБ", name=path.name, core=core.model_size(path) / hardware.GIB)
            + (tr(" · с картинками") if core.projector(path) else "")
            + tr(". Подберите профиль кнопкой «Профиль под этот ПК».")
        )

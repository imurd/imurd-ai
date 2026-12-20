"""First-run setup: llama.cpp build, a model that fits this machine and a matching profile."""
import asyncio,json
from datetime import datetime
from pathlib import Path
from textual.widgets import Static,Select,Button,Collapsible
from textual.containers import Horizontal
import core,updates,hardware,companions,system

def view():
    with Collapsible(title='Подбор под этот компьютер · сборка, модель и профиль',id='wizard'):
        yield Static('Определяю оборудование…',id='wizinfo',markup=False)
        yield Select([],id='catalog',prompt='Модель из каталога')
        with Horizontal():
            yield Button('Скачать и настроить',id='setup',variant='success')
            yield Button('Профиль под этот ПК',id='tuneprofile')
        yield Static('«Скачать и настроить» при необходимости ставит сборку llama.cpp, скачивает модель с проверкой SHA-256 и создаёт профиль. '
            '«Профиль под этот ПК» подбирает окно контекста и кеш для модели, выбранной ниже. F8 прерывает загрузку.',classes='dim')
        yield Static(id='wiztools',markup=False)
        yield Button('Установить Git и OpenCode',id='installtools')

class Wizard:
    def target_backend(self):
        value=self.w('backend').value
        return hardware.choose(self.hw)[0] if value=='auto' or not isinstance(value,str) else value
    def fill_wizard(self):
        if self.hw is None:return
        backend=self.target_backend()
        rated,best=hardware.recommend(self.hw,backend)
        local={p.name for p in core.models()}
        options=[]
        for i,(e,fits,fast,why) in enumerate(rated):
            mark='✓' if e['file'] in local else '+' if fits and fast else '~' if fits else '×'
            options.append((f'{mark} {e["file"]} · {e["gib"]:.1f} ГиБ · {why} · {e["note"]}',str(i)))
        box=self.w('catalog')
        box.set_options(options)
        box.value=str(hardware.CATALOG.index(best))
        self.wizard_text=(f'{hardware.describe(self.hw)}\nСборка · {hardware.BACKENDS[backend]} · рекомендуется {best["file"]}\n'
            '✓ уже скачана   + подходит   ~ поместится, но медленно   × не поместится')
        self.wizard_suits()
        if not core.models():self.w('wizard').collapsed=False
    def tools_text(self):
        able,size,hand=companions.offer()
        text='Для заданий с кодом не хватает: '+', '.join(companions.NAMES[n] for n in companions.missing())+'. Чат работает и без них.'
        if able:text+=f' Программа скачает официальные архивы ({size} МиБ), сверит SHA-256 и положит в свою папку, Windows не меняется.' if system.WINDOWS else f' Программа скачает OpenCode ({size} МиБ), сверит SHA-256 и положит в свою папку.'
        return text+''.join(' '+h+'.' for h in hand)
    async def install_tools(self):
        def report(text):
            if self.abort.is_set():raise InterruptedError('Загрузка отменена')
            self.call_from_thread(self.note,text)
        done=await asyncio.to_thread(companions.install,report)
        self.note('Установлено: '+', '.join(companions.NAMES[n] for n in done)+'. Можно давать задания.' if done else 'Git и OpenCode уже есть.')
    def wizard_suits(self):
        """Under the hardware summary: what the model chosen in the catalog can and cannot be given."""
        value=self.w('catalog').value
        suits=hardware.suits(hardware.CATALOG[int(value)]['file']) if isinstance(value,str) else None
        self.w('wizinfo').update(self.wizard_text+(f'\nПодходит: {suits[0]}\nНе стоит: {suits[1]}' if suits else ''))
    def local_model(self,entry):
        folder='models--'+entry['repo'].replace('/','--')
        return next((p for p in core.models() if p.name==entry['file'] and folder in p.parts),None)
    async def wizard_action(self,key):
        if self.hw is None:self.hw=await asyncio.to_thread(hardware.detect)
        if self.interactive is not None:raise ValueError('Сначала закройте окно OpenCode.')
        def report(text):
            if self.abort.is_set():raise InterruptedError('Загрузка отменена')
            self.call_from_thread(self.note,text)
        if key=='tuneprofile':
            exe,model,_=self.selection()
            backend=hardware.build_backend(exe.parent) or self.target_backend()
            name,args=hardware.profile(self.hw,backend,model.stat().st_size/hardware.GIB)
            self.commit_profile(name,args)
            self.note(f'Профиль «{name}» · {" ".join(args)} · примените через «Запустить» или «Перезапустить»')
            return
        entry=hardware.CATALOG[int(self.val('catalog'))]
        current=self.w('exe').value
        exe=Path(current) if isinstance(current,str) else None
        if exe is None or hardware.build_backend(exe.parent) is None:
            backend=self.target_backend()
            self.note('Ищу сборку llama.cpp · '+hardware.BACKENDS[backend])
            offer=await asyncio.to_thread(updates.engine_meta,backend)
            exe=await asyncio.to_thread(updates.engine,core.ROOT/'versions',report,offer)
        model=self.local_model(entry)
        if model is None:
            self.note('Скачиваю '+entry['file'])
            model=await asyncio.to_thread(updates.fetch_model,core.ROOT/'models',entry['repo'],entry['file'],report)
        backend=hardware.build_backend(exe.parent) or 'cpu'
        name,args=hardware.profile(self.hw,backend,model.stat().st_size/hardware.GIB)
        self.commit_profile(name,args)
        prefs=dict(exe=str(exe),model=str(model),profile=name)
        core.save(core.STATE,prefs)
        self.scan(prefs)
        self.fill_wizard()
        self.note(f'Готово · {model.name} · {name} · проверяю скорость на этом ПК…')
        await self.measure_speed()

    async def measure_speed(self):
        """A short measurement right after setup: the user learns at once what to expect from this machine.
        A failure here does not undo the setup."""
        sel=self.selection()
        try:
            if not self.s.alive():self.launch(sel)
            await self.wait_ready()
            speed,prompt,ttft=await asyncio.to_thread(core.sample,128,self.abort)
        except (OSError,RuntimeError,TimeoutError,ValueError,InterruptedError) as e:
            self.note(f'Настройка готова, скорость не измерена ({e}). Сервер можно запустить кнопкой «Запустить сервер».')
            return None
        core.history((datetime.now().isoformat(timespec='seconds'),str(sel[1]),str(sel[0]),sel[2],
            json.dumps(core.PROFILES[sel[2]]),speed,prompt,ttft,json.dumps([[speed,prompt,ttft]])))
        verdict=('очень медленно: выберите модель меньше' if speed<3 else
            'медленно для заданий агента, для чата подойдёт' if speed<8 else 'подходит и для чата, и для заданий')
        self.note(f'Скорость на этом ПК · {speed:.1f} ток/с ответа · {prompt:.0f} ток/с чтения · {verdict}')
        return speed

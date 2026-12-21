import profiles
import projects
import storage
import firstrun
import jobs
import brief
from taskview import Layout,task_view,SECTIONS
from textual.widgets import Collapsible,ContentSwitcher
from textual.widgets import ProgressBar
import experiments as exp
import lab
from textual.widgets import DataTable
from textual.containers import Vertical
import asyncio, threading, os, webbrowser, shlex
from textual.app import App
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Static, Select, Input, RichLog, TabbedContent, TabPane, Footer, Sparkline, Checkbox
from core import *
import updates
import core
import hardware
import desktop
import companions
import system

def bar(*items):
    return Horizontal(*(Button(label,id=key,variant='success' if key in ('start','send','save','bench') else 'default') for key,label in items))

class Manager(brief.Brief,firstrun.Wizard,profiles.Editor,projects.Projects,storage.Storage,Layout,App):
    CSS="""
    Screen {background:#0c1523}
    #activity {height:1; color:#76e6af; background:#142f3d; padding:0 1}
    #jobtext {height:6}
    #jobstatus {min-height:7}
    #projects,#src,#access,#checks {width:1fr}
    #remember {width:17}
    #jobs {max-height:3}
    #updateinfo {color:#81e3da; height:auto; min-height:2}
    #appupdate {color:#f0c674; height:auto; display:none}
    #title {color:#65e3c1; text-style:bold}
    #note {color:#ffcd80; max-height:3}
    #title,#note,#status,#speed {padding:0 1; height:1; width:100%}
    #note {height:2}
    TabbedContent {height:1fr}
    .graph {width:1fr; height:5}
    .graph Static {height:2; color:#81e3da}
    #grid {height:1fr}
    #errors {max-height:3; color:#ffb588}
    #matrix {height:1fr; min-height:5}
    #labs Select, #sizes Input {width:1fr}
    #labs, #sizes {height:3}
    #hint,#outcome {height:2; color:#92ddcd}
    #options Select {width:1fr}
    #options {height:3}
    
    #speed {color:#83caff}
    Horizontal {height:auto}
    Button {width:1fr; min-width:7}
    VerticalScroll {padding:0 1}
    Sparkline {width:1fr; height:3}
    RichLog {height:1fr; min-height:6; border:round #324866}
    TabPane {padding:0 1}
    #brand {height:1; background:#192e42}
    #title {width:auto; background:#1e4854; text-style:bold}
    #status {width:1fr; color:#bfd6e6}
    #note {height:auto; max-height:2}
    #morepages {height:1fr}
    #form,#custom,#jobsbox {height:auto}
    #form,#jobsbox,#past {max-width:108; width:100%}
    #agent {align-horizontal:center}
    #flow {align-horizontal:center; height:1fr}
    #goarea {height:auto; width:100%; max-width:108; padding:0 1; background:#102334}
    #goarea .heading {margin:0}
    #form .heading {margin:0}
    #flow > * {max-width:108}
    #jobtext {height:6; border:round #42657f; background:#102334}
    #jobtext:focus {border:round #65e3c1}
    #nextstep,#outcome {height:auto; color:#83dcca}
    #projectconfirm,#runconfirm,#applyconfirm {height:auto}
    #projectwarning,#runwarning,#applywarning {color:#ffcf88}
    #remember,#forget,#browse {width:14}
    #jobstatus {height:12}
    #planhelp,#resulthelp,#phase {color:#a8c8e4}
    .heading {text-style:bold; color:#80e6d2; margin-top:1}
    .dim {color:#94afc6}
    Collapsible {padding:0; border:none; margin:0; background:#132339}
    Select {margin:0}
    Button {background:#1b364e}
    Button.-success {background:#177758; text-style:bold}
    Button:disabled {opacity:45%}
    #jobtable {height:auto; max-height:14}
    #jobinfo {height:auto; color:#a8c8e4}
    
    #confirmation {height:auto}
    #warning {color:#ffbb89}
    #draftinfo {height:auto;color:#81e3da}
    #fields {height:1fr}
    #fields Collapsible {margin-top:1}
    #cmd {max-height:5}
    #brief {height:10; border:round #42657f; background:#102334}
    #qa {height:auto}
    #qa Input {margin-bottom:1}
    """
    BINDINGS=[('ctrl+q','quit','Выйти и остановить сервер'),('f5','apply_settings','Параметры'),('f6','rescan','Перечитать'),('f8','cancel','Отмена')]
    def compose(self):
        with Horizontal(id='brand'):
            yield Static(f'{NAME.upper()}  {VERSION}',id='title')
            yield Static('Сервер не запущен',id='status',markup=False)
        yield Static('',id='activity',markup=False)
        yield Static('',id='note',markup=False)
        with TabbedContent():
            with TabPane('Задача',id='agent'):
                yield from task_view()
            with TabPane('Чат',id='chat'):
                yield Static('Введите вопрос и нажмите Enter. Сервер запускается автоматически. Перезапуск очищает чат.',classes='dim')
                yield RichLog(id='messages',wrap=True)
                yield Input(placeholder='Ваш вопрос',id='prompt')
                with Horizontal():
                    yield Button('Отправить',id='send',variant='success')
                    yield Button('Очистить чат',id='clear')
                    yield Checkbox('Без размышлений · быстрее',id='nothink')
            with TabPane('Модель',id='main'):
                with VerticalScroll():
                    yield from firstrun.view()
                    yield Static('Выбор для следующего запуска',classes='heading')
                    yield Static(id='selected',markup=False)
                    yield Select([],id='model',prompt='Выберите файл GGUF')
                    yield Select([],id='profile',prompt='Выберите профиль')
                    yield bar(('start','Запустить сервер'),('restart','Перезапустить'),('stop','Остановить'),('web','Открыть в браузере'))
                    yield Static('Перезапуск очистит чат. Для задания и чата запуск вручную не нужен.',classes='dim')
                    yield Button('Ярлыки на рабочий стол · программа и чат в браузере',id='shortcuts')
                    yield from storage.view()
                    with Collapsible(title='Сборка llama.cpp и проверка генерации',id='buildbox'):
                        yield Select([],id='exe',prompt='Путь к llama-server.exe')
                        yield Button('Пробный запрос на 32 токена',id='quick')
                    yield Static('Нагрузка за последнюю минуту',classes='heading')
                    with Horizontal():
                        for i,caption in enumerate(('CPU','GPU','RAM','VRAM')):
                            with Vertical(classes='graph'):
                                yield Static(caption,id='caption'+str(i))
                                yield Sparkline([0]*60,id='g'+str(i),summary_function=max)
                    yield Static(id='extra')
                    with Collapsible(title='Память модели и журнал сервера'):
                        yield Static(id='memory')
                        yield RichLog(id='log',wrap=True,max_lines=300)
            with TabPane('Обновления',id='updates'):
                with VerticalScroll():
                    yield Static('Что хотите обновить?',classes='heading')
                    yield Static(id='appupdate',markup=False)
                    yield Static('Модель не выбрана. Проверьте каталог GGUF на вкладке «Модель».',id='target',markup=False)
                    yield Static('Определяю оборудование…',id='hwinfo',markup=False)
                    yield Select([('Сборка · авто','auto')]+[('Сборка · '+v,k) for k,v in hardware.BACKENDS.items()],value='auto',allow_blank=False,id='backend')
                    yield Static('Проверка занимает несколько секунд. Скачивание — отдельный шаг.',classes='dim')
                    yield bar(('checkmodel','Проверить модель'),('checkengine','Проверить llama.cpp'))
                    yield Static(id='updateinfo',markup=False)
                    yield ProgressBar(total=100,show_eta=False,id='progress')
                    yield bar(('engine','Заменить сборку'),('update','Скачать GGUF'),('abortupdate','Отменить · F8'))
                    yield Static('Замена перезапускает сервер и очищает чат. После успешной проверки прежний файл удаляется. Внешние конфигурации с путём к старому GGUF потребуется обновить.',classes='dim')
                    with Collapsible(title='Открыть страницы в браузере'):
                        yield bar(('release','Релизы GitHub'),('repo','Репозиторий модели'))
            with TabPane('Настройки и тесты',id='more'):
                yield Select(SECTIONS,id='section',allow_blank=False)
                with ContentSwitcher(initial='profiles',id='morepages'):
                    with Vertical(id='profiles'):
                        yield from profiles.view()
                    with Vertical(id='tools'):
                        with VerticalScroll():
                            yield Static('Диагностика сервера',classes='heading')
                            yield Static(id='owner',markup=False)
                            yield bar(('detect','Обновить PID'),('devices','Устройства CUDA'),('folder','Папка программы'),('full','Полный лог'))
                            yield Checkbox('Подтверждаю остановку указанного внешнего llama-server.exe',id='confirm')
                            yield Button('Остановить внешний сервер',id='external')
                            yield Checkbox('Показывать служебные строки',id='noise')
                            yield Static('Для экспорта сначала запустите сервер на вкладке «Модель».',classes='dim')
                            yield Button('Экспорт настроек OpenCode и .bat',id='toolsout')
                            yield Static(id='detail',markup=False)
                    with Vertical(id='laboratory'):
                        with Horizontal(id='labs'):
                            yield Select([(v,k) for k,v in exp.MODES.items()],allow_blank=False,id='mode')
                            yield Select([(k,k) for k in exp.PRESETS],value='Код',id='preset',prompt='Свои значения')
                            yield Select([],prompt='Вторая модель',id='othermodel')
                        yield Static(exp.DETAIL['run'],id='hint')
                        yield Static('Лимиты задаются в токенах. Для отмены нажмите F8.')
                        with Horizontal(id='sizes'):
                            for key,init,caption in [('inlen','4096','Вход'),('outlen','1024','Выход'),('reps','3','Повторы')]:
                                widget=Input(value=init,type='integer',id=key)
                                widget.border_title=caption
                                yield widget
                        yield bar(('experiment','Начать замер'),('labstop','Стоп F8'),('fav','Выбрать профиль'),('report','Отчёт HTML + CSV'))
                        yield Static('Строки — результаты текущей и прежних серий. Нажмите заголовок для сортировки.',id='outcome',markup=False)
                        yield DataTable(id='matrix',zebra_stripes=True,cursor_type='row',fixed_columns=2)
                    with Vertical(id='code'):
                        yield Static('Сравнение профилей на Python-коде. Три повтора, затем возврат к исходному профилю. Чат очистится.')
                        with Horizontal(id='options'):
                            yield Select([(p,p) for p in lab.plans],allow_blank=False,id='plan')
                            yield Select([('Вход '+str(n),str(n)) for n in (512,2048,4096)],value='2048',allow_blank=False,id='size')
                            yield Select([('Выход '+str(n),str(n)) for n in (256,512)],allow_blank=False,id='out')
                        yield bar(('series','Запуск серии'),('halt','Прервать'),('recommend','Выбрать ≥16K'),('csv','Экспорт CSV'))
                        yield Static('',id='errors',markup=False)
                        yield DataTable(id='grid',zebra_stripes=True,cursor_type='row',fixed_columns=2)
                    with Vertical(id='tests'):
                        yield Static('Прогрев 16 → 3 × 256 токенов. Подбор сравнит шесть профилей 4K. Чат очистится.\n'+', '.join(TUNE))
                        yield bar(('bench','Текущий профиль'),('tune','Подбор 4K'),('cancel','Прервать'),('best','Выбрать лучший'))
                        yield RichLog(id='history',wrap=True)
        yield Static('Скорость появится после генерации',id='speed')
        yield Footer()

    def w(self,id):
        return self.query_one('#'+id)
    def note(self,text):
        self.lastmsg=str(text)
        self.w('note').display=bool(text) and not getattr(self,'activity','')
        self.w('note').update(str(text))
    def val(self,k):
        v=self.w(k).value
        if not isinstance(v,str):
            raise ValueError('Выберите сборку, модель и профиль')
        return v
    def selection(self):
        return Path(self.val('exe')),Path(self.val('model')),self.val('profile')
    def scan(self,prefs):
        paths=models()
        self.inventory(paths)
        self.w('othermodel').set_options([(p.name+' · '+p.parent.name[:8],str(p)) for p in paths])
        for k,items in [('exe',servers()),('model',models()),('profile',list(PROFILES))]:
            box=self.w(k)
            box.set_options([('Модель  ·  '+model_label(p) if k=='model'
                else ('Сборка  ·  ' if k=='exe' else 'Профиль  ·  ')+str(p),str(p)) for p in items])
            if items:
                box.value=prefs.get(k) if prefs.get(k) in map(str,items) else str(items[0])
    def prefs(self):
        return {k:self.w(k).value for k in ('exe','model','profile') if isinstance(self.w(k).value,str)}
    def action_rescan(self):
        self.scan(self.prefs())
        self.w('update').display=False
        self.note('Перечитаны сборки и модели')
    async def detect_hardware(self):
        hw=await asyncio.to_thread(hardware.detect)
        if not self.is_running:return
        self.hw=hw
        backend,gpu=hardware.choose(hw)
        self.w('hwinfo').update(hardware.describe(hw)+'\nРекомендуемая сборка · '+hardware.BACKENDS[backend]+(' · '+gpu['name'] if gpu else ''))
        self.w('backend').set_options([('Сборка · авто · '+hardware.BACKENDS[backend],'auto')]+[('Сборка · '+v,k) for k,v in hardware.BACKENDS.items()])
        self.w('backend').value='auto'
        self.fill_wizard()
    async def check_release(self):
        """A newer version of the program: one line on the Обновления tab and a notice. No network, no message."""
        try:found=await asyncio.to_thread(updates.app_release,VERSION,core.ROOT/'release-check.json')
        except (OSError,ValueError,KeyError,TypeError):return
        if not found or not self.is_running:return
        version,page=found
        self.release_page=page
        self.w('appupdate').update(f'Вышла версия {version} (у вас {VERSION}). Скачайте архив со страницы {page}, распакуйте в новую папку '
            'и перенесите туда settings.json, папки models и jobs, если они нужны.')
        self.w('appupdate').display=True
        self.notify(f'Вышла версия {version} · вкладка «Обновления»',timeout=12)
    def on_mount(self):
        self.hw=None
        self.run_worker(self.detect_hardware,group='hardware')
        if CFG.get('check_app_updates',True):self.run_worker(self.check_release,group='release')
        self.extra=(None,None)
        self.sensor_busy=False
        self.limit=0
        self.w('matrix').add_columns('Время','Тест','Вход','Выход','Сек','Ток/с','Старт мс','Новые','Кеш %','Источник','Из 3','Баллы','Сред. с','σ с','RAM','VRAM','Page MiB','CPU°C','GPU°C','Вт','Профиль','Модель','Окно','N')
        self.lab_refresh()
        self.more_tick()
        self.set_interval(6,self.more_tick)
        self.peaks=None
        self.sortkey=None
        self.rev=False
        self.w('grid').add_columns('Дата','Профиль','Контекст','Вход','Выход','Всего с','Ток/с','Вход/с','Старт мс','RAM GiB','VRAM MiB','°C','Вт','Модель','Сборка')
        self.refresh_grid()
        self.s=Server()
        self.busy=False
        self.abort=threading.Event()
        self.dialog=[]
        self.graph=[[0]*60 for _ in range(4)]
        self.foreign=None
        found=next((m for m in models() if m.name.lower()=='qwen3.8-35b-a3b-q4_k_m.gguf'),None)
        initial={'model':str(found),'profile':exp.BASE} if found else {}
        self.scan(storage.startup(json.loads(STATE.read_text(encoding='utf8')) if STATE.exists() else initial))
        self.init_layout()
        self.set_interval(.5,self.preview)
        self.load()
        self.records()
        self.detect()
        self.set_interval(2,self.tick)
        self.set_interval(1,self.stats_tick)
        self.stats_tick()
        self.tick()
    def on_input_changed(self,event):
        if event.input.id=='src' and getattr(self,'tabready',False):
            self.reset_confirmation()
            self.refresh_brief()
            self.w('localok').value=False
            if self.w('projects').value!=self.w('src').value:self.w('projects').clear()
        if event.input.id in ('inlen','outlen') and self.is_mounted:
            preset=self.w('preset')
            if isinstance(preset.value,str) and (self.w('inlen').value,self.w('outlen').value)!=tuple(map(str,exp.PRESETS[preset.value])):
                preset.clear()
    def on_select_changed(self,event):
        # A change queued while the app closes arrives after the widgets are gone.
        if not self.is_running or not event.select.is_attached:return
        if event.select.id and event.select.id.startswith('opt_'):return
        if event.select.id=='backend' and self.hw is not None:self.fill_wizard()
        if event.select.id=='catalog' and self.hw is not None:self.wizard_suits()
        if event.select.id=='hubrepo' and isinstance(event.value,str):self.run_worker(self.dispatch('hubfiles'))
        if event.select.id=='hubfile':self.hub_card()
        if event.select.id=='model':self.close_remove()
        if event.select.id in ('profile','model'):self.pin_label()
        if event.select.id in ('projects','runlist'):self.reset_confirmation()
        self.my_select(event)
        if event.select.id=='projects' and isinstance(event.value,str) and event.value in self.projectdb and event.value==event.select.value:
            projects.remember_last(event.value)
            self.w('src').value=event.value
            self.scan(self.projectdb[event.value])
            self.note('Загружены настройки проекта')
        if event.select.id=='access' and isinstance(event.value,str):
            self.w('checks').disabled=event.value!='dev'
            self.w('localok').disabled=event.value!='dev'
            if event.value!='dev':
                self.w('checks').value='docker' if event.value=='docker' else 'no'
        if event.select.id=='mode' and isinstance(event.value,str):
            self.w('hint').update(exp.DETAIL[event.value])
            self.w('othermodel').disabled=event.value!='compare'
            if event.value=='compare':
                alt=next((m for m in models() if 'qwen' in m.name.lower() and str(m)!=self.w('model').value),None)
                if alt: self.w('othermodel').value=str(alt)
            self.w('inlen').disabled=event.value in ('ctx','quality')
            self.w('outlen').disabled=event.value=='quality'
            self.w('preset').disabled=event.value=='quality'
        if event.select.id=='preset' and isinstance(event.value,str):
            a,b=exp.PRESETS[event.value]
            self.w('inlen').value=str(a)
            self.w('outlen').value=str(b)
        if event.select.id=='model' and isinstance(event.value,str):
            self.w('target').update('Модель · '+Path(event.value).name+' · '+Path(event.value).parent.name[:8])
    def detect(self):
        p=owner()
        self.foreign=None
        self.w('confirm').value=False
        if p:
            self.w('owner').update(f'Порт {PORT} · PID {p.pid} · '+p.exe())
            if p.name().lower()=='llama-server.exe' and not self.s.alive() and Path(p.exe()).resolve() in [x.resolve() for x in servers()]:
                self.foreign=p
        else:
            self.w('owner').update(f'Порт {PORT} · слушатель не обнаружен')
    def tick(self):
        if not self.is_running:return
        self.run_worker(self.monitor,group='stats',exclusive=True)
    def stats_tick(self):
        if not self.is_running:return
        self.run_worker(self.stats,group='sensors',exclusive=True)
    async def stats(self):
        g,u,total,temp,power=await asyncio.to_thread(gpu)
        if not self.is_running:return
        ram=psutil.virtual_memory()
        cpu=psutil.cpu_percent()
        used=(ram.total-ram.available)/2**30
        labels=[f'CPU  {cpu:.0f}%',f'GPU  {g or 0:.0f}%  ·  {temp or 0:.0f}°C' if g!=None else 'GPU —',
                f'RAM  {ram.percent}% · {ram.available/2**30:.1f} GiB своб.',f'VRAM  {u:.0f} MiB · {total-u:.0f} своб.' if total and u!=None else 'VRAM —']
        if power!=None:
            labels[1]+=f' · {power:.0f} Вт'
        if self.peaks is not None:
            for i,x in enumerate((used,u,temp,power,*self.extra)[:len(self.peaks)]):
                if x is not None:
                    self.peaks[i]=max(self.peaks[i] or 0,x)
        for i,x in enumerate([cpu,g or 0,ram.percent,100*(u or 0)/(total or 1)]):
            self.w('caption'+str(i)).update(labels[i])
            self.graph[i]=self.graph[i][1:]+[x]
            self.w('g'+str(i)).data=self.graph[i]
    async def monitor(self):
        s=self.s
        state='Остановлен'
        if s.alive():
            ok=await asyncio.to_thread(ready)
            if ok and not self.limit:
                try:
                    self.limit=await asyncio.to_thread(lab.context)
                except Exception:
                    pass
            if s.active:
                state=('Готов' if ok else 'Загрузка / API недоступен')+f' · {s.active[1].name} · {s.active[2]} · окно {self.limit or 0}'
        elif s.proc:
            state=f'Завершён · код {s.proc.returncode}'
        if not self.is_running:return
        self.w('status').update(state if state!='Остановлен' else 'Сервер остановлен · автозапуск по запросу')
        if s.log:
            with s.log.open('rb') as f:
                f.seek(max(0,s.log.stat().st_size-48000))
                lines=f.read().decode(errors='replace').splitlines()
            if not self.w('noise').value:
                lines=[x for x in lines if 'all tasks already finished' not in x and ' D ' not in x and 'model has unused tensor' not in x]
            if lines:
                self.w('log').clear()
                self.w('log').write('\n'.join(lines[-100:]))
            if getattr(self,'parsed',None)!=s.log and 'Готов' in state:
                with s.log.open('rb') as f:
                    stats=inspect(f.read(32*2**20).decode(errors='replace'))
                self.w('memory').update('GPU слои {} · частично вне GPU {} · MiB: веса GPU {} / CPU mapped {} · KV {} · расчёты {}\nДля детализации используйте Diagnostic 4K'.format(*stats))
                self.parsed=s.log
            for line in reversed(lines):
                if ' eval time' in line and 'prompt eval' not in line:
                    match=re.search(r'([\d.]+) tokens per second',line)
                    if match and not self.busy and line!=getattr(self,'lastline',''):
                        self.lastline=line
                        if 'Промпт' not in str(self.w('speed').content): self.w('speed').update('Последняя генерация · '+match[1]+' ток/с')
                    break
    def refresh_grid(self):
        grid=self.w('grid')
        grid.clear()
        self.grid_rows={}
        for i,r in enumerate(lab.rows()):
            key=str(i)
            self.grid_rows[key]=r
            grid.add_row(r[0][5:].replace('T',' '),r[3],int(r[12]),r[10],r[11],round(r[13],2),round(r[5],2),round(r[6],1),round(r[7]),*[round(x,1) if x is not None else '—' for x in r[14:]],Path(r[1]).stem,Path(r[2]).parent.name,key=key)
    def on_data_table_header_selected(self,event):
        k=event.column_key
        self.rev=not self.rev if self.sortkey==k else False
        self.sortkey=k
        event.data_table.sort(k,key=lambda x:(x=='—',x),reverse=self.rev)
    async def series(self):
        base=self.s.active
        plan=self.val('plan')
        size=int(self.val('size'))
        out=int(self.val('out'))
        names=lab.plans[plan] or [base[2]]
        batch=datetime.now().isoformat(timespec='microseconds')
        valid=[]
        errors=[]
        try:
            for i,name in enumerate(names):
                if self.abort.is_set():
                    break
                try:
                    prefix=f'{i+1}/{len(names)} · {name}'
                    self.note(prefix+' · загрузка')
                    self.peaks=[None]*4
                    if lab.plans[plan]:
                        self.s.stop()
                        self.launch((*base[:2],name))
                    await self.wait_ready()
                    ctx=await asyncio.to_thread(lab.context)
                    if ctx<size+out+2:
                        raise ValueError(f'Контекст {ctx} недостаточен для {size}+{out}')
                    self.note(prefix+' · подготовка кода')
                    ids=await asyncio.to_thread(lab.tokens,size)
                    await asyncio.to_thread(sample,16,self.abort)
                    runs=[]
                    for j in range(3):
                        if self.abort.is_set():
                            raise InterruptedError()
                        self.note(prefix+f' · {j+1}/3 · {size} → {out}')
                        runs.append(await asyncio.to_thread(lab.measure,ids,out,self.abort))
                    row=lab.record(self.s.active,batch,size,out,ctx,runs,self.peaks)
                    valid.append(row)
                    self.refresh_grid()
                    self.show_speed(row[5:8])
                except InterruptedError:
                    break
                except Exception as ex:
                    errors.append(f'{name}: {ex}')
                    self.w('errors').update(' | '.join(errors[-2:]))
                finally:
                    self.peaks=None
        finally:
            if lab.plans[plan] and not getattr(self,'closing_app',False):
                self.s.stop()
                self.launch(base)
        if self.abort.is_set():
            self.note('Прервано · сохранено '+str(len(valid)))
        elif valid:
            best=min(valid,key=lambda r:r[13])
            self.note(f'Готово {len(valid)}/{len(names)} · быстрее в этой серии {best[3]} · {best[13]:.2f} с')
        else:
            self.note('Нет полных замеров · проверьте сообщения и журнал')
    def more_tick(self):
        if not self.is_running:return
        if not self.sensor_busy:
            self.run_worker(self.more_stats,group='extra')
    async def more_stats(self):
        self.sensor_busy=True
        try:
            self.extra=await asyncio.to_thread(exp.win_sensors)
            if not self.is_running:return
            page,cpu=self.extra
            self.w('extra').update(f'Файл подкачки {page if page!=None else "—"} MiB   ·   CPU Package {cpu if cpu!=None else "—"} °C')
        finally:
            self.sensor_busy=False
    def lab_refresh(self):
        table=self.w('matrix')
        table.clear()
        self.lab_rows=exp.store()[:300]
        for i,r in enumerate(self.lab_rows):
            cell=lambda k:round(r[k],2) if r.get(k)!=None else '—'
            table.add_row(r['batch'][11:19],r['label'],r['input'],r['output'],cell('seconds'),cell('speed'),cell('ttft'),
                cell('processed'),cell('cache_pct'),r['source'],cell('passed'),cell('score'),cell('seconds_mean'),cell('seconds_sd'),
                cell('ram_gib'),cell('vram_mib'),cell('page_mib'),cell('cpu_c'),cell('gpu_c'),cell('watts'),r['profile'],Path(r['model']).stem,r['ctx'],r['count'],key=str(i))
    def selected_lab(self):
        g=self.w('matrix')
        if not g.row_count:
            raise ValueError('Нет результатов')
        return self.lab_rows[int(g.coordinate_to_cell_key(g.cursor_coordinate).row_key.value)]
    def choose_lab(self,r):
        if PROFILES.get(r['profile'])!=r['args'] or not all(Path(r[k]).is_file() for k in ('model','exe')):
            raise ValueError('Файлы или параметры изменились')
        self.scan({k:r[k] for k in ('model','exe','profile')})
        save(STATE,self.prefs())
        self.note('Сохранён '+r['profile']+' · для применения нажмите Перезапустить')
    async def experiment(self):
        mode=self.val('mode')
        a,b,n=[int(self.w(x).value) for x in ('inlen','outlen','reps')]
        if not (32<=a<=131072 and 1<=b<=65536 and 1<=n<=200):
            raise ValueError('Вход 32–131072 · выход 1–65536 · повторы 1–200')
        if not self.s.alive():
            self.launch(self.selection())
            save(STATE,self.prefs())
        await self.wait_ready()
        original=self.s.active
        if list(original)!=list(self.selection()) or PROFILES[original[2]]!=self.running_args:
            raise ValueError('Выбор отличается от запущенной модели. Нажмите Перезапустить на вкладке «Модель».')
        targets=[original]
        if mode=='compare':
            other=Path(self.val('othermodel'))
            if other==original[1]:
                raise ValueError('Укажите другую вторую модель')
            targets.append((original[0],other,original[2]))
        if mode=='tune':
            targets=[(*original[:2],key) for key in exp.TUNING]
        batch=datetime.now().isoformat(timespec='microseconds')
        completed=[]
        errors=[]
        self.w('outcome').update('Подготовка…')
        try:
            for ix,target in enumerate(targets):
                if self.abort.is_set():
                    break
                try:
                    if len(targets)>1:
                        self.note(f'{ix+1}/{len(targets)} · загрузка · {target[2]}')
                        self.s.stop()
                        self.launch(target)
                        await self.wait_ready()
                    limit=await asyncio.to_thread(lab.context)
                    jobs=exp.cases(mode,a,b,limit)
                    if not jobs or any(x+y+2>limit for _,x,y in jobs):
                        raise ValueError(f'Вход и ответ не помещаются в {limit}. Уменьшите размеры или выберите 32K.')
                    if mode=='ctx' and len(jobs)<7:
                        self.w('outcome').update(f'Поместилось {len(jobs)} из 7 длин входа')
                    if mode!='quality':
                        await asyncio.to_thread(sample,16,self.abort)
                    for j,(label,x,y) in enumerate(jobs):
                        if self.abort.is_set():
                            raise InterruptedError()
                        self.peaks=[None]*6
                        self.note('Подготовка входа · '+label)
                        base=await asyncio.to_thread(lab.tokens,a if mode in ('cache','agent') else x) if x else []
                        extra=await asyncio.to_thread(lab.tokens,1024) if mode in ('cache','agent') else []
                        runs=[]
                        meta=dict(batch=batch,mode=mode,exe=str(target[0]),model=str(target[1]),profile=target[2],
                            args=PROFILES[target[2]],ctx=limit,input=x,output=y,label=label)
                        for i in range(n):
                            if self.abort.is_set():
                                raise InterruptedError()
                            self.note(f'{ix+1}/{len(targets)} · {j+1}/{len(jobs)} · {label} · повтор {i+1}/{n} · {target[2]}')
                            runs.append(await asyncio.to_thread(exp.trial,mode,label,x,y,self.abort,base,extra))
                            if mode=='soak':
                                completed.append(exp.summarize(dict(meta,label=f'Цикл {i+1}'),runs[-1:],self.peaks))
                                self.lab_refresh()
                                self.peaks=[None]*6
                        if mode!='soak':
                            completed.append(exp.summarize(meta,runs,self.peaks))
                        last=completed[-1]
                        self.lab_refresh()
                        if 'speed' in last:
                            self.show_speed([last['speed'],last['prompt'],last['ttft']])
                        self.w('outcome').update(f'{label} · {last["seconds"]:.2f} с · среднее {last["seconds_mean"]:.2f} · σ {last["seconds_sd"]:.2f} · {len(completed)} строк')
                except InterruptedError:
                    break
                except Exception as e:
                    errors.append(f'{target[2]} · {e}')
                    self.w('outcome').update(errors[-1])
                finally:
                    self.peaks=None
        finally:
            if len(targets)>1 and not getattr(self,'closing_app',False):
                self.s.stop()
                self.launch(original)
        if self.abort.is_set():
            self.note('Прервано · сохранено строк '+str(len(completed)))
        elif errors:
            self.note(f'Ошибок {len(errors)} · '+errors[-1])
        elif mode in ('compare','tune') and completed:
            best=min(completed,key=lambda x:x['seconds'])
            self.note(f'Быстрее · {Path(best["model"]).stem} · {best["profile"]} · {best["seconds"]} с')
            if mode=='tune' and len(completed)==len(targets):
                self.choose_lab(best)
        else:
            self.note('Серия завершена · HTML и CSV доступны по кнопке «Отчёт»')
    def records(self):
        box=self.w('history')
        box.clear()
        for stamp,m,e,p,a,v,pr,t,s in reversed(history()):
            box.write(f'{stamp} · {Path(m).stem} · {Path(e).parent.name} · {p} · {v:.2f} ток/с · вход {pr:.1f} · первый текст {t:.0f} мс')
    def launch(self,sel):
        self.limit=0
        self.s.start(sel)
        self.running_args=list(PROFILES[sel[2]])
        self.dialog=[]
        self.w('messages').clear()
        self.w('log').clear()
        self.w('speed').update('Ожидание генерации')
        self.w('memory').update('Чтение журнала…')
        self.w('cmd').update(self.s.command)
        self.tick()
    async def wait_ready(self):
        for _ in range(180):
            if self.abort.is_set():
                raise InterruptedError('Прервано')
            if not self.s.alive():
                raise RuntimeError('Ошибка запуска, см. журнал')
            if await asyncio.to_thread(ready):
                return
            await asyncio.sleep(1)
        raise TimeoutError('Тайм-аут загрузки')
    def action_cancel(self):
        self.abort.set()
        if self.busy:
            self.note('Остановка после текущего фрагмента или ответа сервера…')
    async def benchmark(self,tune):
        initial=self.s.active
        scores={}
        try:
            for name in TUNE if tune else [initial[2]]:
                if self.abort.is_set():
                    break
                try:
                    if tune and not getattr(self,"closing_app",False):
                        self.s.stop()
                        self.launch((*initial[:2],name))
                    self.note(name+' · прогрев')
                    await self.wait_ready()
                    await asyncio.to_thread(sample,16,self.abort)
                    runs=[]
                    for i in range(3):
                        self.note(f'{name} · {i+1}/3 × 256')
                        runs.append(await asyncio.to_thread(sample,256,self.abort))
                    med=list(map(statistics.median,zip(*runs)))
                    history((datetime.now().isoformat(timespec='seconds'),str(initial[1]),str(initial[0]),name,
                        json.dumps(PROFILES[name]),*med,json.dumps(runs)))
                    scores[name]=med[0]
                    self.records()
                    self.show_speed(med)
                except InterruptedError:
                    break
                except Exception as e:
                    self.w('history').write(f'{name} · {e}')
                    if not tune:
                        raise
        finally:
            if tune and not getattr(self,"closing_app",False):
                self.s.stop()
                self.launch(initial)
        self.note('Прервано' if self.abort.is_set() else 'Лучший в серии: '+max(scores,key=scores.get) if scores else 'Нет успешных замеров')
    def show_speed(self,x):
        self.w('speed').update(f'Генерация {x[0]:.2f} ток/с · Промпт {x[1]:.2f} ток/с · Первый текст {x[2]:.0f} мс')
    async def chat(self):
        text=self.w('prompt').value.strip()
        if not text:
            return
        self.w('prompt').value=''
        box=self.w('messages')
        box.write('Вы › '+text)
        convo=self.dialog[-8:]+[{'role':'user','content':text}]
        output=[]
        thinking=[]
        finish=[None]
        def display():
            box.clear()
            for line in convo:
                box.write(('Вы › ' if line['role']=='user' else 'AI › ')+line['content'])
            box.write('AI › '+(''.join(output) or f'размышляет · {len("".join(thinking))} симв.'))
        def receive(data):
            if self.abort.is_set(): raise InterruptedError()
            for choice in data.get('choices',[]):
                delta=choice.get('delta',{})
                if choice.get('finish_reason'):finish[0]=choice['finish_reason']
                # Qwen3 reasoning arrives separately and is not kept in the dialog.
                if delta.get('reasoning_content'):
                    thinking.append(delta['reasoning_content'])
                    if not output and len(thinking)%20==1:self.call_from_thread(display)
                if delta.get('content'):
                    output.append(delta['content'])
                    self.call_from_thread(display)
        think=not self.w('nothink').value
        request={'model':self.s.active[1].stem,'messages':convo,'stream':True,
            'max_tokens':max(1024,min(8192,(self.limit or 4096)//4)) if think else 1024,
            'chat_template_kwargs':{'enable_thinking':think}}
        await asyncio.to_thread(api,'/v1/chat/completions',request,600,receive)
        if output:
            self.dialog=convo+[{'role':'assistant','content':''.join(output)}]
            if finish[0]=='length':self.note('Ответ обрезан по лимиту токенов. Попросите продолжить.')
        elif thinking:
            display()
            self.note(f'Модель потратила лимит {request["max_tokens"]} токенов на размышления. Включите «Без размышлений» или упростите вопрос.')
        else:
            self.note('Нет текста ответа. Проверьте журнал сервера.')
    def on_input_submitted(self,event):
        if event.input.id=='prompt':
            self.run_worker(self.dispatch('send'))
    def on_button_pressed(self,event):
        if event.button.id: self.run_worker(self.dispatch(event.button.id))
    async def dispatch(self,key):
        if key=='fixmodel':
            self.query_one(TabbedContent).active='main'
            return
        if key=='fixcheck':
            self.w('advanced').collapsed=False
            self.w('localok' if self.w('localok').display else 'checks').focus()
            return
        if key=='hidejob':
            try:self.hide_job()
            except ValueError as e:self.note(str(e))
            return
        if key=='killjob':
            self.stop_job()
            return
        if key in jobs.SERVER_KEYS and self.jobs_active():
            self.notify('Идут задания: эта команда перезапустит или остановит модель. Дождитесь их окончания или остановите их.')
            return
        if key in ('cancel','halt','labstop','abortupdate'):
            if self.busy:
                self.action_cancel()
            else:
                self.note('Сейчас нет активной операции')
            return
        if self.busy and key!='stop':
            self.notify('Дождитесь завершения или нажмите F8')
            return
        if self.busy:
            self.action_cancel()
            return
        self.busy=True
        self.operation=key
        self.w('activity').display=True
        self.w('note').display=False
        self.abort.clear()
        # Keys without a button of their own (a choice in a list starts them) name the action here.
        self.activity={'hubfiles':'Файлы модели'}.get(key) or str(self.w(key).label)
        self.problem_message=self.lastmsg
        self.started=time.monotonic()
        self.note('Запуск…')
        self.pulse()
        self.hints()
        label=self.activity
        status='Готово'
        try:
            await asyncio.sleep(.05)
            await self.handle(key)
            if self.abort.is_set():
                status='Остановка'
            elif self.lastmsg.startswith(('Ошибок','Нет успешных','Нет полных','Нет изменений')):
                status='Проверить'
            if self.lastmsg=='Запуск…':
                self.note(label+' · выполнено')
        except Exception as e:
            status='Отменено' if isinstance(e,InterruptedError) else 'Ошибка'
            self.note(str(e) or status)
            if key in ('engine','update','checkengine','checkmodel'):
                self.w('updateinfo').update(self.lastmsg)
        finally:
            self.activity=''
            self.busy=False
            self.operation=None
            if self.w('profile').value!=self.editor_name and isinstance(self.w('profile').value,str):self.load()
            self.w('activity').display=False
            self.w('note').display=True
            self.w('note').update(f'{status} · {self.lastmsg.strip()[:210]}')
            self.hints()
    async def handle(self,key):
        if key=='applyprofile':return await self.apply_profile()
        if key in ('setup','tuneprofile'):return await self.wizard_action(key)
        if key=='problem':return await self.report_problem()
        if key in ('installtools','fixtools'):return await self.install_tools()
        if key=='hubsearch':return await self.hub_search()
        if key=='hubfiles':return await self.hub_files()
        if key=='hubget':return await self.hub_get()
        if key=='addgguf':return await self.add_gguf()
        if key in ('forget','confirmproject','cancelproject','inspectrun','droprun','confirmrun','cancelrun'):return await self.project_action(key)
        if key in ('pin','revisions','remove','keep','erase','duplicates','tolmstudio'):return await self.storage_action(key)
        if key=='browse':
            return await self.browse_folder()
        if key=='runjobs':
            return await self.run_flow()
        if key in ('applyjob','undojob','confirmapply','cancelapply'):
            return await self.apply_action(key)
        if key in ('savebrief','acceptqa'):return await self.brief_action(key)
        if key in ('send','bench','tune','series','experiment','start','restart','describe','clarify','compose'):
            e,m,_=self.selection()
            if not e.is_file() or not m.is_file():
                raise ValueError('Проверьте пути к модели и серверу в settings.json')
        if key in ('send','bench','tune','series','describe','clarify','compose'):
            if key=='send' and not self.w('prompt').value.strip():
                raise ValueError('Введите сообщение')
            if not self.s.alive():
                self.note('Запускаю модель…')
                self.launch(self.selection())
                save(STATE,self.prefs())
            if self.s.active!=self.selection() or self.running_args!=PROFILES[self.s.active[2]]:
                raise ValueError('Примените новый выбор на вкладке «Модель»')
            await self.wait_ready()
        if key in ('describe','clarify','compose'):
            return await self.brief_action(key)
        if key in ('engine','update','checkengine','checkmodel'):
            return await self.run_update(key)
        if key in ('remember','taskfile','runs','jobdir','joblog','diffjob','previewjob'):
            return await self.manage(key)
        if key=='experiment':
            await self.experiment()
        elif key=='fav':
            self.choose_lab(self.selected_lab())
        elif key=='report':
            path=await asyncio.to_thread(exp.export,ROOT)
            self.note('Сохранены HTML и CSV · '+str(path))
            webbrowser.open(path.as_uri())
        elif key=='stop':
            self.s.stop()
            self.tick()
            self.note('Модель выгружена')
        elif key in ('start','restart'):
            sel=self.selection()
            if key=='restart':
                self.s.stop()
            self.launch(sel)
            save(STATE,self.prefs())
            self.note('Модель загружается · ожидаю API')
            await self.wait_ready()
            self.note('Сервер готов · '+sel[1].name)
        elif key=='toolsout':
            if not self.s.alive() or not await asyncio.to_thread(ready):
                raise ValueError('Дождитесь загрузки сервера')
            data=await asyncio.to_thread(api,'/v1/models',None,10)
            model_id=data['data'][0]['id']
            out=ROOT/datetime.now().strftime('Export-%Y%m%d-%H%M%S')
            out.mkdir(exist_ok=True)
            save(out/'opencode.json',{'$schema':'https://opencode.ai/config.json','providers':{'localllm':{
                'name':NAME,'package':'@opencode/ai/providers/openai-compatible',
                'settings':{'baseURL':URL+'/v1'},'models':{model_id:{'name':self.s.active[1].stem}}}},'model':'localllm/'+model_id})
            save(out/'legacy.json',{'$schema':'https://opencode.ai/config.json','provider':{'localllm':{
                'name':NAME,'npm':'@ai-sdk/openai-compatible','options':{'baseURL':URL+'/v1'},
                'models':{model_id:{'name':self.s.active[1].stem}}}},'model':'localllm/'+model_id})
            actual=self.s.proc.args
            if any(any(ch in arg for ch in ('"', '\n','\r','%')) for arg in actual):
                raise ValueError('Неподдерживаемый символ пути для .bat')
            command=' '.join('"'+arg+'"' for arg in actual)
            (out/'run-server.bat').write_text('@echo off\nchcp 65001 >nul\nsetlocal DisableDelayedExpansion\ncd /d "'+str(self.s.active[0].parent)+'" || exit /b 1\n'+command+'\npause\n',encoding='utf8')
            (out/'run-server.sh').write_text('#!/bin/sh\ncd '+shlex.quote(str(self.s.active[0].parent))+' || exit 1\nexec '+shlex.join(actual)+'\n',encoding='utf8',newline='\n')
            self.note('Экспорт в '+str(out))
            system.open_path(out)
        elif key=='shortcuts':
            app=await asyncio.to_thread(desktop.shortcut,NAME,ROOT/'start.bat',NAME+' · менеджер локальной модели')
            chat=await asyncio.to_thread(desktop.shortcut,NAME+' — чат',ROOT/'chat.bat',NAME+' · чат в браузере без терминала')
            self.note(f'На рабочем столе: «{app.stem}» и «{chat.stem}». Чат открывает модель в браузере, закрытие окна её выключает.')
        elif key=='web':
            if not webbrowser.open(URL): raise ValueError('Откройте '+URL)
        elif key=='detect':
            self.detect()
        elif key=='external':
            p=self.foreign
            now=owner()
            if not p or not self.w('confirm').value or p!=now or not p.is_running():
                raise ValueError('Сначала проверьте порт и подтвердите остановку известной сборки')
            p.terminate()
            await asyncio.to_thread(p.wait,6)
            self.detect()
        elif key=='load':
            self.load()
        elif key=='save':
            self.edit()
        elif key=='devices':
            exe=Path(self.val('exe'))
            r=await asyncio.to_thread(subprocess.run,[str(exe),'--list-devices'],cwd=exe.parent,capture_output=True,text=True,errors='replace',timeout=20)
            self.w('detail').update(r.stdout+r.stderr)
            if r.returncode: raise ValueError('Ошибка списка устройств · '+str(r.returncode))
        elif key in ('folder','full'):
            system.open_path(ROOT if key=='folder' else self.s.log or LOGS)
        elif key=='release':
            if not webbrowser.open('https://github.com/ggml-org/llama.cpp/releases'): raise ValueError('Браузер недоступен')
        elif key=='repo':
            if not webbrowser.open('https://huggingface.co/'+updates.repo(Path(self.val('model')))): raise ValueError('Браузер недоступен')
        elif key=='clear':
            self.dialog=[]
            self.w('messages').clear()
        elif key=='csv':
            path=ROOT/datetime.now().strftime('imurd-%Y%m%d-%H%M%S.csv')
            lab.export(path)
            self.note('CSV · '+str(path))
        elif key=='recommend':
            e,m,_=self.selection()
            r=lab.winner(lab.rows(),e,m)
            self.w('profile').value=r[3]
            self.note(f'Выбран {r[3]} · {r[10]} → {r[11]} за {r[13]:.2f} с · примените через Перезапустить')
        elif key=='best':
            e,m,_=self.selection()
            matches=[r for r in history() if r[1:3]==(str(m),str(e)) and PROFILES.get(r[3])==json.loads(r[4])]
            if not matches:
                raise ValueError('Нет замеров для выбранной модели и сборки')
            self.w('profile').value=max(matches,key=lambda row:row[5])[3]
            self.note('Выбран лучший сохранённый профиль · нажмите Перезапустить')
        else:
            if not self.s.alive() or not await asyncio.to_thread(ready):
                raise ValueError('Дождитесь готовности сервера')
            if key in ('series','bench','tune') and self.running_args!=PROFILES[self.s.active[2]]:
                raise ValueError('Параметры изменены · сначала Перезапустить')
            if key=='quick':
                self.show_speed(await asyncio.to_thread(sample,32,self.abort))
            elif key in ('bench','tune'):
                await self.benchmark(key=='tune')
            elif key=='series':
                self.w('errors').update('')
                await self.series()
            elif key=='send':
                await self.chat()
    def on_unmount(self):
        self.closing_app=True
        if hasattr(self,'s'):
            self.abort.set()
            if getattr(self,'job',None):self.job.abort.set()
            self.s.stop()

if __name__=='__main__':
    companions.activate()
    Manager().run()

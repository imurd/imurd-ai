import projects26
import brief27
import desktop27
from textual.widgets import Button, Static, Select, Input, TextArea, Checkbox, RichLog, Collapsible, TabbedContent, ProgressBar
from textual.containers import Vertical, VerticalScroll, Horizontal
from textual.widget import Widget
from pathlib import Path
import time,os,asyncio,subprocess,sys,shutil
import work, core
from console23 import Extras,buttons

PRACTICE='Прочитай AGENTS.md и TASK.md. Добавь в HTML-отчёт сравнение скорости на коротком и длинном входе. Тесты запустит менеджер. Ответь на русском.'
SECTIONS=[('Параметры запуска','profiles'),('Порт, CUDA и экспорт настроек','tools'),('Лаборатория · контекст, кеш и сравнение моделей','laboratory'),('Подбор профиля для кода','code'),('Короткий тест скорости','tests')]
MODES=[('Изменить копию проекта','dev'),('Только проанализировать','read'),('Открыть интерактивный OpenCode','assist')]
def text(s='',**kw):
    return Static(s,markup=False,**kw)
def task_view():
    with VerticalScroll(id='flow'):
        with Vertical(id='form'):
            yield text('1   Выберите проект',classes='heading')
            yield Select([('Свой проект','own'),('Учебный пример L3 · улучшить отчёт лаборатории','demo')],allow_blank=False,id='sourcekind')
            with Vertical(id='custom'):
                yield Select([],id='projects',prompt='Сохранённые проекты')
                with Horizontal():
                    yield Input(id='src',placeholder='Полный путь к папке проекта')
                    yield Button('Обзор…',id='browse')
                    yield Button('Сохранить',id='remember')
                    yield Button('Очистить',id='forget')
                yield from projects26.confirmation()
                yield text('Сохраняются путь, модель и профиль. Выбирайте доверенный проект без секретов.',classes='dim')
            yield text('2   Задание для OpenCode',classes='heading')
            yield Select([(name,str(i)) for i,(name,_,_) in enumerate(brief27.TEMPLATES)],id='template',prompt='Шаблон задания')
            yield TextArea('',id='jobtext',soft_wrap=True)
            yield Checkbox('Продолжить с прошлого запуска',id='continuejob')
            yield text(id='jobs')
            yield from brief27.view()
            with Collapsible(title='Режим, тесты и очередь',id='advanced'):
                yield text('Как работать с копией')
                yield Select(MODES,allow_blank=False,id='access')
                yield text('Проверка после правок',id='testcaption')
                yield Select([('Без тестов','no'),('Docker · unittest','docker'),('На компьютере · unittest','unit'),('На компьютере · pytest','pytest')],allow_blank=False,id='checks')
                yield Checkbox('Разрешаю выполнять тесты из копии на этом компьютере',id='localok')
                yield text('Очередь выполняется в одной копии. Порядок — сверху вниз. При закрытии список сбрасывается.',classes='dim')
                yield buttons(('taskfile','Прочитать TASK.md'),('addjob','Добавить в очередь'),('removejob','Вернуть последнее'))
        with Vertical(id='running'):
            yield text('Выполнение задания',classes='heading')
            yield text(id='phase')
            yield text(id='currentjob')
            yield Button('Прервать выполнение · F8',id='killjob',variant='error')
        with Vertical(id='finished'):
            yield text(id='summary',classes='heading')
            yield text(id='resulthelp')
            yield buttons(('jobdir','Открыть копию'),('diffjob','Посмотреть правки'),('joblog','Ответ агента'),('applyjob','Перенести в проект…'))
            with Vertical(id='applyconfirm'):
                yield text(id='applywarning')
                with Horizontal():
                    yield Button('Отмена',id='cancelapply')
                    yield Button('Перенести правки',id='confirmapply',variant='error')
            yield Button('К заданию',id='backjob')
        yield RichLog(id='jobstatus',wrap=True,max_lines=200)
        with Collapsible(title='Предыдущие запуски',id='past'):
            yield from projects26.history()
    with Vertical(id='goarea'):
        yield text('3   Запустите задачу',classes='heading')
        yield text(id='planhelp')
        yield text(id='nextstep')
        with Horizontal():
            yield Button('Выполнить L3',variant='success',id='runjobs')
            yield Button('Настроить модель',id='fixmodel')
            yield Button('Сменить проверку',id='fixcheck')

class Layout(Extras):
    def init24(self):
        self.init23()
        self.operation=None
        self.tabready=True
        self.drafts={'demo':PRACTICE,'own':''}
        self.lastkind='own'
        self.w('jobtext').show_line_numbers=False
        self.init_projects()
        self.w('projects').display=bool(self.projectdb)
        self.w('access').value='dev'
        self.w('checks').value='no'
        self.w('taskfile').tooltip='Чтобы загрузить TASK.md, очистите редактор.'
        self.w('note').display=False
        self.w('activity').display=False
        self.w('messages').write('Напишите сообщение. Модель загрузится при первой отправке.')
        self.w('engine').display=self.w('update').display=False
        self.w('abortupdate').display=False
        self.w('progress').display=False
        self.w('updateinfo').update('Сначала проверьте версию. Скачивание начнётся только по вашей команде.')
        self.screenjob('form')
        self.refresh_brief()
        self.set_interval(.6,self.hints)
        self.hints()
    def screenjob(self,stage):
        self.stage=stage
        self.pending_apply=None
        self.w('applyconfirm').display=False
        self.w('goarea').display=stage=='form'
        for k in ('form','running','finished'):
            self.w(k).display=k==stage
        self.w('jobstatus').display=stage!='form'
        self.w('past').display=stage!='running'
        self.w('flow').scroll_home(animate=False)
        if stage=='finished':self.list_runs()
        if stage=='form':
            self.hints()
    def hints(self):
        if not self.is_running:return
        if not getattr(self,'tabready',False):return
        w=self.w
        self.project_hints()
        demo=w('sourcekind').value=='demo'
        w('custom').display=not demo
        w('projects').display=bool(self.projectdb)
        mode=w('access').value
        test=w('checks').value if mode=='dev' else 'no'
        local=test in ('unit','pytest')
        w('localok').display=local
        w('checks').display=w('testcaption').display=mode=='dev'
        ready=False
        w('runjobs').label='Выполнить L3' if demo else 'Выполнить задание'
        if mode=='assist':w('runjobs').label='Открыть OpenCode'
        elif mode=='read':w('runjobs').label='Начать анализ'
        if self.queue:
            w('runjobs').label='Выполнить очередь ('+str(len(self.queue))+')'
        w('jobs').display=bool(self.queue)
        w('removejob').disabled=not self.queue or bool(w('jobtext').text.strip())
        # Offered while the last run of this project has edits that were not applied to it.
        previous=None
        if not demo and Path(w('src').value.strip().strip(chr(34))).is_absolute():
            try:previous=work.last_run(Path(w('src').value.strip().strip(chr(34))))
            except OSError:pass
        w('continuejob').display=previous is not None and mode!='assist'
        if previous is None:w('continuejob').value=False
        else:w('continuejob').label=f'Продолжить с прошлого запуска {previous.name[6:8]}.{previous.name[4:6]} {previous.name[9:11]}:{previous.name[11:13]} · его правки ещё не перенесены в проект'
        w('sourcekind').disabled=bool(self.queue) or self.busy
        w('taskfile').disabled=bool(w('jobtext').text.strip())
        w('addjob').disabled=not w('jobtext').text.strip() or mode=='assist'
        w('projects').disabled=w('src').disabled=w('browse').disabled=bool(self.queue)
        w('access').disabled=bool(self.queue)
        w('localok').disabled=not local
        w('stop').display=self.s.alive()
        w('start').display=not self.s.alive()
        w('restart').display=self.s.alive()
        w('quick').display=w('web').display=self.s.alive()
        w('external').display=w('confirm').display=self.foreign is not None
        w('external').disabled=not w('confirm').value
        w('fav').disabled=w('report').disabled=not self.lab_rows
        w('othermodel').display=w('mode').value=='compare'
        w('labstop').display=self.operation=='experiment'
        w('cancel').display=self.operation in ('bench','tune')
        w('halt').display=self.operation=='series'
        w('toolsout').disabled=not self.s.alive()
        w('toolsout').tooltip='Сначала запустите сервер на вкладке «Модель».'
        w('stop').disabled=self.busy
        w('checkmodel').disabled=self.busy or not isinstance(w('model').value,str)
        w('repo').disabled=not isinstance(w('model').value,str)
        w('save').disabled=self.busy
        w('csv').disabled=not self.grid_rows
        w('recommend').disabled=not self.grid_rows
        w('speed').display=self.query_one(TabbedContent).active in ('main','laboratory','code','tests','chat') or (self.query_one(TabbedContent).active=='more' and w('section').value in ('laboratory','code','tests'))
        try:
            sel=self.selection()
            valid=sel[0].is_file() and sel[1].is_file()
        except ValueError:
            sel=None
            valid=False
        different=self.s.alive() and (self.s.active!=sel or self.running_args!=core.PROFILES.get(sel[2] if sel else None))
        w('start').disabled=w('restart').disabled=not valid
        if not valid:
            model='Проверьте путь к llama-server.exe и каталог GGUF в settings.json. Затем нажмите F6.'
        elif different:
            model='Выбор изменён. На вкладке «Модель» нажмите «Применить и перезапустить».'
        else:
            model=f'{sel[1].stem}  ·  {sel[2]}'
        w('selected').update(model)
        w('restart').label='Применить и перезапустить' if different else 'Перезапустить'
        w('planhelp').update(model+'\n'+{'dev':'OpenCode изменит только рабочую копию. ','read':'Анализ копии без правок. ','assist':'Работа в отдельном окне. '}.get(mode,'')+
            {'docker':'Тесты unittest в Docker.','unit':'Локальный unittest.','pytest':'Локальный pytest.','no':'Без автотестов.'}.get(test,''))
        reason=''
        primary='runjobs'
        if not valid or different:
            primary='fixmodel'
        elif not demo and not w('src').value.strip():
            reason='Сначала выберите папку проекта.'
        elif not demo and not Path(w('src').value.strip().strip(chr(34))).is_absolute():
            reason='Вставьте полный путь к папке или нажмите «Обзор…».'
        elif not self.queue and not w('jobtext').text.strip():
            reason='Опишите задачу или загрузите TASK.md в дополнительных настройках.'
        elif self.queue and w('jobtext').text.strip():
            reason='В редакторе есть ещё текст. Добавьте его в очередь или очистите редактор.'
            primary='fixcheck'
        elif local and not w('localok').value:
            reason='Подтвердите локальные тесты в настройках или выберите Docker.'
            primary='fixcheck'
        elif not shutil.which('git') or not shutil.which('opencode'):
            reason='В PATH нужны Git и OpenCode. После установки перезапустите программу.'
        elif test=='docker' and not shutil.which('docker'):
            primary='fixcheck'
            reason='Docker не найден. Выберите другой способ проверки.'
        else:
            ready=True
            reason='Можно запускать. Сервер запустится автоматически.'
        w('nextstep').update(reason)
        w('nextstep').display=bool(reason)
        w('fixcheck').label='Открыть очередь' if self.queue and w('jobtext').text.strip() else 'Настроить проверку'
        for k in ('runjobs','fixmodel','fixcheck'): w(k).display=k==primary
        w('runjobs').disabled=self.busy or not ready
        if self.stage=='running':
            w('currentjob').update(self.lastmsg)
    def feedback(self,msg):
        super().feedback(msg)
        if 'Копир' in msg or 'Git' in msg:self.w('phase').update('Подготовка рабочей копии')
        if 'попытка' in msg:self.w('phase').update(msg)
        if 'проверка' in msg:self.w('phase').update('Проверка изменений')
    def pulse(self):
        if not self.is_running:return
        super().pulse()
        if self.activity:
            self.w('activity').display=True
            self.w('note').display=False
    def my_select(self,event):
        if not getattr(self,'tabready',False):return
        k=event.select.id
        val=event.value
        if not isinstance(val,str):return
        if k=='sourcekind' and val!=self.lastkind:
            self.drafts[self.lastkind]=self.w('jobtext').text
            if self.lastkind=='own':self.ownpath=self.w('src').value
            self.lastkind=val
            self.w('src').value=str(work.BASE/'L3') if val=='demo' else getattr(self,'ownpath','')
            self.w('jobtext').load_text(self.drafts[val])
            self.w('localok').value=False
            self.w('checks').value='docker' if val=='demo' else 'no'
            self.w('access').value='dev'
            self.w('projects').clear()
            if val=='own' and self.w('src').value in self.projectdb:self.w('projects').value=self.w('src').value
        if k=='template':
            name,body,mode=brief27.TEMPLATES[int(val)]
            editor=self.w('jobtext')
            editor.load_text(body if not editor.text.strip() else editor.text.rstrip()+'\n\n'+body)
            self.w('access').value=mode
            self.w('template').clear()
            self.note(f'Шаблон «{name}» · замените <в угловых скобках> на свои детали'+(' · режим «Только проанализировать»' if mode=='read' else ''))
        if k=='section':
            self.w('morepages').current=val
            self.w('note').display=False
        if k in ('exe','backend'):self.w('engine').display=False
        if k=='model':
            self.w('update').display=False
            if not self.busy and not getattr(self,'just_updated',False):
                self.w('progress').display=False
                self.w('updateinfo').update('Проверьте версию выбранного файла.')
            self.w('target').update('Модель для проверки · '+Path(val).name)
        if k=='profile' and not self.busy:
            self.load()
        if k=='access' and val=='dev' and self.w('checks').value=='no':
            self.w('checks').value='docker' if self.lastkind=='demo' else 'no'
        self.call_after_refresh(self.hints)
    async def run_flow(self):
        if self.queue and self.w('jobtext').text.strip():
            raise ValueError('Сначала добавьте текст в очередь или очистите редактор.')
        previous=self.current
        self.jobresult=None
        started=time.monotonic()
        self.w('jobstatus').clear()
        self.w('phase').update('Подготовка модели')
        self.screenjob('running')
        try:
            if self.val('access')=='dev' and self.val('checks')=='docker':
                self.feedback('Проверяю Docker Desktop…')
                try:
                    r=await asyncio.to_thread(subprocess.run,['docker','info','--format','{{.OSType}}'],capture_output=True,text=True,timeout=15)
                    if r.returncode or r.stdout.strip()!='linux':raise ValueError()
                except Exception:
                    self.w('advanced').collapsed=False
                    raise ValueError('Запустите Docker Desktop с Linux-контейнерами или смените проверку в настройках задачи.')
            await self.jobs_run()
            if self.interactive:
                summary,hint='Открыто окно OpenCode','В отдельном окне введите «Выполни LOCALAI_JOB.md».'
            elif self.jobresult=='nochange':
                summary,hint='Агент не изменил файлы','Откройте «Ответ агента»: возможно, он только описал решение или ждал уточнений. Уточните задание и запустите снова.'
            elif self.val('access')=='read':
                summary,hint='Анализ завершён','Ответ агента ниже. Исходный проект не изменялся.'
            else:
                summary='Задание завершено · '+('тесты прошли' if self.val('checks')!='no' else 'без тестов')
                hint=('Проверьте правки. Исходный проект пока не изменён: «Перенести в проект…» применит правки, и следующее задание продолжит с них.'
                    if self.val('sourcekind')=='own' else 'Посмотрите ответ агента и проверьте правки. Учебный пример не изменяется.')
            self.w('summary').update(summary)
            self.w('resulthelp').update(hint)
            if not self.interactive:
                logs=sorted(self.current.parent.glob('*-agent.log'),key=lambda p:p.stat().st_mtime)
                if logs:self.w('jobstatus').write(logs[-1].read_text(encoding='utf8',errors='replace')[-3500:])
        except Exception as e:
            self.w('summary').update('Задание остановлено' if isinstance(e,InterruptedError) else 'Не удалось завершить задание')
            self.w('resulthelp').update(str(e))
            raise
        finally:
            has=self.current is not None and previous!=self.current
            self.w('jobdir').display=self.w('diffjob').display=has
            self.w('joblog').display=has and bool(list(self.current.parent.glob('*-agent.log')))
            self.w('applyjob').display=has and self.val('sourcekind')=='own' and self.val('access')!='read'
            self.screenjob('finished')
            # A job takes minutes: tell the user even when the window is in the background.
            if time.monotonic()-started>20 and not self.interactive:
                desktop27.toast(core.NAME+' · '+str(self.w('summary').content),str(self.w('resulthelp').content))
                self.bell()
    async def apply_action(self,key):
        w=self.w
        token=self.pending_apply
        self.pending_apply=None
        w('applyconfirm').display=False
        if key=='cancelapply':
            self.note('Перенос отменён. Исходный проект не изменён.')
            return
        if self.interactive is not None:raise ValueError('Сначала закройте окно OpenCode.')
        if not self.current:raise ValueError('Нет запуска для переноса.')
        root=self.current.parent
        if key=='applyjob':
            source,stats=await asyncio.to_thread(work.apply_patch,root,True)
            self.pending_apply=(root,(root/'changes.patch').read_bytes())
            w('applywarning').update(f'Изменить файлы в {source}?\n{stats.strip()}\nОтменить перенос можно только вручную: через Git исходного проекта или резервную копию.')
            w('applyconfirm').display=True
            self.call_after_refresh(w('cancelapply').focus)
            self.note('Проверка прошла. Подтвердите перенос.')
            return
        if not token or token[0]!=root:raise ValueError('Запуск изменился. Повторите перенос.')
        await asyncio.to_thread(work.changes,self.current)
        if (root/'changes.patch').read_bytes()!=token[1]:raise ValueError('Правки в копии изменились. Повторите перенос.')
        source,_=await asyncio.to_thread(work.apply_patch,root)
        w('applyjob').display=False
        w('resulthelp').update('Правки перенесены в '+str(source)+'. Следующее задание начнётся с них.')
        self.note('Правки перенесены в '+str(source))
    async def browse_folder(self):
        path=await asyncio.to_thread(desktop27.pick_folder,'Выберите папку проекта',self.w('src').value.strip())
        if path:
            self.w('src').value=str(Path(path))
            projects26.remember_last(Path(path))
        self.note('Выбрана папка '+path if path else 'Выбор отменён')

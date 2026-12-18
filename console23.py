import projects26
import replace24
import asyncio,json,time,os,subprocess,re
from pathlib import Path
from textual.widgets import Static,Button,Input,Select,TextArea,Checkbox,RichLog
from textual.containers import Horizontal,VerticalScroll
import work,core,updates,lab,hardware,desktop27

def buttons(*rows):
    return Horizontal(*(Button(txt,id=k,variant='success' if k in ('runjobs','addjob') else 'default') for k,txt in rows))
class Extras:
    def init23(self):
        self.activity=''
        self.started=0
        self.lastmsg=''
        self.projectdb=json.loads(work.PREF.read_text(encoding='utf8')) if work.PREF.exists() else {}
        self.queue=[]
        self.current=next(iter(sorted(work.RUNS.glob('*/project'),reverse=True)),None)
        self.interactive=None
        self.w('projects').set_options([(k,k) for k in self.projectdb])
        self.set_interval(.25,self.pulse)
    def pulse(self):
        if self.activity:
            secs=int(time.monotonic()-self.started)
            self.w('activity').update(f'{"◐◓◑◒"[int(time.monotonic()*4)%4]}  {self.activity} · {secs//60:02}:{secs%60:02}  ·  {self.lastmsg}')
        if self.interactive is not None and self.interactive.poll()!=None:
            self.interactive=None
            self.note('Окно OpenCode закрыто · нажмите «Посмотреть правки» для проверки')
    def feedback(self,msg):
        self.note('OpenCode работает' if ' · журнал ' in msg else msg)
        if ' · журнал ' not in msg:self.w('jobstatus').write(msg)
    def show_projects(self,path):
        projects26.remember_last(path)
        self.projectdb[str(path)]=self.prefs()
        core.save(work.PREF,self.projectdb)
        self.w('projects').set_options([(k,k) for k in self.projectdb])
        self.w('projects').value=str(path)
    def queue_line(self):
        self.w('jobs').update(' · '.join(f'{i+1}. {s[:38]}' for i,s in enumerate(self.queue)) or 'Очередь пуста · «Запуск» выполнит текст редактора')
    def srcpath(self):
        path=Path(self.w('src').value.strip().strip('"')).expanduser()
        if not path.is_absolute() or not path.is_dir():
            raise ValueError('Укажите полный путь к папке проекта')
        return path.resolve()
    async def manage(self,key):
        if key=='remember':
            self.show_projects(self.srcpath())
            self.note('Путь, сборка, модель и профиль сохранены')
        elif key=='taskfile':
            text=(self.srcpath()/'TASK.md').read_text(encoding='utf-8-sig')
            self.w('jobtext').load_text(text)
            self.note('TASK.md загружен в редактор')
        elif key=='addjob':
            source=self.srcpath()
            task=self.w('jobtext').text.strip()
            if not task:
                raise ValueError('Пустая задача')
            if self.queue and source!=self.queued_source:
                raise ValueError('Очередь принадлежит другому проекту')
            self.queued_source=source
            self.queue.append(task)
            self.w('jobtext').load_text('')
            self.queue_line()
        elif key=='removejob':
            if self.queue:
                self.w('jobtext').load_text(self.queue.pop())
            self.queue_line()
        elif key=='runs':
            work.RUNS.mkdir(exist_ok=True)
            os.startfile(str(work.RUNS))
        elif key in ('jobdir','joblog','diffjob'):
            if not self.current:
                raise ValueError('Ещё нет запусков')
            if key=='jobdir':
                os.startfile(str(self.current))
            elif key=='joblog':
                logs=list(self.current.parent.glob('*-agent.log'))
                if not logs:
                    raise ValueError('Нет журнала автоматических заданий')
                os.startfile(str(max(logs,key=lambda p:p.stat().st_mtime)))
            else:
                self.feedback(await asyncio.to_thread(work.changes,self.current) or 'Нет изменений')
                if desktop27.open_in_vscode(self.current):
                    self.note('Копия открыта в VS Code · правки во вкладке Source Control')
                elif os.name=='nt':
                    subprocess.Popen(['notepad.exe',str(self.current.parent/'changes.patch')])
        elif key=='runjobs':
            await self.jobs_run()
    async def jobs_run(self):
        mode=self.val('access')
        test=self.val('checks')
        if self.interactive is not None:
            raise ValueError('Закройте интерактивный OpenCode')
        if mode=='dev' and test in ('unit','pytest') and not self.w('localok').value:
            raise ValueError('Для локальных тестов нужно отметить разрешение или выбрать Docker')
        src=self.srcpath()
        if self.queue and self.queued_source!=src:
            raise ValueError('Верните проект очереди')
        tasks=self.queue.copy() or [self.w('jobtext').text.strip()]
        if not tasks[0] or (mode=='assist' and len(tasks)>1):
            raise ValueError('Введите задание. В интерактивном режиме доступно одно задание.')
        if not self.s.alive():
            self.feedback('Запуск llama.cpp…')
            self.launch(self.selection())
        if self.s.active!=self.selection() or self.running_args!=core.PROFILES[self.s.active[2]]:
            raise ValueError('Выбор изменён · сначала примените настройки на вкладке «Модель»')
        await self.wait_ready()
        ctx=await asyncio.to_thread(lab.context)
        if ctx<1024:
            raise ValueError('Не удалось получить окно модели')
        model=(await asyncio.to_thread(core.api,'/v1/models',None,8))['data'][0]['id']
        report=lambda msg:self.call_from_thread(self.feedback,msg)
        agents=self.w('brief').text if self.val('sourcekind')=='own' else ''
        previous=work.last_run(src) if self.w('continuejob').value and self.w('continuejob').display else None
        if previous:
            done=(previous/'1-task.md').read_text(encoding='utf8',errors='replace').strip()[:1500] if (previous/'1-task.md').exists() else ''
            tasks[0]='Это продолжение работы. Изменения прошлого задания уже есть в коде.\nПрошлое задание:\n'+done+'\n\nНовое задание:\n'+tasks[0]
        self.current=await asyncio.to_thread(work.prepare,src,model,core.URL,ctx,mode,tasks[0],report,test,agents,previous)
        if self.abort.is_set():
            raise InterruptedError()
        if self.val('sourcekind')=='own':projects26.remember_last(src)
        self.feedback('Папка · '+str(self.current))
        if mode=='assist':
            self.interactive=subprocess.Popen(work.command(True),cwd=self.current,env=work.environment(self.current),creationflags=getattr(subprocess,'CREATE_NEW_CONSOLE',0))
            self.feedback('В новом окне введите «Выполни LOCALAI_JOB.md». Затем закройте OpenCode и нажмите «Посмотреть правки».')
            return
        unchanged=0
        try:
            for i,task in enumerate(tasks,1):
                self.feedback(f'{i}/{len(tasks)} · {task[:70]}')
                result=await asyncio.to_thread(work.run_job,self.current,task,i,mode,test,self.abort,report)
                unchanged+=result.startswith(work.NOCHANGE)
                self.feedback(result)
                if self.queue:
                    self.queue.pop(0)
                    self.queue_line()
        finally:
            diff=await asyncio.to_thread(work.changes,self.current)
            self.w('jobstatus').write(diff or 'Без изменений')
        self.jobresult='nochange' if unchanged else 'ok'
        if unchanged:
            self.note(f'Нет изменений · заданий без правок {unchanged} из {len(tasks)} · откройте «Ответ агента»')
        else:
            self.note(f'Завершено · {len(tasks)} · {result} · см. История')
    def update_event(self,text):
        self.note(text)
        self.w('updateinfo').update(text)
        m=re.match(r'([0-9.]+)%',text)
        if m:
            self.w('progress').update(total=100,progress=float(m[1]))
    async def update23(self,key):
        w=self.w
        for k in ('checkmodel','checkengine','model','exe','profile','backend'):w(k).disabled=True
        w('progress').display=w('abortupdate').display=True
        w('update').display=w('engine').display=False
        try:
            await self.transfer(key)
        except Exception:
            w('progress').display=w('update').display=w('engine').display=False
            raise
        finally:
            for k in ('checkmodel','checkengine','model','exe','profile','backend'):w(k).disabled=False
            w('abortupdate').display=False
    async def transfer(self,key):
        self.w('progress').update(total=None,progress=0)
        self.update_event('Запрос метаданных…')
        def report(text):
            if self.abort.is_set():
                raise InterruptedError('Загрузка отменена')
            self.call_from_thread(self.update_event,text)
        if key=='checkmodel':
            name,snap,rel,rev,digest,size=await asyncio.to_thread(updates.model_meta,Path(self.val('model')))
            self.model_offer=(name,snap,rel,rev,digest,size)
            self.update_event(f'{name} · {snap.name[:9]} → {rev[:9]} · {size/2**30:.2f} GiB · '+('обновление не требуется' if snap.name==rev else 'после проверки запуска прежний GGUF будет удалён'))
            self.w('update').label='Проверить SHA-256' if snap.name==rev else f'Заменить модель · {size/2**30:.2f} GiB'
            self.w('update').display=True
        elif key=='checkengine':
            if self.hw is None:self.hw=await asyncio.to_thread(hardware.detect)
            backend=self.val('backend')
            if backend=='auto':backend=hardware.choose(self.hw)[0]
            tag,assets,binary,runtime=await asyncio.to_thread(updates.engine_meta,backend)
            self.engine_offer=(tag,assets,binary,runtime)
            exe=Path(self.w('exe').value) if isinstance(self.w('exe').value,str) else core.ROOT/'none'
            current=hardware.build_backend(exe.parent)
            # Another backend goes to its own folder: DLLs of different backends must not mix.
            self.engine_mode='replace' if current==backend else 'install'
            # Marks written before 2.7 hold only the tag of a CUDA 12 build.
            marks={f'{tag}-{backend}'}|({tag} if backend=='cuda-12.4' else set())
            target=core.ROOT/'versions'/f'{tag}-{backend}'
            if self.engine_mode=='replace':installed=replace24.tag_for(exe) in marks
            else:installed=exe==target/'llama-server.exe'
            self.w('engine').label='Заменить сборку' if self.engine_mode=='replace' else 'Установить сборку'
            self.w('engine').display=not installed
            size=sum(assets[k]['size'] for k in (binary,runtime) if k)
            where='замена в '+str(exe.parent) if self.engine_mode=='replace' else 'установка в '+str(target)
            self.update_event(f'{tag} · {hardware.BACKENDS[backend]} · {size/2**20:.1f} MiB · '+('уже установлено' if installed else where))
        else:
            await replace24.apply(self,key,report)
        if self.abort.is_set() and key.startswith('check'): raise InterruptedError('Отменено')
        self.w('progress').update(total=100,progress=100)
        self.w('progress').display=False

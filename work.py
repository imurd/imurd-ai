"""Project copies and command execution. The source changes only through apply_patch after confirmation."""
import fnmatch,json,os,re,shutil,subprocess,sys,time,uuid
from pathlib import Path
from datetime import datetime
import psutil
import children

BASE=Path(__file__).resolve().parent
RUNS=BASE/'jobs'
PREF=BASE/'projects.json'
MODES={'read':'Анализ','assist':'Интерактивно','dev':'Разработка','docker':'Авто · тесты Docker'}
SKIP={'.git','.hg','.svn','.venv','venv','node_modules','__pycache__','.mypy_cache','.pytest_cache','.ruff_cache','.opencode','.claude','.agents','.ssh','.aws','.vscode','.idea','.tox'}
# Build output and tool folders. Only skipped at the project root: app/models or src/build are usually source code.
ROOT_SKIP={'logs','jobs','versions','dist','build','target'}
EXCLUDE={'opencode.json','opencode.jsonc','state.json','projects.json','credentials.json','secrets.json','id_rsa','id_ed25519','localai_job.md'}
NOCHANGE='Агент не изменил файлы'
# OpenCode reads config, skills and instructions from these paths of the project folder: written by the agent they
# would change its rights or behaviour. They never leave the copy, the agent may not write them, and AGENTS.md keeps
# the list of protected files.
CONFIG=['opencode.json','opencode.jsonc','.opencode/','.claude/','.agents/']
GUARDED=[*CONFIG,'AGENTS.md']
NOPATCH=[':!'+p.rstrip('/') for p in [*CONFIG,'LOCALAI_JOB.md']]
def copy_sources(src,dst):
    src=src.resolve()
    if not src.is_dir() or src.parent==src or src==Path.home() or src==BASE or src in BASE.parents or src==RUNS:
        raise ValueError('Выберите отдельный каталог проекта')
    if src in dst.resolve().parents:
        raise ValueError('Папка запуска находится внутри источника')
    dst.mkdir(parents=True)
    total=count=0
    for folder,dirs,files in os.walk(src):
        path=Path(folder)
        dirs[:]=[d for d in dirs if d.lower() not in SKIP and not (path==src and d.lower() in ROOT_SKIP) and not (path/d).is_symlink() and not getattr(os.path,'isjunction',lambda _:False)(path/d)]
        for name in files:
            f=path/name
            if name.lower() in EXCLUDE or name.lower().startswith('.env') or f.suffix.lower() in {'.log','.db','.sqlite','.sqlite3','.pem','.key','.pfx','.gguf','.safetensors','.pt','.pth','.onnx','.dll','.exe','.zip','.pyc'} or f.is_symlink() or not f.is_file():
                continue
            count+=1
            total+=f.stat().st_size
            if count>20000 or total>512*1024*1024:
                raise ValueError('Копия превышает 512 MiB или 20000 файлов. Выберите подкаталог.')
            dest=dst/f.relative_to(src)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dest)
    return count

# Exact commands: arguments such as --basetemp or -p would let the test runner delete folders or load any module.
TESTS={'unit':[f'{py} -m unittest{tail}' for py in ('python','py') for tail in ('',' -v',' discover',' discover -v')],
    'pytest':[f'{py}pytest{tail}' for py in ('python -m ','py -m ','') for tail in ('',' -q',' -x',' -x -q')]}
def test_commands(mode,test):
    """Commands the agent may run itself. Only with local tests the user has allowed: they execute project code."""
    return TESTS.get(test,[]) if mode=='dev' else []

def protected(agents_md):
    """Paths and masks in backticks from the 'Нельзя' section of AGENTS.md: the agent must not change them."""
    out=[]
    section=False
    for line in agents_md.splitlines():
        if line.startswith('#'):
            section=bool(re.match(r'#+\s*(Нельзя|Не трогать|Запрещено|Do not)',line,re.I))
            continue
        if section:
            for item in re.findall(r'`([^`\s]+)`',line):
                if ('/' in item or '.' in item or '*' in item) and '..' not in item and not item.startswith(('/','\\')) and ':' not in item:
                    out.append(item.removeprefix('./'))
    return list(dict.fromkeys(out))

def project_python(root):
    """Interpreter for local tests: the project's own virtual environment has its dependencies and pytest.
    Then the system python; the one of this program is the last resort, it has only Textual and psutil."""
    try:source=Path((root/'source.txt').read_text(encoding='utf8').strip())
    except OSError:source=None
    for venv in ('.venv','venv','env'):
        exe=source/venv/'Scripts'/'python.exe' if source else None
        if exe and exe.is_file():return str(exe)
    system=shutil.which('python')
    # The Microsoft Store alias in WindowsApps opens the Store instead of running Python.
    if system and 'windowsapps' not in system.lower():return system
    return sys.executable

def touched_protected(folder,patterns):
    """Changed files of the copy that match a protected path or mask."""
    if not patterns:return []
    names=git(folder,'-c','core.quotePath=false','status','--porcelain','--untracked-files=all').decode(errors='replace').splitlines()
    files=[n[3:].split(' -> ')[-1].strip('"') for n in names]
    return matching(files,patterns)

def matching(files,patterns):
    hit=lambda f,p:fnmatch.fnmatch(f,p) or f==p.rstrip('/') or f.startswith(p.rstrip('/')+'/')
    return [f for f in files if any(hit(f,p) for p in patterns)]

def guarded(folder):
    """Files the agent must not change: the protected paths of AGENTS.md as it was at the baseline, AGENTS.md itself
    and the OpenCode config. The baseline version counts: the agent could have removed the 'Нельзя' section."""
    try:agents=git(folder,'show','baseline:AGENTS.md').decode('utf8',errors='replace')
    except ValueError:agents=''
    return [*GUARDED,*protected(agents)]

def config_written(folder):
    """OpenCode config files in the copy other than ours. The copy never gets them from the source, so the agent wrote
    them. Checked on disk: a .gitignore of the project could hide them from git status."""
    return [name for name in ('opencode.json','opencode.jsonc','.opencode','.claude','.agents') if (folder/name).exists()]

def settings(model,url,ctx,mode,test='no',locked=()):
    access='ask' if mode=='assist' else 'deny' if mode=='read' else 'allow'
    rules=[dict(action=k,resource='*',effect=v) for k,v in [
        ('external_directory','deny'),('edit',access),('shell','ask' if mode=='assist' else 'deny'),
        ('webfetch','deny'),('websearch','deny'),('subagent','deny')]]
    # Later rules override earlier ones, as with the protected files below.
    for command in test_commands(mode,test):
        rules.append(dict(action='shell',resource=command,effect='allow'))
    for name in [*GUARDED,'LOCALAI_JOB.md','.git/',*locked]:
        rules.append(dict(action='edit',resource=name,effect='deny'))
        if name.endswith('/'):rules.append(dict(action='edit',resource=name+'*',effect='deny'))
    return {'providers':{'localllm':{'name':'Local Qwen','package':'@opencode/ai/providers/openai-compatible',
        'settings':{'baseURL':url+'/v1'},'models':{model:{'name':f'Local · {ctx}','limit':{'context':ctx,'output':min(16384,ctx//4)}}}}},
        'model':'localllm/'+model,'compaction':{'auto':True},
        'policies':[dict(action='provider.use',resource=k,effect=v) for k,v in [('*','deny'),('localllm','allow')]],'permissions':rules}

def git(folder,*args):
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    p=subprocess.run(['git','-c','core.hooksPath='+str(folder.parent/'no-hooks'),'-c','core.autocrlf=false','-c','core.quotePath=false',*args],
        cwd=folder,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
    if p.returncode:
        raise ValueError(p.stderr.decode(errors='replace')[-800:])
    return p.stdout

def last_run(source):
    """Latest run of this project with edits that were not applied to it. A continuation starts from them."""
    target=str(Path(source).resolve()).lower()
    for root in sorted(RUNS.glob('*/source.txt'),reverse=True):
        root=root.parent
        try:
            if str(Path((root/'source.txt').read_text(encoding='utf8').strip()).resolve()).lower()!=target:continue
        except OSError:continue
        if (root/'applied.txt').exists() or not (root/'project').is_dir():return None
        patch=root/'changes.patch'
        return root if patch.exists() and patch.stat().st_size else None
    return None

def prune(applied_days=7,any_days=30):
    """Removes old project copies; patch, answers and status of each run stay. A copy is up to 512 MiB."""
    now=time.time()
    removed=0
    for root in RUNS.glob('*/project'):
        try:
            age=(now-root.parent.stat().st_mtime)/86400
            if age>any_days or (age>applied_days and (root.parent/'applied.txt').exists()):
                # Git marks its objects read-only; rmtree cannot delete them on Windows without this.
                shutil.rmtree(root,onexc=lambda f,p,e:(os.chmod(p,0o666),f(p)))
                removed+=1
        except OSError:continue
    return removed

def prepare(source,model,url,ctx,mode,task,report,test='no',agents='',previous=None):
    if not shutil.which('git'):
        raise ValueError('Нужен Git в PATH')
    if not shutil.which('opencode'):
        raise ValueError('OpenCode не найден в PATH')
    root=RUNS/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    folder=root/'project'
    report('Копирование исходников…')
    count=copy_sources(source,folder)
    report(f'{count} файлов · подготовка Git')
    locked=protected((folder/'AGENTS.md').read_text(encoding='utf8',errors='replace')) if (folder/'AGENTS.md').exists() else []
    if agents.strip() and not locked:locked=protected(agents)
    # Outside the copy: the agent can neither read nor change it. environment() points OpenCode to it.
    (root/'opencode.json').write_text(json.dumps(settings(model,url,ctx,mode,test,locked),ensure_ascii=False,indent=2),encoding='utf8')
    (folder/'LOCALAI_JOB.md').write_text(task,encoding='utf8')
    # A generated AGENTS.md is part of the baseline: the agent reads it, the patch never carries it.
    if agents.strip() and not (folder/'AGENTS.md').exists():
        (folder/'AGENTS.md').write_text(agents,encoding='utf8')
    git(folder,'init','-q','-b','baseline')
    git(folder,'add','-f','--','.')
    git(folder,'-c','user.name=imurd AI','-c','user.email=local@localhost','commit','--no-gpg-sign','-qm','Baseline')
    git(folder,'checkout','-qb','localai/task')
    if previous:
        # Edits of the previous run become one commit on top of the baseline: the new patch carries both runs.
        report('Переношу правки прошлого запуска…')
        changes(previous/'project')
        (root/'previous.patch').write_bytes((previous/'changes.patch').read_bytes())
        try:git(folder,'apply','--index','--whitespace=nowarn',str(root/'previous.patch'))
        except ValueError as e:raise ValueError('Правки прошлого запуска не накладываются: исходник изменился. Запустите без продолжения.\n'+str(e)) from e
        git(folder,'-c','user.name=imurd AI','-c','user.email=local@localhost','commit','--no-gpg-sign','-qm','Previous run '+previous.name)
        (root/'continued.txt').write_text(previous.name,encoding='utf8')
    (root/'source.txt').write_text(str(source),encoding='utf8')
    return folder

def changes(folder):
    git(folder,'add','-A','--','.')
    stats=git(folder,'diff','--cached','--stat','baseline','--','.',*NOPATCH)
    patch=git(folder,'diff','--cached','--binary','--no-ext-diff','baseline','--','.',*NOPATCH)
    (folder.parent/'changes.patch').write_bytes(patch)
    (folder.parent/'changes.txt').write_bytes(stats)
    return stats.decode(errors='replace')

def snapshot(folder):
    git(folder,'add','-A','--','.',*NOPATCH)
    return git(folder,'write-tree').strip()

def check_apply(root):
    """Source folder of a finished run and its patch. Refuses copies of runs and empty patches."""
    source=Path((root/'source.txt').read_text(encoding='utf8').strip())
    if not source.is_absolute() or not source.is_dir():
        raise ValueError('Исходная папка не найдена: '+str(source))
    if source.resolve().is_relative_to(RUNS.resolve()):
        raise ValueError('Копии запусков не изменяются.')
    changes(root/'project')
    patch=root/'changes.patch'
    if not patch.read_bytes().strip():
        raise ValueError('В копии нет изменений для переноса.')
    # Checked here, not only after the run: interactive runs and failed jobs reach the apply button too.
    names=git(root/'project','diff','--cached','--name-only','baseline','--','.',*NOPATCH).decode('utf8',errors='replace').splitlines()
    broken=matching(names,guarded(root/'project'))
    if broken:
        raise ValueError('Правки затрагивают защищённые файлы (раздел «Нельзя» AGENTS.md или сам AGENTS.md): '+', '.join(broken[:8])+
            '. Перенос запрещён. Если эти изменения нужны, внесите их вручную.')
    return source.resolve(),patch

def apply_patch(root,check_only=False):
    source,patch=check_apply(root)
    # Paths in the patch are relative to the project folder, so git must not find a repository above it.
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env['GIT_CEILING_DIRECTORIES']=str(source.parent)
    args=['git','-c','core.autocrlf=false','apply','--whitespace=nowarn']
    for extra in [['--check']]+([] if check_only else [[]]):
        p=subprocess.run(args+extra+[str(patch)],cwd=source,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
        if p.returncode:
            raise ValueError('Правки не переносятся: исходник изменился после копирования или файлы уже существуют.\n'+p.stderr.decode(errors='replace')[-600:])
    if not check_only:
        (root/'applied.txt').write_text(datetime.now().isoformat(timespec='seconds')+'\n'+str(source),encoding='utf8')
    return source,(root/'changes.txt').read_text(encoding='utf8',errors='replace')

def command(interactive=False,mode='dev'):
    binary=shutil.which('opencode')
    if not binary:
        raise ValueError('Не найден opencode')
    goal=('Analyze the project and answer. Do not modify files.' if mode=='read' else
        'Complete the task by creating or editing files in this folder, not just describing the changes.')
    # OpenCode 2 otherwise talks to its background service, which works in its own folder with the global
    # config: the copy, opencode.json and its permissions would not apply. A fixed title skips a model request.
    args=['--standalone'] if interactive else ['run','--standalone','--title','imurd AI job','Read LOCALAI_JOB.md and AGENTS.md if present. '+goal+
        ' Do not ask clarifying questions: nobody can answer them in this run. If something is unclear, choose a reasonable option, state it and continue. Reply in Russian.']
    if os.name=='nt' and binary.lower().endswith(('.cmd','.bat')):
        return ['cmd.exe','/d','/c','call',binary,*args]
    return [binary,*args]

def stop_tree(proc):
    try:
        root=psutil.Process(proc.pid)
        kids=root.children(recursive=True)
        for p in kids+[root]:
            try:p.terminate()
            except psutil.Error:pass
        for p in psutil.wait_procs(kids+[root],timeout=2)[1]:
            try:p.kill()
            except psutil.Error:pass
    except psutil.Error:pass

def environment(folder):
    env=os.environ.copy()
    for k in [k for k in env if k.startswith(('OPENCODE_','LAB_'))]:
        env.pop(k,None)
    # OpenCode otherwise merges the user's global config, AGENTS.md and skills from ~/.config/opencode, ~/.claude and
    # ~/.agents into every run: other models, plugins, MCP servers and instructions. An empty home of the run replaces
    # them; the project folder (the copy) still supplies its AGENTS.md.
    home=folder.parent/'opencode-home'
    home.mkdir(exist_ok=True)
    # OpenCode takes its project folder from PWD when set (Git Bash, MSYS). It must be the copy, not the caller's folder.
    env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1',PWD=str(folder),OPENCODE_CONFIG=str(folder.parent/'opencode.json'),
        XDG_CONFIG_HOME=str(home),OPENCODE_TEST_HOME=str(home),OPENCODE_DISABLE_AUTOUPDATE='1')
    return env

def execute(args,folder,log,abort,report,timeout=1800):
    env=environment(folder)
    with log.open('wb') as out:
        proc=subprocess.Popen(args,cwd=folder,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT)
        children.bind(proc)
        start=time.monotonic()
        last=0
        while proc.poll() is None:
            if abort.wait(.25) or time.monotonic()-start>timeout:
                stop_tree(proc)
                raise InterruptedError('Остановлено или превышен тайм-аут')
            if log.stat().st_size!=last:
                last=log.stat().st_size
                report(f'{log.stem} · журнал {last} байт')
    return proc.returncode,log.read_bytes()[-4500:].decode(errors='replace')

def run_job(folder,task,idx,mode,test,abort,report,stats=None):
    """stats, when given, receives the number of attempts and whether the tests passed (missing: not run)."""
    stats={} if stats is None else stats
    if mode=='read':
        test='no'
    elif mode=='docker':
        test='docker'
    if test=='docker' and not shutil.which('docker'):
        raise ValueError('Не найден Docker')
    if test=='docker' and dependencies(folder):
        raise ValueError('Проверка в Docker работает только для Python-проектов без внешних зависимостей: у контейнера нет сети, '
            'зависимости из '+dependencies(folder)+' не установить. Выберите «На компьютере · unittest/pytest».')
    root=folder.parent
    (root/f'{idx}-task.md').write_text(task,encoding='utf8')
    before=snapshot(folder)
    locked=guarded(folder)
    allowed=test_commands(mode,test)
    if allowed:
        task+='\n\nТесты можно запускать самостоятельно: '+', '.join(c.rstrip('*') for c in allowed[:1])+'. Другие команды запрещены.'
    message=task
    for attempt in range(1,4):
        if abort.is_set():
            raise InterruptedError('Остановлено')
        stats['attempts']=attempt
        job=folder/'LOCALAI_JOB.md'
        if job.is_symlink():
            raise ValueError('Неожиданная ссылка на задание')
        job.write_text(message,encoding='utf8')
        report(f'Задача {idx} · попытка {attempt}/3 · OpenCode')
        code,answer=execute(command(mode=mode),folder,root/f'{idx}-{attempt}-agent.log',abort,report)
        if code:
            raise ValueError(f'OpenCode завершился с кодом {code} · '+answer[-400:])
        written=config_written(folder)
        if written:
            raise ValueError('Агент создал файлы настроек OpenCode: '+', '.join(written)+'. Задание остановлено, перенос этих файлов невозможен.')
        broken=touched_protected(folder,locked)
        if broken:
            raise ValueError('Агент изменил файлы из раздела «Нельзя» AGENTS.md: '+', '.join(broken[:8]))
        if not answer.strip():
            raise ValueError('OpenCode завершился без ответа. Проверьте журнал задания.')
        if mode!='read' and snapshot(folder)==before:
            return NOCHANGE+' · проверьте ответ агента'
        if test=='no':
            return 'Ответ получен · тесты выключены'
        report(f'Задача {idx} · проверка {test}')
        if test=='docker':
            name='localai-'+uuid.uuid4().hex[:10]
            args=['docker','run','--rm','--name',name,'--network','none','--read-only','--cap-drop=ALL',
                '--security-opt=no-new-privileges','--pids-limit','96','--memory','768m','--cpus','2','--tmpfs','/tmp',
                '--mount',f'type=bind,source={folder.resolve()},target=/work,readonly','-w','/work',
                'python:3.12-slim','python','-B','-m','unittest','discover','-v']
        else:
            args=[project_python(root),'-B','-m']+(['pytest','-q','-p','no:cacheprovider'] if test=='pytest' else ['unittest','discover','-v'])
        try:
            code,output=execute(args,folder,root/f'{idx}-{attempt}-tests.log',abort,report,600)
        except InterruptedError:
            if test=='docker':
                subprocess.run(['docker','stop',name],capture_output=True,timeout=20)
            raise
        if code in (125,126,127) and test=='docker':
            raise ValueError('Ошибка Docker · '+output[-400:])
        # Exit code 5: neither unittest nor pytest found tests. Retrying cannot fix that.
        if code==5 or 'Ran 0 tests' in output or 'no tests ran' in output:
            return 'Тестов в проекте нет · правки не проверены'
        if not code:
            stats['tests']=True
            return 'Тесты прошли · '+output.strip()[-120:]
        stats['tests']=False
        message=task+'\n\nПоправь реализацию с учётом вывода тестов. Не изменяй проверки.\n'+output
    raise ValueError('После трёх попыток проверки не прошли. Задание остановлено, следующие задания очереди продолжатся.')

def dependencies(folder):
    """File that lists third-party packages of the project, or ''."""
    req=folder/'requirements.txt'
    if req.is_file() and any(l.strip() and not l.strip().startswith('#') for l in req.read_text(encoding='utf8',errors='replace').splitlines()):
        return 'requirements.txt'
    for name in ('package.json','Pipfile','poetry.lock'):
        if (folder/name).is_file():return name
    py=folder/'pyproject.toml'
    if py.is_file() and re.search(r'^\s*dependencies\s*=\s*\[\s*["\']',py.read_text(encoding='utf8',errors='replace'),re.M):
        return 'pyproject.toml'
    return ''

"""Project copies and command execution for LocalAI. Never apply changes to the source."""
import json,os,shutil,subprocess,sys,time,uuid
from pathlib import Path
from datetime import datetime
import psutil

BASE=Path(__file__).resolve().parent
RUNS=BASE/'jobs'
PREF=BASE/'projects.json'
MODES={'read':'Анализ','assist':'Интерактивно','dev':'Разработка','docker':'Авто · тесты Docker'}
SKIP={'.git','.hg','.svn','.venv','venv','node_modules','__pycache__','.mypy_cache','.pytest_cache','.ruff_cache','logs','jobs','models','versions','dist','build','.opencode','.ssh','.aws','.vscode','.idea','target','.tox'}
EXCLUDE={'opencode.json','opencode.jsonc','state.json','projects.json','credentials.json','secrets.json','id_rsa','id_ed25519','localai_job.md'}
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
        dirs[:]=[d for d in dirs if d.lower() not in SKIP and not (path/d).is_symlink() and not getattr(os.path,'isjunction',lambda _:False)(path/d)]
        for name in files:
            f=path/name
            if name.lower() in EXCLUDE or name.lower().startswith('.env') or f.suffix.lower() in {'.log','.db','.sqlite','.sqlite3','.pem','.key','.pfx','.gguf','.dll','.exe','.zip','.pyc'} or f.is_symlink() or not f.is_file():
                continue
            count+=1
            total+=f.stat().st_size
            if count>20000 or total>512*1024*1024:
                raise ValueError('Копия превышает 512 MiB или 20000 файлов. Выберите подкаталог.')
            dest=dst/f.relative_to(src)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dest)
    return count

def settings(model,url,ctx,mode):
    access='ask' if mode=='assist' else 'deny' if mode=='read' else 'allow'
    rules=[dict(action=k,resource='*',effect=v) for k,v in [
        ('external_directory','deny'),('edit',access),('shell','ask' if mode=='assist' else 'deny'),
        ('webfetch','deny'),('websearch','deny'),('subagent','deny')]]
    for name in ['opencode.json','LOCALAI_JOB.md','.git/*','test_acceptance.py']:
        rules.append(dict(action='edit',resource=name,effect='deny'))
    return {'providers':{'localllm':{'name':'Local Qwen','package':'@opencode/ai/providers/openai-compatible',
        'settings':{'baseURL':url+'/v1'},'models':{model:{'name':f'Local · {ctx}','limit':{'context':ctx,'output':min(4096,ctx//4)}}}}},
        'model':'localllm/'+model,'compaction':{'auto':True},
        'policies':[dict(action='provider.use',resource=k,effect=v) for k,v in [('*','deny'),('localllm','allow')]],'permissions':rules}

def git(folder,*args):
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    p=subprocess.run(['git','-c','core.hooksPath='+str(folder.parent/'no-hooks'),'-c','core.autocrlf=false','-c','core.quotePath=false',*args],
        cwd=folder,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=60)
    if p.returncode:
        raise ValueError(p.stderr.decode(errors='replace')[-800:])
    return p.stdout

def prepare(source,model,url,ctx,mode,task,report):
    if not shutil.which('git'):
        raise ValueError('Нужен Git в PATH')
    if not shutil.which('opencode'):
        raise ValueError('OpenCode не найден в PATH')
    root=RUNS/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    folder=root/'project'
    report('Копирование исходников…')
    count=copy_sources(source,folder)
    report(f'{count} файлов · подготовка Git')
    (folder/'opencode.json').write_text(json.dumps(settings(model,url,ctx,mode),ensure_ascii=False,indent=2),encoding='utf8')
    (folder/'LOCALAI_JOB.md').write_text(task,encoding='utf8')
    git(folder,'init','-q','-b','baseline')
    git(folder,'add','-f','--','.')
    git(folder,'-c','user.name=LocalAI','-c','user.email=local@localhost','commit','--no-gpg-sign','-qm','Baseline')
    git(folder,'checkout','-qb','localai/task')
    (root/'source.txt').write_text(str(source),encoding='utf8')
    return folder

def changes(folder):
    git(folder,'add','-A','--','.')
    stats=git(folder,'diff','--cached','--stat','baseline','--','.',':!LOCALAI_JOB.md')
    patch=git(folder,'diff','--cached','--binary','--no-ext-diff','baseline','--','.',':!LOCALAI_JOB.md',':!opencode.json')
    (folder.parent/'changes.patch').write_bytes(patch)
    (folder.parent/'changes.txt').write_bytes(stats)
    return stats.decode(errors='replace')

def command(interactive=False):
    binary=shutil.which('opencode')
    if not binary:
        raise ValueError('Не найден opencode')
    args=[] if interactive else ['run','Read LOCALAI_JOB.md and AGENTS.md if present. Complete the current task. Reply in Russian.']
    if os.name=='nt' and binary.lower().endswith(('.cmd','.bat')):
        return ['cmd.exe','/d','/c','call',binary,*args]
    return [binary,*args]

def stop_tree(proc):
    try:
        root=psutil.Process(proc.pid)
        children=root.children(recursive=True)
        for p in children+[root]:
            try:p.terminate()
            except psutil.Error:pass
        for p in psutil.wait_procs(children+[root],timeout=2)[1]:
            try:p.kill()
            except psutil.Error:pass
    except psutil.Error:pass

def execute(args,folder,log,abort,report,timeout=1800):
    env=os.environ.copy()
    for k in ('LAB_PG','LAB_SQLITE','OPENCODE_CONFIG','OPENCODE_CONFIG_CONTENT','OPENCODE_MODEL'):
        env.pop(k,None)
    env.update(PYTHONDONTWRITEBYTECODE='1',PYTHONUTF8='1')
    with log.open('wb') as out:
        proc=subprocess.Popen(args,cwd=folder,env=env,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT)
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

def run_job(folder,task,idx,mode,test,abort,report):
    if mode=='read':
        test='no'
    elif mode=='docker':
        test='docker'
    if test=='docker' and not shutil.which('docker'):
        raise ValueError('Не найден Docker')
    root=folder.parent
    (root/f'{idx}-task.md').write_text(task,encoding='utf8')
    check=folder/'test_acceptance.py'
    original=check.read_bytes() if check.exists() else None
    message=task
    for attempt in range(1,4):
        if abort.is_set():
            raise InterruptedError('Остановлено')
        job=folder/'LOCALAI_JOB.md'
        if job.is_symlink():
            raise ValueError('Неожиданная ссылка на задание')
        job.write_text(message,encoding='utf8')
        report(f'Задача {idx} · попытка {attempt}/3 · OpenCode')
        code,answer=execute(command(),folder,root/f'{idx}-{attempt}-agent.log',abort,report)
        if code:
            raise ValueError(f'OpenCode завершился с кодом {code} · '+answer[-400:])
        if original is not None and (not check.is_file() or check.read_bytes()!=original):
            raise ValueError('Изменён контрольный файл test_acceptance.py')
        if not answer.strip():
            raise ValueError('OpenCode завершился без ответа. Проверьте журнал задания.')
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
            args=[sys.executable,'-B','-m']+(['pytest','-q','-p','no:cacheprovider'] if test=='pytest' else ['unittest','discover','-v'])
        try:
            code,output=execute(args,folder,root/f'{idx}-{attempt}-tests.log',abort,report,600)
        except InterruptedError:
            if test=='docker':
                subprocess.run(['docker','stop',name],capture_output=True,timeout=20)
            raise
        if code in (125,126,127) and test=='docker':
            raise ValueError('Ошибка Docker · '+output[-400:])
        if not code and 'Ran 0 tests' not in output:
            return 'Тесты прошли · '+output.strip()[-120:]
        message=task+'\n\nПоправь реализацию с учётом вывода тестов. Не изменяй проверки.\n'+output
    raise ValueError('После трёх попыток проверки не прошли. Очередь остановлена.')

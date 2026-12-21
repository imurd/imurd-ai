import json, re, time, socket, subprocess, sqlite3, statistics
from datetime import datetime
from pathlib import Path
from urllib.request import Request,urlopen
import psutil
import hardware
import children
import system
import share

NAME='imurd AI'
VERSION='2.7-beta.3'
ROOT=Path(__file__).resolve().parent
# settings.json is personal and not in the repository. The first start copies the example.
if not (ROOT/'settings.json').exists():
    (ROOT/'settings.json').write_bytes((ROOT/'settings.example.json').read_bytes())
try:CFG=json.loads((ROOT/'settings.json').read_text(encoding='utf-8-sig'))
except ValueError as e:
    raise SystemExit(f'settings.json повреждён ({e}). Исправьте его или удалите: при запуске он будет создан заново из settings.example.json, свои профили придётся добавить снова.')
PORT=CFG['port']
URL=f'http://127.0.0.1:{PORT}'
LOGS=ROOT/'logs'
LOGS.mkdir(exist_ok=True)
DB=ROOT/'results.db'
STATE=ROOT/'state.json'
PROFILES=CFG['profiles']
# Profiles defined in code. They are not written to settings.json unless the user changed them.
TEMPLATES={}
def template(name,args,replace=False):
    if replace or name not in PROFILES:
        PROFILES[name]=list(args)
    TEMPLATES[name]=list(args)
for n in (8,12,16,24):
    template(f'4K · {n}T',['--fit','on','--fit-target','1024','-c','4096','-t',str(n)])
template('Diagnostic 4K',PROFILES['Auto 4K']+['--verbose'])
template('Резерв 1536',['--fit','on','--fit-target','1536','-c','4096','-t','12'])
template('Coding 16K',['--fit','on','--fit-target','1536','-c','16384','-t','12'])
# Large window for OpenCode. The q8_0 KV cache halves its memory; suits MoE and hybrid models such as Qwen3.6/3.8 35B-A3B.
template('Coding 64K',['-c','65536','--fit','on','--fit-target','1024','-fa','on','-ctk','q8_0','-ctv','q8_0'])
TUNE=[f'4K · {n}T' for n in (8,12,16,24)]+['Резерв 1536','MoE CPU 4K']

def save(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
    tmp.replace(path)

def save_settings():
    save(ROOT/'settings.json',dict(CFG,profiles={k:v for k,v in PROFILES.items() if TEMPLATES.get(k)!=v}))

# Projectors and draft heads for speculative decoding are published next to models but are not chat models.
AUXILIARY=('mmproj','mtp-','dflash-','dspark-','eagle3-')
def models():
    # Models of LM Studio and Ollama are run in place: no copy, no second download.
    own=[p for base in [Path(CFG['cache']).expanduser(),ROOT/'models']
        for p in base.glob('models--*/snapshots/*/**/*.gguf')
        if p.is_file() and not p.name.lower().startswith(AUXILIARY)]
    # A hard link shared with LM Studio is one file: keep our path, skip the second name.
    seen={(s.st_dev,s.st_ino) for s in map(Path.stat,own)}
    other=[p for p in share.foreign() if (p.stat().st_dev,p.stat().st_ino) not in seen]
    seen|={(p.stat().st_dev,p.stat().st_ino) for p in other}
    # Files the person added by path (Другие модели…): run in place.
    added=[p for p in map(Path,CFG.get('models',[])) if p.is_file() and (p.stat().st_dev,p.stat().st_ino) not in seen]
    return sorted([*own,*other,*added],key=lambda p:p.stat().st_size)

def model_label(p):
    label=share.foreign().get(p)
    return f'{label}  /  {p.stat().st_size/2**30:.2f} GiB' if label else f'{p.name}  /  {p.stat().st_size/2**30:.2f} GiB  /  {p.parent.name[:8]}'

def servers():
    own=[Path(CFG['server'])] if CFG.get('server') else []
    return [*own,*sorted((ROOT/'versions').glob('*/'+system.SERVER),reverse=True)]

def owner():
    try:
        for c in psutil.net_connections('tcp'):
            if c.status=='LISTEN' and c.laddr.port==PORT and c.pid:
                return psutil.Process(c.pid)
    except psutil.Error:
        pass

def api(path,data=None,timeout=1,stream=None):
    req=Request(URL+path,json.dumps(data).encode() if data else None,{'Content-Type':'application/json'})
    with urlopen(req,timeout=timeout) as r:
        if not stream:
            return json.load(r)
        for line in r:
            if not line.startswith(b'data:'):
                continue
            payload=line[5:].strip()
            if payload==b'[DONE]':
                break
            stream(json.loads(payload))

def ready():
    try:
        return api('/health').get('status')=='ok'
    except Exception:
        return False

def gpu():
    try:
        out=subprocess.check_output(['nvidia-smi','-i','0','--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw',
            '--format=csv,noheader,nounits'],timeout=3,text=True,stderr=subprocess.DEVNULL)
        if len(out.split(","))!=5: return [None]*5
        return [float(v) if re.fullmatch(r"[0-9.]+",v.strip()) else None for v in out.split(",")]
    except Exception:
        return [None]*5

def inspect(text):
    def last(pattern):
        hits=re.findall(pattern,text)
        return hits[-1] if hits else '—'
    gpu=r'(?:CUDA0|Vulkan0)'
    return [last(r'offloaded (\d+/\d+)'),last(r'\((\d+) overflowing'),
        last(gpu+r' model buffer size =\s*([\d.]+)'),last(r'CPU_Mapped model buffer size =\s*([\d.]+)'),
        last(gpu+r' KV buffer size =\s*([\d.]+)'),last(gpu+r' compute buffer size =\s*([\d.]+)')]

class Server:
    proc=None
    active=None
    log=None
    def alive(self):
        return self.proc is not None and self.proc.poll() is None
    def start(self,selection):
        exe,model,name=selection
        if self.alive():
            raise ValueError('Сервер уже работает')
        if not exe.is_file() or not model.is_file():
            raise FileNotFoundError('Проверьте пути')
        with socket.socket() as s:
            s.settimeout(.35)
            if s.connect_ex(('127.0.0.1',PORT))==0:
                raise ValueError('Порт занят. Настройки и тесты → Порт, CUDA и экспорт настроек')
        profile=PROFILES[name]
        device=[]
        if not {'-dev','--device'}&set(profile):
            chosen=hardware.pick_devices(hardware.devices_for(exe))
            if chosen:device=['--device',chosen]
        args=[str(exe),'-m',str(model),'--host','127.0.0.1','--port',str(PORT),'-np','1',*device,* ([] if '-fa' in profile or '--flash-attn' in profile else ['-fa','auto']),*profile]
        self.log=LOGS/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.log')
        with self.log.open('wb') as f:
            self.proc=subprocess.Popen(args,cwd=exe.parent,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,**children.options())
        children.bind(self.proc)
        self.active=selection
        self.command=subprocess.list2cmdline(args)
    def stop(self):
        if self.alive():
            self.proc.terminate()
            try:
                self.proc.wait(6)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.proc=None
        self.active=None

def sample(n,abort):
    start=time.monotonic()
    first=None
    timings={}
    def collect(data):
        nonlocal first
        if abort.is_set():
            raise InterruptedError('Прервано')
        if first is None and data.get('content'):
            first=time.monotonic()-start
        timings.update(data.get('timings') or {})
    api('/completion',{'prompt':'Write a long technical guide on Linux memory management.',
        'stream':True,'temperature':0,'seed':42,'cache_prompt':False,'ignore_eos':True,'n_predict':n},180,collect)
    if timings.get('predicted_n')!=n or not timings.get('predicted_per_second'):
        raise ValueError('Нет полного замера timings')
    return [timings['predicted_per_second'],timings.get('prompt_per_second',0),1000*(first or 0)]

def history(row=None):
    with sqlite3.connect(DB) as db:
        db.execute('CREATE TABLE IF NOT EXISTS runs (stamp,model,engine,profile,args,speed,prompt,ttft,samples)')
        if row:
            db.execute('INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?)',row)
        return db.execute('SELECT * FROM runs ORDER BY rowid DESC LIMIT 100').fetchall()

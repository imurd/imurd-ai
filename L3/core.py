import json, re, time, socket, subprocess, sqlite3, statistics
from datetime import datetime
from pathlib import Path
from urllib.request import Request,urlopen
import psutil

ROOT=Path(__file__).resolve().parent
CFG=json.loads((ROOT/'settings.json').read_text(encoding='utf-8-sig'))
PORT=CFG['port']
URL=f'http://127.0.0.1:{PORT}'
LOGS=ROOT/'logs'
LOGS.mkdir(exist_ok=True)
DB=ROOT/'results.db'
STATE=ROOT/'state.json'
PROFILES=CFG['profiles']
for n in (8,12,16,24):
    PROFILES.setdefault(f'4K · {n}T',['--fit','on','--fit-target','1024','-c','4096','-t',str(n)])
PROFILES.setdefault('Diagnostic 4K',PROFILES['Auto 4K']+['--verbose'])
PROFILES.setdefault('Резерв 1536',['--fit','on','--fit-target','1536','-c','4096','-t','12'])
PROFILES.setdefault('Coding 16K',['--fit','on','--fit-target','1536','-c','16384','-t','12'])
TUNE=[f'4K · {n}T' for n in (8,12,16,24)]+['Резерв 1536','MoE CPU 4K']

def save(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf8')
    tmp.replace(path)

def models():
    return sorted([p for base in [Path(CFG['cache']).expanduser(),ROOT/'models']
        for p in base.glob('models--*/snapshots/*/**/*.gguf')
        if p.is_file() and not p.name.lower().startswith('mmproj')],key=lambda p:p.stat().st_size)

def servers():
    return [Path(CFG['server']),*sorted((ROOT/'versions').glob('*/llama-server.exe'))]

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
    return [last(r'offloaded (\d+/\d+)'),last(r'\((\d+) overflowing'),
        last(r'CUDA0 model buffer size =\s*([\d.]+)'),last(r'CPU_Mapped model buffer size =\s*([\d.]+)'),
        last(r'CUDA0 KV buffer size =\s*([\d.]+)'),last(r'CUDA0 compute buffer size =\s*([\d.]+)')]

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
        args=[str(exe),'-m',str(model),'--host','127.0.0.1','--port',str(PORT),'-np','1',* ([] if '-fa' in PROFILES[name] or '--flash-attn' in PROFILES[name] else ['-fa','auto']),*PROFILES[name]]
        self.log=LOGS/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.log')
        with self.log.open('wb') as f:
            self.proc=subprocess.Popen(args,cwd=exe.parent,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT)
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

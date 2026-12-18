import time
import hashlib,json,os,re,shutil,subprocess,tempfile,zipfile
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import quote
import hardware

def fetch(url):
    return urlopen(Request(url,headers={'User-Agent':'imurd-ai'}),timeout=60)

def info(url):
    with fetch(url) as response:
        return json.load(response)

def download(url,path,digest,size,report):
    if not re.fullmatch('[0-9a-f]{64}',digest or ''):
        raise ValueError('Нет SHA-256, установка отменена')
    if shutil.disk_usage(path.parent).free < size+512*2**20:
        raise ValueError('Недостаточно места')
    h=hashlib.sha256()
    start=time.monotonic()
    report(f'0% · {path.name} · {size/2**20:.1f} MiB')
    with fetch(url) as r,path.open('xb') as f:
        while chunk:=r.read(4*2**20):
            f.write(chunk)
            h.update(chunk)
            if f.tell()>size:
                raise ValueError('Сервер прислал лишние байты')
            speed=f.tell()/max(.01,time.monotonic()-start)
            report(f'{100*f.tell()/size:.1f}% · {f.tell()/2**20:.1f}/{size/2**20:.1f} MiB · {speed/2**20:.1f} MiB/s · осталось ≈{(size-f.tell())/speed:.0f} с')
    report('Проверка SHA-256 · '+path.name)
    if h.hexdigest()!=digest or path.stat().st_size!=size:
        raise ValueError('Ошибка проверки SHA-256 или размера')

def repo(path):
    name=next((p.name for p in path.parents if p.name.startswith('models--')),None)
    if name is None:
        raise ValueError('Модель не из кеша Hugging Face: она обновляется в своей программе (LM Studio или Ollama)')
    repo=name[8:].replace('--','/')
    if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo) or '..' in repo:
        raise ValueError('Неизвестный репозиторий')
    return repo

def snapshot(path):
    for p in path.parents:
        if p.parent.name=='snapshots':
            return p
    raise ValueError('Требуется путь к snapshot Hugging Face')

def model_meta(path):
    name=repo(path)
    snap=snapshot(path)
    rel=path.relative_to(snap).as_posix()
    if re.search(r'-\d{5}-of-\d{5}\.gguf$',rel,re.I):
        raise ValueError('Обновление многотомных GGUF отдельно отключено')
    return (name,snap,rel,*remote(name,rel))

def verify_file(path,digest,size,report):
    if path.stat().st_size!=size:
        raise ValueError('Размер локального файла отличается от ожидаемого')
    h=hashlib.sha256()
    with path.open('rb') as f:
        while buf:=f.read(8*2**20):
            h.update(buf)
            report(f'{f.tell()*100/size:.1f}% · SHA-256 · {path.name}')
    if h.hexdigest()!=digest:
        raise ValueError('SHA-256 не совпадает. Исходный файл не изменён.')

def remote(name,rel):
    """Revision, SHA-256 and size of one file in a Hugging Face repository."""
    data=info('https://huggingface.co/api/models/'+name+'?blobs=true')
    rev=data['sha']
    if not re.fullmatch('[a-f0-9]{40}',rev):
        raise ValueError('Некорректная ревизия')
    item=next((x for x in data['siblings'] if x['rfilename']==rel),None)
    if not item:
        raise ValueError('В репозитории нет файла '+rel)
    digest=item.get('lfs',{}).get('sha256','')
    if not re.fullmatch('[0-9a-f]{64}',digest) or not item.get('size'):
        raise ValueError('Нет размера или LFS SHA-256')
    return rev,digest,item['size']

def fetch_model(root,name,rel,report):
    """Download a catalog model into root/models--*/snapshots/<rev>/ and verify it."""
    if not re.fullmatch(r'[\w.-]+/[\w.-]+',name) or '..' in name or not re.fullmatch(r'[\w.-]+\.gguf',rel):
        raise ValueError('Неизвестная модель')
    rev,digest,size=remote(name,rel)
    dest=root/('models--'+name.replace('/','--'))/'snapshots'/rev/rel
    if dest.exists():
        verify_file(dest,digest,size,report)
        return dest
    return place(root,name,rel,rev,digest,size,dest,report)

def place(root,name,rel,rev,digest,size,dest,report):
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        file=Path(tmp)/Path(rel).name
        download('https://huggingface.co/'+name+'/resolve/'+rev+'/'+quote(rel),file,digest,size,report)
        with file.open('rb') as f:
            if f.read(4)!=b'GGUF':
                raise ValueError('Нет сигнатуры GGUF')
        file.rename(dest)
    return dest

def model(root,path,report,offer=None):
    name,snap,rel,rev,digest,size=offer or model_meta(path)
    dest=root/('models--'+name.replace('/','--'))/'snapshots'/rev/rel
    if snap.name==rev or dest.exists():
        target=path if snap.name==rev else dest
        verify_file(target,digest,size,report)
        return target
    return place(root,name,rel,rev,digest,size,dest,report)

def backend_of(binary):
    m=re.search(r'-bin-win-(cuda-[0-9.]+|vulkan|cpu)-x64\.zip$',binary)
    return m[1] if m else 'cuda-12.4'

def engine_meta(backend='cuda-12.4'):
    # Numbered builds are published as pre-releases, and /latest may point to a release without Windows files.
    base='https://api.github.com/repos/ggml-org/llama.cpp/releases'
    for tail in ['?per_page=10','/latest']:
        data=info(base+tail)
        for rel in data if isinstance(data,list) else [data]:
            tag=rel.get('tag_name','')
            if not re.fullmatch('b[0-9]+',tag) or rel.get('draft'):
                continue
            assets={a['name']:a for a in rel['assets']}
            binary=f'llama-{tag}-bin-win-{backend}-x64.zip'
            if binary not in assets:
                continue
            runtime=f'cudart-llama-bin-win-{backend}-x64.zip' if backend.startswith('cuda') else None
            if runtime is None or runtime in assets:
                return tag,assets,binary,runtime
    raise ValueError(f'В последних релизах нет сборки {backend} x64')

def engine(root,report,offer=None):
    tag,assets,binary,runtime=offer or engine_meta()
    backend=backend_of(binary)
    dest=root/f'{tag}-{backend}'
    if (dest/'llama-server.exe').exists():
        return dest/'llama-server.exe'
    root.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        stage=Path(tmp)/'stage'
        stage.mkdir()
        for key in (binary,runtime):
            if key is None:
                continue
            if key not in assets:
                raise ValueError('Нет CUDA runtime для этой сборки')
            a=assets[key]
            file=Path(tmp)/key
            download(a['browser_download_url'],file,(a.get('digest') or '').removeprefix('sha256:'),a['size'],report)
            report('Распаковка · '+key)
            with zipfile.ZipFile(file) as z:
                for i in z.infolist():
                    leaf=Path(i.filename).name
                    if re.fullmatch(r'[\w.+-]+\.(exe|dll)',leaf,re.I):
                        with z.open(i) as src,(stage/leaf).open('wb') as out:
                            shutil.copyfileobj(src,out)
        report('Проверка --list-devices · '+tag)
        check=subprocess.run([str(stage/'llama-server.exe'),'--list-devices'],cwd=stage,
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=45)
        device=hardware.DEVICE.get(backend)
        if check.returncode or (device and device.encode() not in check.stdout):
            raise ValueError('Новая сборка не запустилась'+(f' или не обнаружила {device}' if device else ''))
        (stage/'.localai-build.json').write_text(json.dumps(dict(tag=f'{tag}-{backend}',sha=hashlib.sha256((stage/'llama-server.exe').read_bytes()).hexdigest())),encoding='utf8')
        stage.rename(dest)
    return dest/'llama-server.exe'

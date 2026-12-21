"""Models beyond the catalog: GGUF repositories on Hugging Face, from authors who publish working conversions.

Only single-file GGUF of public repositories: multi-part files, projectors and gated repositories are left out,
the download path (updates.fetch_model) checks SHA-256 and size from the same metadata."""
import re
from pathlib import Path
from urllib.parse import quote,urlencode
import hardware,updates,system

API='https://huggingface.co/api/models'
# Authors whose GGUF files are made with llama.cpp itself and tested by many people. Anyone else is shown only
# when the person turns the filter off, with a warning.
TRUSTED=('ggml-org','unsloth','bartowski','lmstudio-community','Qwen','google','mistralai','microsoft')
SKIP=re.compile(r'(^|/)(mmproj|mtp-|dflash-|dspark-|eagle3-)|-\d{5}-of-\d{5}\.gguf$|(^|[-_.])(bf16|f16|f32)\.gguf$',re.I)
# Quantization: how it is described and which one is offered first.
QUANTS=[('Q4_K_M','обычный выбор'),('Q4_K_S','чуть меньше Q4_K_M'),('Q4_0','обычный выбор, быстрее на процессоре'),
    ('MXFP4','родной формат модели'),('Q5_K_M','точнее, больше'),('Q5_K_S','точнее, больше'),('Q6_K','почти без потерь, больше'),
    ('Q8_0','почти без потерь, вдвое больше Q4'),('Q3_K_M','для слабых ПК, ошибается чаще'),('Q3_K_S','для слабых ПК, ошибается чаще'),
    ('IQ4_XS','меньше Q4_K_M, почти так же точно'),('IQ3_M','для слабых ПК, ошибается чаще'),('IQ3_XXS','для слабых ПК, ошибается чаще'),
    ('IQ2_M','влезает в слабый ПК, ошибается заметно чаще'),('IQ2_XXS','влезает в слабый ПК, ошибается заметно чаще'),
    ('Q2_K','влезает в слабый ПК, ошибается заметно чаще'),('Q2_K_XL','влезает в слабый ПК, ошибается заметно чаще'),
    ('IQ1_M','крайнее сжатие, качество сильно хуже'),('IQ1_S','крайнее сжатие, качество сильно хуже'),('TQ1_0','крайнее сжатие, качество сильно хуже')]

def quant(name):
    """(quantization, description) from the file name, or ('', '')."""
    stem=Path(name).stem.upper()
    return next(((q,d) for q,d in QUANTS if re.search(r'(^|[-_.])'+q+r'($|[-_.])',stem)),('',''))

def search(text,trusted=True,limit=30):
    """GGUF repositories matching text, most downloaded first. Each: id, params (billions or None), arch,
    license, gated, vision, downloads."""
    query=[('filter','gguf'),('sort','downloads'),('limit',str(limit*3 if trusted else limit))]
    if text.strip():query.append(('search',text.strip()))
    query+=[('expand[]',k) for k in ('gguf','gated','downloads','pipeline_tag','cardData')]
    rows=[]
    for m in updates.info(API+'?'+urlencode(query)):
        repo=m.get('id','')
        if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo) or '..' in repo:continue
        if trusted and repo.split('/')[0] not in TRUSTED:continue
        rows.append(summary(m))
    return rows[:limit]

def summary(m):
    g=m.get('gguf') or {}
    card=m.get('cardData') or {}
    total=g.get('total')
    return dict(id=m['id'],params=total/1e9 if isinstance(total,(int,float)) and total>0 else None,arch=g.get('architecture') or '',
        license=card.get('license_name') or card.get('license') or '',gated=bool(m.get('gated')),
        vision=(m.get('pipeline_tag') or card.get('pipeline_tag'))=='image-text-to-text',downloads=m.get('downloads') or 0)

def files(repo,params=None):
    """Downloadable files of repo as catalog entries (repo, file, gib, active_gib, note), smallest first."""
    if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo) or '..' in repo:raise ValueError('Неизвестный репозиторий')
    out=[]
    for item in updates.info(f'{API}/{quote(repo)}/tree/main?recursive=true'):
        path=item.get('path','')
        size=(item.get('lfs') or {}).get('size') or item.get('size') or 0
        if item.get('type')!='file' or not path.lower().endswith('.gguf') or SKIP.search(path) or not size:continue
        if not re.fullmatch(r'[\w.-]+(/[\w.-]+)*\.gguf',path) or '..' in path:continue
        gib=size/hardware.GIB
        q,d=quant(path)
        out.append(dict(repo=repo,file=path,gib=round(gib,2),active_gib=round(active(path,gib,params),2),note=' · '.join(filter(None,[q,d]))))
    return sorted(out,key=lambda e:e['gib'])

def active(name,gib,params):
    """Weights read per token: for MoE (…-35B-A3B) the active share of the file, otherwise the whole file."""
    m=re.search(r'(\d+(?:\.\d+)?)B-A(\d+(?:\.\d+)?)B',name,re.I)
    total=float(m[1]) if m else params
    return gib*float(m[2])/total if m and total else gib

def default(entries):
    """The file offered first: Q4_K_M, else the first quantization in QUANTS order, else the smallest."""
    order={q:i for i,(q,_) in enumerate(QUANTS)}
    return min(entries,key=lambda e:(order.get(quant(e['file'])[0],len(order)),e['gib']),default=None)

def known(build,arch):
    """True when the llama.cpp build names this architecture, False when it does not, None when unknown.
    The names are kept as plain strings in the llama library."""
    if not arch or build is None:return None
    lib=next((p for n in ('llama.dll','libllama.so','libllama.dylib') for p in [Path(build)/n] if p.is_file()),None)
    if lib is None:return None
    try:data=lib.read_bytes()
    except OSError:return None
    return b'\0'+arch.encode()+b'\0' in data

def card(row,entry=None,hw=None,backend=None):
    """What the model can do and what it needs, in a few lines for a person who is not an expert."""
    lines=[]
    size=row.get('params')
    if size:
        yes,no=next((y,n) for limit,y,n in hardware.SUITS if size<limit)
        moe=entry and entry['active_gib']<entry['gib']*0.5
        lines+=[f'Размер · {size:.1f} млрд параметров'+(' · MoE: на каждый токен читает малую часть весов, быстро и на процессоре' if moe else ''),
            f'Подходит: {yes}',f'Не стоит: {no}']
    if entry:
        need=entry['gib']*1.1+0.75
        lines.append(f'Нужно ≈{need:.0f} ГиБ памяти (ОЗУ и видеопамять вместе) и ещё 2–3 ГиБ на окно контекста')
        if hw is not None and backend:
            fits,fast,why=hardware.rate(entry,hw,backend)
            lines.append('На этом ПК: '+('подходит' if fits and fast else 'поместится, но медленно' if fits else 'не поместится')+f' · {why}')
        q,d=quant(entry['file'])
        if q:lines.append(f'Квант {q} · {d}')
    if row.get('vision'):lines.append('Понимает картинки, если рядом скачан файл mmproj (программа его пока не ставит)')
    if row.get('license'):lines.append('Лицензия · '+row['license'])
    if row.get('gated'):lines.append('Требует входа на Hugging Face: программа такие модели не скачивает')
    if row['id'].split('/')[0] not in TRUSTED:lines.append('Автор не из списка проверенных: файл может быть сломан или с ошибками в шаблоне чата')
    return lines

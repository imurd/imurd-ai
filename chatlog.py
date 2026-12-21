"""The chat of the Чат tab: kept in chat.json between runs, and a file of the chosen project attached to a question.
Files are offered by the same rules as the copy of a coding task: secrets, key stores, databases and binaries never."""
from i18n import tr
import json,os
from pathlib import Path
import core,work

PATH=core.ROOT/'chat.json'
KEEP=200            # messages kept in the file; the model sees the last few
MAX_FILES=3000

def load(path=None):
    """The saved dialog: a list of {'role','content'} with an optional 'file' shown instead of the attached text."""
    try:data=json.loads((path or PATH).read_text(encoding='utf8'))
    except (OSError,ValueError):return []
    return [m for m in data if isinstance(m,dict) and m.get('role') in ('user','assistant') and isinstance(m.get('content'),str)] if isinstance(data,list) else []

def save(dialog,path=None):
    path=path or PATH
    if not dialog:
        path.unlink(missing_ok=True)
        return
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(dialog[-KEEP:],ensure_ascii=False,indent=1),encoding='utf8')
    tmp.replace(path)

def sendable(dialog):
    """Only what the server accepts. The text of a file goes only with the newest question that names one: earlier
    files are named, so the window is not spent on them twice."""
    last=max((i for i,m in enumerate(dialog) if m.get('file')),default=-1)
    return [{'role':m['role'],'content':m['content'] if not m.get('file') or i==last else
        tr('(Раньше был приложен файл {rel}) {question}',rel=m['file'],question=m.get('question',''))} for i,m in enumerate(dialog)]

def shown(message):
    """The line of the chat for a message: a question with a file names the file, not its text."""
    who=tr('Вы › ') if message['role']=='user' else 'AI › '
    if message.get('file'):return who+'['+message['file']+'] '+message.get('question','')
    return who+message['content']

def text_file(f):
    try:
        with f.open('rb') as h:head=h.read(4096)
    except OSError:return False
    return b'\0' not in head

def files(root):
    """Relative paths of the text files of the project a question may name; at most MAX_FILES."""
    root=Path(root)
    if not root.is_dir():return []
    found=[]
    for folder,dirs,names in os.walk(root):
        path=Path(folder)
        dirs[:]=sorted(d for d in dirs if not work.skipped(path,root,d))
        for name in sorted(names):
            f=path/name
            if work.private(f) or f.stat().st_size>2*2**20 or not text_file(f):continue
            found.append(f.relative_to(root).as_posix())
            if len(found)>=MAX_FILES:return found
    return found

def attach(root,rel,question,limit):
    """The user message for question about the file rel of root, cut to limit characters. Returns (message, cut)."""
    f=(Path(root)/rel).resolve()
    if Path(root).resolve() not in f.parents or work.private(f):raise ValueError(tr('Этот файл нельзя передать модели'))
    body=f.read_text(encoding='utf8',errors='replace')
    cut=len(body)>limit
    if cut:body=body[:limit]
    content=tr('Файл {rel}{part}:\n```\n{body}\n```\n\n{question}',rel=rel,part=tr(' (начало)') if cut else '',body=body,question=question)
    return dict(role='user',content=content,file=rel,question=question),cut

"""Update in one step for the Windows archive: download the new release, unpack it next to this folder, carry the
person's settings, models, builds and jobs over, start the new version. The old folder stays as it was without the
moved data: nothing is deleted, and until the move a failure leaves this version untouched."""
from i18n import tr
import json,os,re,shutil,subprocess,zipfile
from pathlib import Path
import updates

# Small files are copied: the old version keeps working with its settings if the new one disappoints.
FILES=('settings.json','chat.json','state.json','projects.json','last-project.json','results.db','default.json','release-check.json')
# Large folders are moved: a rename on the same disk takes no time and no space. companions/mirrors is left: the
# copies of tools for the isolated checks are made again, with access rights for the new folder.
FOLDERS=('models','versions','jobs','briefs','companions','harness/pi')
NAME=re.compile(r'imurd-ai-(\d+\.\d+(?:-beta\.\d+)?)-win64')

def portable(root):
    """True for the unpacked Windows archive; a clone of the repository is updated with git."""
    return os.name=='nt' and (root/'imurd.exe').is_file() and (root/'python'/'python.exe').is_file()

def target(root,version):
    return root.parent/f'imurd-ai-{version}-win64'

def unpack(archive,root,version):
    """The archive into a folder next to root. Every name must lie inside its one top folder imurd-ai-<version>-win64."""
    dest=target(root,version)
    if dest.exists():raise ValueError(tr('Папка {dest} уже есть. Переименуйте или удалите её и повторите обновление.',dest=dest))
    part=dest.with_name(dest.name+'.part')
    if part.exists():shutil.rmtree(part)
    with zipfile.ZipFile(archive) as z:
        names=z.namelist()
        top=dest.name+'/'
        if not names or any(not n.startswith(top) or '..' in Path(n).parts or Path(n).is_absolute() or ':' in n or '\\' in n for n in names):
            raise ValueError(tr('Архив обновления устроен не так, как ожидалось. Ничего не изменено.'))
        if top+'imurd.exe' not in names or top+'manager.py' not in names:
            raise ValueError(tr('Архив обновления устроен не так, как ожидалось. Ничего не изменено.'))
        part.mkdir()
        for info in z.infolist():
            rel=info.filename[len(top):]
            if not rel:continue
            out=part/rel
            if info.is_dir():out.mkdir(parents=True,exist_ok=True)
            else:
                out.parent.mkdir(parents=True,exist_ok=True)
                with z.open(info) as src,out.open('wb') as f:shutil.copyfileobj(src,f)
    part.rename(dest)
    return dest

def repath(value,old,new):
    """value with paths inside the old folder pointing into the new one; other text unchanged."""
    if isinstance(value,str):
        for a,b in ((str(old),str(new)),(old.as_posix(),new.as_posix())):
            if value==a or value.startswith((a+'\\',a+'/')):return b+value[len(a):]
        return value
    if isinstance(value,list):return [repath(v,old,new) for v in value]
    if isinstance(value,dict):return {repath(k,old,new):repath(v,old,new) for k,v in value.items()}
    return value

def carry(old,new):
    """Copies the settings and moves the data folders into new; paths into old are rewritten. Returns what was moved.
    A failed move is undone, so the data is whole in one of the two folders."""
    for name in FILES:
        src=old/name
        if not src.is_file():continue
        if name.endswith('.json'):
            try:data=json.loads(src.read_text(encoding='utf-8-sig'))
            except ValueError:data=None
            if data is not None:
                (new/name).write_text(json.dumps(repath(data,old,new),ensure_ascii=False,indent=2),encoding='utf8')
                continue
        shutil.copy2(src,new/name)
    moved=[]
    try:
        for name in FOLDERS:
            src=old/name
            if not src.is_dir():continue
            dest=new/name
            dest.parent.mkdir(parents=True,exist_ok=True)
            if name=='companions':
                # Only the tools: the mirrors stay with the old folder.
                dest.mkdir(exist_ok=True)
                for item in src.iterdir():
                    if item.name=='mirrors' or (dest/item.name).exists():continue
                    item.rename(dest/item.name)
                    moved.append((item,dest/item.name))
                continue
            if dest.exists():
                if any(dest.iterdir()):raise ValueError(tr('В новой папке уже есть {name}. Ничего не перенесено.',name=name))
                dest.rmdir()
            src.rename(dest)
            moved.append((src,dest))
    except OSError as e:
        for src,dest in reversed(moved):
            try:dest.rename(src)
            except OSError:pass
        raise ValueError(tr('Не удалось перенести данные ({e}): закройте программы, которые открыли модели или задания, и повторите. Всё осталось на месте.',e=e)) from e
    return [d for _,d in moved]

def download(release,folder,report):
    """The archive of release (version, page, asset) into folder, checked against the SHA-256 GitHub publishes."""
    asset=release[2] if len(release)>2 else None
    if not asset:raise ValueError(tr('У этого релиза нет архива для Windows. Скачайте его со страницы релиза.'))
    path=folder/asset['name']
    updates.download(asset['url'],path,asset['sha'],asset['size'],report)
    return path

def start(new):
    """The new version in its own window; this one closes after."""
    subprocess.Popen([str(new/'imurd.exe')],cwd=new,creationflags=getattr(subprocess,'CREATE_NEW_CONSOLE',0),close_fds=True)

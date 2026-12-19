"""Facts about a project for the agent, collected by code, not by the model: stack, check commands, protected paths
and a map of files with their functions and classes. Short on purpose (about 800 tokens): the measured wizard showed
that long model-written descriptions lead a small model away from the task. The same input gives the same text."""
import ast,json,os,re
from pathlib import Path
import work

BUDGET=3200  # characters, about 800 tokens
SOURCE={'.py','.js','.mjs','.cjs','.ts','.tsx','.jsx','.vue','.svelte','.go','.rs','.java','.cs','.php','.rb','.html','.css','.sql'}
CONFIG=('Dockerfile','docker-compose.yml','docker-compose.yaml','compose.yaml','alembic.ini','Makefile','.env.example')

def files(folder):
    out=[]
    for path,dirs,names in os.walk(folder):
        base=Path(path)
        dirs[:]=sorted(d for d in dirs if d.lower() not in work.SKIP and not (base==folder and d.lower() in work.ROOT_SKIP) and not d.startswith('.'))
        for name in sorted(names):
            p=base/name
            if p.suffix.lower() in SOURCE or name in CONFIG or p.suffix.lower() in ('.yaml','.yml','.toml'):
                out.append(p)
    return out

def outline(path):
    """Top-level functions and classes of a source file, as names."""
    try:text=path.read_text(encoding='utf8',errors='replace')
    except OSError:return []
    if path.suffix=='.py':
        try:tree=ast.parse(text)
        except (SyntaxError,ValueError):return []
        names=[]
        for node in tree.body:
            if isinstance(node,ast.ClassDef):
                methods=[n.name for n in node.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and not n.name.startswith('_')]
                names.append(node.name+('('+', '.join(methods[:6])+(', …' if len(methods)>6 else '')+')' if methods else ''))
            elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
                names.append(node.name+'()')
        return names
    if path.suffix in ('.js','.mjs','.cjs','.ts','.tsx','.jsx'):
        return [m[2]+('()' if m[1]=='function' else '') for m in re.finditer(r'^export\s+(?:default\s+)?(?:async\s+)?(function|class|const|let)\s+(\w+)',text,re.M)]
    if path.suffix in ('.yaml','.yml'):
        return sorted(set(re.findall(r'^kind:\s*(\w+)',text,re.M)))
    return []

def stack(folder,paths=()):
    out=[]
    package=folder/'package.json'
    if package.is_file():
        try:data=json.loads(package.read_text(encoding='utf8'))
        except ValueError:data={}
        deps=[*data.get('dependencies',{}),*data.get('devDependencies',{})]
        out.append('Node.js'+(' · '+', '.join(deps[:12]) if deps else ' без пакетов')+(' · ESM' if data.get('type')=='module' else ''))
    reqs=[]
    if (folder/'requirements.txt').is_file():
        reqs=[re.split(r'[<>=\[; ]',l.strip())[0] for l in (folder/'requirements.txt').read_text(encoding='utf8',errors='replace').splitlines() if l.strip() and not l.startswith(('#','-'))]
    py=(folder/'pyproject.toml').read_text(encoding='utf8',errors='replace') if (folder/'pyproject.toml').is_file() else ''
    m=re.search(r'^dependencies\s*=\s*\[(.*?)\]',py,re.M|re.S)
    if m:reqs+=[re.split(r'[<>=\[; ]',d)[0] for d in re.findall(r'["\']([^"\']+)["\']',m[1])]
    if reqs or py or any(folder.glob('*.py')):
        out.append('Python'+(' · '+', '.join(dict.fromkeys(reqs[:12])) if reqs else ' · только стандартная библиотека'))
    if (folder/'go.mod').is_file():out.append('Go')
    if (folder/'Cargo.toml').is_file():out.append('Rust')
    infra=[n for n in CONFIG if (folder/n).is_file()]
    # Walked with the skipped folders already left out: node_modules may hold thousands of YAML files.
    if any(re.search(r'^kind:\s*(Deployment|Service|Ingress|StatefulSet)',p.read_text(encoding='utf8',errors='replace'),re.M) for p in paths if p.suffix in ('.yaml','.yml')):
        infra.append('манифесты Kubernetes')
    if infra:out.append('Инфраструктура · '+', '.join(infra))
    return out

def code_tokens(folder):
    """Rough size of the project's code in tokens: about 3.5 characters per token for code."""
    total=0
    for p in files(Path(folder)):
        try:total+=p.stat().st_size
        except OSError:pass
    return int(total/3.5)

# OpenCode's own prompt and tools take about 8.5K tokens; the agent also needs room for its answer and edits.
OVERHEAD=12288

def window_advice(folder,ctx):
    """'' when the window fits the project, otherwise a hint for the person. The agent never reads the whole
    project, so a window that holds a third of the code and the overhead is enough in practice."""
    need=OVERHEAD+code_tokens(folder)//3
    if ctx>=need:return ''
    return (f'Код проекта ≈ {code_tokens(folder)//1000} тыс. токенов, окно модели {ctx//1024}K: агенту может не хватить места. '
        'Для такого проекта выберите профиль с окном 64K (Coding 64K) или давайте задания про отдельные папки.')

def collect(folder,agents_md=None):
    """The facts as Markdown, at most BUDGET characters. agents_md: the project's AGENTS.md text, if any."""
    folder=Path(folder)
    agents_md=agents_md if agents_md is not None else ((folder/'AGENTS.md').read_text(encoding='utf8',errors='replace') if (folder/'AGENTS.md').is_file() else '')
    head=['# Факты о проекте','Собраны программой из файлов проекта. Задание пользователя — в начале этого файла, выполняй его, а не это описание.','']
    paths=files(folder)
    st=stack(folder,paths)
    if st:head+=['## Стек',*('- '+s for s in st),'']
    checks=work.project_checks(folder,agents_md)
    if checks:head+=['## Проверка',*(f'- `{c}`' for c in checks),'']
    locked=work.protected(agents_md)
    if locked:head+=['## Нельзя менять',*(f'- `{p}`' for p in locked),'']
    head+=['## Файлы']
    text='\n'.join(head)
    tests=[]
    for path in paths:
        rel=path.relative_to(folder).as_posix()
        if re.search(r'(^|/)(test_[^/]*|[^/]*_test\.py|[^/]*\.test\.\w+|[^/]*\.spec\.\w+)$',rel) or rel.startswith(('test/','tests/')):
            tests.append(rel)
            continue
        names=outline(path)
        line=f'- {rel}'+(': '+', '.join(names) if names else '')
        if len(line)>220:line=line[:217]+'…'
        if len(text)+len(line)+1>BUDGET-200:
            text+='\n- … остальные файлы не перечислены'
            break
        text+='\n'+line
    if tests:
        line='\n- тесты: '+', '.join(tests[:12])+(' …' if len(tests)>12 else '')
        text+=line[:BUDGET-len(text)]
    return text.strip()+'\n'

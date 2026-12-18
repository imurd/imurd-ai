import os,sys,json,tempfile,threading,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import work

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    t=Path(d)
    work.RUNS=t/'jobs'
    # fake opencode: writes sample.py unless FAKE_NOOP is set
    (t/'bin').mkdir()
    (t/'bin/fake.py').write_text("import os,sys\nfrom pathlib import Path\nprint('ARGS',sys.argv[1:])\n"
        "if not os.environ.get('FAKE_NOOP'):Path('sample.py').write_text('value=2\\n')\nprint('ответ агента')\n",encoding='utf8')
    (t/'bin/opencode.cmd').write_text(f'@echo off\r\n"{sys.executable}" "{t/"bin/fake.py"}" %*\r\n')
    os.environ['PATH']=str(t/'bin')+os.pathsep+os.environ['PATH']

    # project inside an unrelated parent git repo
    outer=t/'outer'
    src=outer/'My Project'
    for rel in ['app/models/user.py','app/build/gen.py','build/out.bin','models/w.py','logs/a.txt','main.py']:
        (src/rel).parent.mkdir(parents=True,exist_ok=True)
        (src/rel).write_text('x=1\n')
    subprocess.run(['git','init','-q',str(outer)],check=True)

    abort=threading.Event()
    log=lambda m:None
    folder=work.prepare(src,'m','http://x',4096,'dev','task',log)
    files={p.relative_to(folder).as_posix() for p in folder.rglob('*') if p.is_file() and '.git' not in p.parts}
    assert {'app/models/user.py','app/build/gen.py','models/w.py','main.py'}<=files,files
    assert not any(f.startswith(('build/','logs/')) for f in files),files
    print('copy PASS')

    os.environ['FAKE_NOOP']='1'
    r=work.run_job(folder,'task',1,'dev','no',abort,log)
    assert r.startswith(work.NOCHANGE),r
    del os.environ['FAKE_NOOP']
    r=work.run_job(folder,'task',2,'dev','no',abort,log)
    assert r.startswith('Ответ получен'),r
    os.environ['FAKE_NOOP']='1'
    r=work.run_job(folder,'task',3,'dev','no',abort,log)
    assert r.startswith(work.NOCHANGE),'queue item after changed item: '+r
    r=work.run_job(folder,'task',4,'read','no',abort,log)
    assert r.startswith('Ответ получен'),r
    del os.environ['FAKE_NOOP']
    assert 'Do not ask' in work.command(mode='dev')[-1] and 'Do not modify' in work.command(mode='read')[-1]
    print('run_job PASS')

    root=folder.parent
    s,stats=work.apply_patch(root,True)
    assert s==src.resolve() and 'sample.py' in stats and not (src/'sample.py').exists()
    work.apply_patch(root)
    assert (src/'sample.py').read_text()=='value=2\n' and not (outer/'sample.py').exists()
    assert (root/'applied.txt').exists()
    try:work.apply_patch(root);raise AssertionError('double apply')
    except ValueError as e:assert 'не переносятся' in str(e)
    print('apply PASS')

    # conflicting source change
    folder2=work.prepare(src,'m','http://x',4096,'dev','task',log)
    (folder2/'main.py').write_text('x=2\n')
    (src/'main.py').write_text('x=3\n')
    try:work.apply_patch(folder2.parent,True);raise AssertionError('conflict')
    except ValueError as e:assert 'не переносятся' in str(e)
    print('conflict PASS')

    # empty patch and L3 refusal
    folder3=work.prepare(src,'m','http://x',4096,'dev','task',log)
    try:work.apply_patch(folder3.parent,True);raise AssertionError('empty')
    except ValueError as e:assert 'нет изменений' in str(e)
    (folder3.parent/'source.txt').write_text(str(work.BASE/'L3'),encoding='utf8')
    try:work.apply_patch(folder3.parent,True);raise AssertionError('L3')
    except ValueError as e:assert 'Учебный' in str(e)
    print('refusal PASS')

    # continuation: a new copy starts from the source plus the edits of the last run that was not applied
    proj=t/'cont'
    proj.mkdir()
    (proj/'main.py').write_text('x=1\n')
    first=work.prepare(proj,'m','http://x',4096,'dev','task one',log)
    os.environ.pop('FAKE_NOOP',None)
    work.run_job(first,'task one',1,'dev','no',abort,log)
    work.changes(first)
    assert work.last_run(proj)==first.parent and (first/'sample.py').exists()
    os.environ['FAKE_NOOP']='1'
    second=work.prepare(proj,'m','http://x',4096,'dev','task two',log,previous=work.last_run(proj))
    assert (second/'sample.py').read_text()=='value=2\n' and (second.parent/'continued.txt').exists()
    r=work.run_job(second,'task two',1,'dev','no',abort,log)
    assert r.startswith(work.NOCHANGE),'previous edits must not count as new: '+r
    assert 'sample.py' in work.changes(second)
    assert work.last_run(proj)==second.parent
    work.apply_patch(second.parent)
    assert (proj/'sample.py').exists() and work.last_run(proj) is None
    # a run whose patch no longer applies cannot be continued
    third=work.prepare(proj,'m','http://x',4096,'dev','task',log)
    (third/'main.py').write_text('x=3\n');work.changes(third)
    (proj/'main.py').write_text('x=changed\n')
    try:work.prepare(proj,'m','http://x',4096,'dev','task',log,previous=third.parent);raise AssertionError('conflict')
    except ValueError as e:assert 'не накладываются' in str(e)
    os.environ.pop('FAKE_NOOP',None)
    print('continue PASS')

    # paths from the 'Нельзя' section of AGENTS.md are denied to the agent and checked after the run
    locked=t/'locked'
    locked.mkdir()
    (locked/'main.py').write_text('x=1\n')
    (locked/'AGENTS.md').write_text('## Нельзя\n- не трогай `sample.py` и `data/`\n',encoding='utf8')
    folder=work.prepare(locked,'m','http://x',4096,'dev','task',log)
    rules=json.loads((folder/'opencode.json').read_text(encoding='utf8'))['permissions']
    assert dict(action='edit',resource='sample.py',effect='deny') in rules and dict(action='edit',resource='data/*',effect='deny') in rules,rules
    try:work.run_job(folder,'task',1,'dev','no',abort,log);raise AssertionError('protected file was changed')
    except ValueError as e:assert 'Нельзя' in str(e) and 'sample.py' in str(e),e
    # a generated AGENTS.md protects the same way
    free=t/'free';free.mkdir();(free/'main.py').write_text('x=1\n')
    folder=work.prepare(free,'m','http://x',4096,'dev','task',log,agents='## Нельзя\n- `sample.py`\n')
    try:work.run_job(folder,'task',1,'dev','no',abort,log);raise AssertionError('generated rule ignored')
    except ValueError as e:assert 'sample.py' in str(e)
    print('protected PASS')

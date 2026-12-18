import check_support;check_support.isolate()
import asyncio,json,os,sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import manager,core,work,projects,jobs

async def wait(p,app,cond,steps=200):
    for _ in range(steps):
        if cond():return True
        await p.pause(.1)
    return cond()

async def main(t):
    work.RUNS=t/'runs';work.PREF=t/'projects.json'
    core.DB=t/'db';core.STATE=manager.STATE=t/'state.json'
    core.CFG['cache']=str(t/'cache')
    f=t/'cache/models--a--b/snapshots/abc/m.gguf';f.parent.mkdir(parents=True);f.write_bytes(b'GGUF')
    core.CFG['server']=str(t/'server.exe');Path(core.CFG['server']).touch()
    projects.state_path=lambda:t/'last.json'
    bindir=t/'bin';bindir.mkdir()
    check_support.script(bindir/'opencode.py',"""#!/usr/bin/env python3
import time
from pathlib import Path
time.sleep(float(Path('LOCALAI_JOB.md').read_text(encoding='utf8').split('sleep=')[1].split()[0]))
Path('result.txt').write_text('ok')
print('agent reply')
""",'opencode')
    os.environ['PATH']=str(bindir)+os.pathsep+os.environ['PATH']
    folders=[]
    for name in ('alpha','beta','gamma'):
        p=t/name;p.mkdir();(p/'main.py').write_text('x=1\n');folders.append(p)
    app=manager.Manager()
    async with app.run_test(size=(150,60)) as p:
        w=app.w
        await p.pause(.4)
        app.s.active=app.selection();app.running_args=manager.PROFILES[app.s.active[2]]
        with patch.object(app.s,'alive',return_value=True),patch('manager.ready',return_value=True),patch('lab.context',return_value=32768),patch('core.api',return_value={'data':[{'id':'qwen'}]}):
            for project,sleep in zip(folders,('1.5','0.2','0.2')):
                w('src').value=str(project)
                w('jobtext').load_text(f'task {project.name} sleep={sleep}')
                await p.pause(.7)
                await app.dispatch('runjobs')
            assert app.job is not None and len(app.jobq)==2,(app.job,app.jobq)
            # server commands are refused while jobs are active
            started=app.s.active
            await app.dispatch('restart')
            assert app.s.active==started
            # remove the last queued job
            app.selected_job=app.jobq[-1].key
            await app.dispatch('killjob')
            assert [j.source.name for j in app.jobq]==['beta']
            assert await wait(p,app,lambda:not app.jobs_active())
            runs={json.loads((r/'status.json').read_text(encoding='utf8'))['source']:r for r in work.RUNS.iterdir() if (r/'status.json').exists()}
            assert sorted(Path(s).name for s in runs)==['alpha','beta'],runs
            for s,root in runs.items():
                status=json.loads((root/'status.json').read_text(encoding='utf8'))
                assert status['state']=='done' and (root/'project/result.txt').exists() and status.get('finished'),status
            # stop a running job
            w('src').value=str(folders[2])
            w('jobtext').load_text('task gamma sleep=30')
            await p.pause(.7)
            await app.dispatch('runjobs')
            assert await wait(p,app,lambda:app.job is not None and app.job.root is not None)
            app.selected_job=app.job.root.name
            await app.dispatch('killjob')
            assert await wait(p,app,lambda:not app.jobs_active(),100)
            gamma=json.loads((app.selected_job and work.RUNS/app.selected_job/'status.json').read_text(encoding='utf8'))
            assert gamma['state']=='stopped',gamma
            assert w('jobtable').row_count==3
            print('jobs PASS')

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d).resolve()))

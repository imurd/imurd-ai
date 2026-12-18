import asyncio,tempfile,sys
from unittest.mock import patch
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import manager,core,work,projects26

async def main(t):
    manager.STATE=core.STATE=t/'state.json'
    core.DB=t/'db'
    work.PREF=t/'prefs'
    work.RUNS=t/'jobs'
    core.CFG['cache']=str(t/'cache')
    core.CFG['server']=str(t/'llama-server.exe')
    projects26.state_path=lambda:t/'last.json'
    src=t/'proj'
    src.mkdir()
    (src/'a.py').write_text('a=1\n')
    # prepare() checks that OpenCode is in PATH; the agent itself is not run here.
    with patch('work.shutil.which',return_value='opencode'):
        folder=work.prepare(src,'m','http://x',4096,'dev','task',lambda m:None)
    (folder/'a.py').write_text('a=2\n')
    app=manager.Manager()
    async with app.run_test(size=(122,45)) as p:
        w=app.w
        await p.pause(.3)
        app.current=folder
        app.screenjob('finished')
        w('applyjob').display=True
        await app.dispatch('applyjob')
        assert w('applyconfirm').display and 'a.py' in str(w('applywarning').content),app.lastmsg
        assert (src/'a.py').read_text()=='a=1\n'
        await app.dispatch('cancelapply')
        assert not w('applyconfirm').display and (src/'a.py').read_text()=='a=1\n'
        await app.dispatch('confirmapply')
        assert (src/'a.py').read_text()=='a=1\n' and 'Повторите' in app.lastmsg,app.lastmsg
        await app.dispatch('applyjob')
        (folder/'a.py').write_text('a=3\n')
        await app.dispatch('confirmapply')
        assert (src/'a.py').read_text()=='a=1\n' and 'изменились' in app.lastmsg,app.lastmsg
        await app.dispatch('applyjob')
        await app.dispatch('confirmapply')
        assert (src/'a.py').read_text()=='a=3\n' and not w('applyjob').display,app.lastmsg
        assert 'перенесены' in app.lastmsg
        print('UI apply PASS')

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d).resolve()))

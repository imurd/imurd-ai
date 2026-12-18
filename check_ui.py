import asyncio, tempfile, os
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import manager,core,work
from textual.widgets import TabbedContent
async def main(t):
    manager.STATE=t/'state.json'
    core.DB=t/'db'
    work.PREF=t/'prefs'
    work.RUNS=t/'jobs'
    core.CFG['cache']=str(t/'cache')
    core.CFG['server']=str(t/'llama-server.exe')
    app=manager.Manager()
    async with app.run_test(size=(80,24)) as p:
        w=app.w
        await p.pause(.35)
        assert w('fixmodel').display
        f=t/'cache/models--a--b/snapshots/abc/Qwen3.8-35B-A3B-Q4_K_M.gguf'
        f.parent.mkdir(parents=True)
        f.write_bytes(b'GGUF')
        Path(core.CFG['server']).touch()
        assert w('sourcekind').value=='own' and not w('jobtext').text
        w('sourcekind').value='demo'
        app.action_rescan()
        with patch('ui24.shutil.which',return_value='stub'):
            await p.pause(.75)
            assert w('runjobs').region.bottom<=23 and not w('runjobs').disabled
            with patch('ui24.subprocess') as fake:
                fake.run.return_value=SimpleNamespace(returncode=1,stdout='')
                assert await p.click('#runjobs')
                await p.pause(.5)
                assert app.stage=='finished' and 'Docker' in str(w('resulthelp').content)
                assert await p.click('#backjob')
                await p.pause(.3)
            assert app.stage=='form'
            w('advanced').collapsed=True
            w('sourcekind').value='own'
            await p.pause(.5)
            assert not w('jobtext').text and w('runjobs').disabled
            w('src').value=str(t)
            w('jobtext').load_text('my draft')
            await p.pause(.8)
            assert not w('runjobs').disabled
            w('sourcekind').value='demo'
            await p.pause(.4)
            assert 'AGENTS.md' in w('jobtext').text
            w('sourcekind').value='own'
            await p.pause(.5)
            assert w('jobtext').text=='my draft'
            await p.resize_terminal(140,42)
            for tab in ('chat','main','updates','more'):
                assert await p.click('#--content-tab-'+tab)
                await p.pause(.3)
            for page in ('profiles','tools','laboratory','code','tests'):
                w('section').value=page
                await p.pause(.25)
                assert w(page).region.height>0,page
            print('PASS')
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d)))

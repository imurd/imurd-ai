"""Hidden checks of a bench task, the same for every tool: hidden.py (Python unittest), hidden.test.mjs (node --test)
or hidden_page.js (a script appended to the page, run in the headless browser at phone width).
judge(folder, task_dir) -> (hidden passed, visible checks passed, short output)."""
import json,re,shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import preview,work

def run(args,cwd):
    return subprocess.run(args,cwd=cwd,capture_output=True,text=True,errors='replace',timeout=180,shell=isinstance(args,str))

def visible(folder):
    """The project's own checks: python tests or the npm test script. A project without them passes."""
    if (folder/'package.json').is_file():
        r=run('npm test',folder)
        return r.returncode==0
    if work.has_python_tests(folder):
        return run([sys.executable,'-B','-m','unittest','discover','-q'],folder).returncode==0
    return True

def judge(folder,task_dir):
    if (task_dir/'hidden.py').is_file():
        (folder/'test_zz_hidden.py').write_bytes((task_dir/'hidden.py').read_bytes())
        h=run([sys.executable,'-B','-m','unittest','-q','test_zz_hidden'],folder)
        (folder/'test_zz_hidden.py').unlink()
        return h.returncode==0,visible(folder),(h.stdout+h.stderr)[-600:]
    if (task_dir/'hidden.test.mjs').is_file():
        target=folder/'zz_hidden.test.mjs'
        target.write_bytes((task_dir/'hidden.test.mjs').read_bytes())
        h=run(['node','--test',target.name],folder)
        target.unlink()
        return h.returncode==0,visible(folder),(h.stdout+h.stderr)[-600:]
    if (task_dir/'hidden_page.js').is_file():
        return page(folder,task_dir)
    raise ValueError('Нет скрытой проверки в '+str(task_dir))

def page(folder,task_dir):
    exe=preview.browser()
    if not exe:raise ValueError('Для проверки страницы нужен Edge, Chrome или Chromium')
    with tempfile.TemporaryDirectory() as tmp:
        site=Path(tmp)/'site'
        shutil.copytree(folder,site,ignore=shutil.ignore_patterns('.git','node_modules'))
        index=site/'index.html'
        if not index.is_file():return False,True,'нет index.html'
        (site/'zz_hidden.js').write_bytes((task_dir/'hidden_page.js').read_bytes())
        html=index.read_text(encoding='utf8',errors='replace')
        html=html.replace('</body>','<script src="zz_hidden.js"></script></body>') if '</body>' in html else html+'<script src="zz_hidden.js"></script>'
        index.write_text(html,encoding='utf8')
        url,server=preview.serve(site)
        try:console=preview.shoot(exe,url,Path(tmp)/'shot.png',390,844)
        finally:server.shutdown()
    result=next((m for m in console if 'HIDDEN-RESULT' in m),'')
    errors=[m for m in console if work.PAGE_ERROR.search(m) and 'HIDDEN-RESULT' not in m]
    try:data=json.loads(re.search(r'HIDDEN-RESULT (\{.*\})',result)[1].replace('\\"','"'))
    except (TypeError,ValueError):data={}
    ok=bool(data) and all(data.values()) and not errors
    return ok,not errors,json.dumps(data,ensure_ascii=False)+(' · ошибки консоли: '+'; '.join(errors[:3]) if errors else '')

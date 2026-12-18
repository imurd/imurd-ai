import check_support;check_support.isolate()
import asyncio,tempfile,sys,json,threading
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
sys.path.insert(0,str(Path(__file__).resolve().parent))
import manager,core,work,projects

seen=[]
script={'mode':'answer'}
class H(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        seen.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
        self.send_response(200);self.send_header('Content-Type','text/event-stream');self.end_headers()
        chunks=[{'reasoning_content':'хм '}]*30
        if script['mode']=='answer':chunks+=[{'content':'При'},{'content':'вет'}]
        for i,d in enumerate(chunks):
            fin='length' if script['mode']=='think' and i==len(chunks)-1 else None
            self.wfile.write(b'data: '+json.dumps({'choices':[{'delta':d,'finish_reason':fin}]}).encode()+b'\n\n')
        self.wfile.write(b'data: [DONE]\n\n')

class FakeServer:
    active=(Path('e.exe'),Path('model.gguf'),'p')
    def alive(self):return True
    def stop(self):pass

async def main(t):
    srv=ThreadingHTTPServer(('127.0.0.1',0),H)
    threading.Thread(target=srv.serve_forever,daemon=True).start()
    core.URL=f'http://127.0.0.1:{srv.server_address[1]}'
    manager.STATE=core.STATE=t/'state.json'
    core.DB=t/'db';work.PREF=t/'prefs';work.RUNS=t/'jobs'
    core.CFG['cache']=str(t/'cache');core.CFG['server']=str(t/'llama-server.exe')
    projects.state_path=lambda:t/'last.json'
    app=manager.Manager()
    async with app.run_test(size=(122,45)) as p:
        await p.pause(.3)
        app.s=FakeServer();app.limit=32768
        w=app.w
        w('prompt').value='Привет'
        await app.chat()
        assert app.dialog[-1]=={'role':'assistant','content':'Привет'},app.dialog
        assert seen[-1]['chat_template_kwargs']=={'enable_thinking':True} and seen[-1]['max_tokens']==8192,seen[-1]
        assert all('хм' not in m['content'] for m in app.dialog)
        script['mode']='think'
        w('prompt').value='Сложный вопрос'
        app.lastmsg=''
        await app.chat()
        assert 'размышления' in app.lastmsg and len(app.dialog)==2,app.lastmsg
        script['mode']='answer'
        w('nothink').value=True
        w('prompt').value='Быстро'
        await app.chat()
        assert seen[-1]['chat_template_kwargs']=={'enable_thinking':False} and seen[-1]['max_tokens']==1024
        assert app.dialog[-1]['content']=='Привет' and len(app.dialog)==4
        print('chat PASS')
    srv.shutdown()

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    asyncio.run(main(Path(d)))

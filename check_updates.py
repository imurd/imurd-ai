import check_support;check_support.isolate()
from unittest.mock import patch
from pathlib import Path
from io import BytesIO
import tempfile,zipfile,hashlib,updates
def asset(key,files):
    buf=BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for file in files:
            z.writestr(file,b'test')
    blobs[key]=buf.getvalue()
    return dict(name=key,size=len(blobs[key]),browser_download_url=key,digest='sha256:'+hashlib.sha256(blobs[key]).hexdigest())
blobs={}
release={'tag_name':'b123','assets':[asset('llama-b123-bin-win-cuda-12.4-x64.zip',['llama-server.exe']),asset('cudart-llama-bin-win-cuda-12.4-x64.zip',['cudart64_12.dll'])]}
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    root=Path(d)
    with patch.object(updates,'info',return_value=release),patch.object(updates,'fetch',side_effect=lambda k:BytesIO(blobs[k])),patch('subprocess.run') as run:
        run.return_value.stdout=b'CUDA0'
        run.return_value.returncode=0
        old=root/'versions/b122/llama-server.exe'
        old.parent.mkdir(parents=True)
        old.write_bytes(b'original')
        assert updates.engine(root/'versions',print).exists()
        release['tag_name']='b123'
        assert old.read_bytes()==b'original'
    data=b'GGUFtest'
    meta={'sha':'b'*40,'siblings':[dict(rfilename='a.gguf',size=len(data),lfs=dict(sha256=hashlib.sha256(data).hexdigest()))]}
    with patch.object(updates,'info',return_value=meta),patch.object(updates,'fetch',side_effect=lambda k:BytesIO(data)):
        old=root/'models--a--b/snapshots/abc/a.gguf'
        old.parent.mkdir(parents=True)
        old.write_bytes(b'GGUForiginal')
        assert updates.model(root/'models',old,print).read_bytes()==data
        meta['sha']='c'*40
        meta['siblings'][0]['lfs']['sha256']='0'*64
        try:
            updates.model(root/'models',old,print)
            raise AssertionError()
        except ValueError:
            pass
        assert old.read_bytes()==b'GGUForiginal'
    # an interrupted download continues from its partial file with a Range request
    data=b'GGUF'+bytes(range(256))*40
    digest=hashlib.sha256(data).hexdigest()
    meta={'sha':'d'*40,'siblings':[dict(rfilename='r.gguf',size=len(data),lfs=dict(sha256=digest))]}
    asked=[]
    def ranged(url,start=0):
        asked.append(start)
        r=BytesIO(data[start:])
        r.status=206 if start else 200
        return r
    dest=root/'cache/models--r--s/snapshots'/('d'*40)/'r.gguf'
    dest.parent.mkdir(parents=True)
    part=dest.with_name(dest.name+f'.{digest[:12]}.part')
    part.write_bytes(data[:3000])
    with patch.object(updates,'info',return_value=meta),patch.object(updates,'fetch',side_effect=ranged):
        assert updates.fetch_model(root/'cache','r/s','r.gguf',lambda m:None).read_bytes()==data
    assert asked==[3000] and not part.exists(),asked
    # a server that ignores Range sends the whole file: the partial bytes are not counted twice
    dest.unlink()
    part.write_bytes(data[:3000])
    with patch.object(updates,'info',return_value=meta),patch.object(updates,'fetch',side_effect=lambda url,start=0:setattr(r:=BytesIO(data),'status',200) or r):
        assert updates.fetch_model(root/'cache','r/s','r.gguf',lambda m:None).read_bytes()==data
    print('PASS')

from replace import swap_build,tag_for
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
    base=Path(d)
    exe=base/'llama-server.exe'
    exe.write_bytes(b'original')
    other=base/'custom.dll'
    other.write_bytes(b'keep')
    stage=base/'staged'
    stage.mkdir()
    for fail in (True,False):
        (stage/exe.name).write_bytes(b'new')
        (stage/'ggml.dll').write_bytes(b'library')
        try:
            with swap_build(exe,stage/exe.name,'b123'):
                assert tag_for(exe)=='b123'
                if fail:raise RuntimeError('bad launch')
        except RuntimeError:
            assert fail and exe.read_bytes()==b'original' and not (base/'ggml.dll').exists()
        assert other.read_bytes()==b'keep'
        assert not list(base.glob('.localai-rollback-*'))
    assert exe.read_bytes()==b'new'
    print('Replacement PASS')

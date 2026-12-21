import check_support
import io,struct,tempfile
from pathlib import Path
import gguf,hardware

def build(tensors,meta_bytes=0):
    """A GGUF file: a string key of meta_bytes (like a tokenizer) and tensors [(name, data bytes)], aligned to 32."""
    s=lambda t:struct.pack('<Q',len(t))+t.encode()
    out=b'GGUF'+struct.pack('<IQQ',3,len(tensors),2)
    out+=s('general.alignment')+struct.pack('<II',4,32)
    out+=s('tokenizer.ggml.big')+struct.pack('<I',8)+s('x'*meta_bytes)
    offset=0
    for name,size in tensors:
        out+=s(name)+struct.pack('<I',1)+struct.pack('<Q',size)+struct.pack('<IQ',0,offset)
        offset+=-(-size//32)*32
    out+=b'\0'*(-len(out)%32)
    for _,size in tensors:out+=b'\1'*size+b'\0'*(-size%32)
    return out

def main():
    data=build([('blk.0.attn.weight',100),('per_layer_token_embd.weight',5000),('output.weight',64)],meta_bytes=600000)
    sizes=gguf.tensors(data,len(data))
    # Sizes come from the offsets, padding included: the last tensor runs to the end of the file.
    assert sizes=={'blk.0.attn.weight':128,'per_layer_token_embd.weight':5024,'output.weight':64},sizes
    try:
        gguf.tensors(data[:1000],len(data))
        raise AssertionError('a cut header must ask for more bytes')
    except gguf.Short:pass
    assert gguf.lazy_bytes(sizes)==5024
    # The header is longer than the first read: the reader grows until it fits.
    assert gguf.lazy_bytes(gguf.read_header(lambda n:data[:n],len(data)))==5024
    opened=[]
    def open_url(url,count):
        opened.append(count)
        return io.BytesIO(data[:count])
    assert gguf.remote_lazy('http://x/a.gguf',len(data),open_url)==5024 and len(opened)==1
    with tempfile.TemporaryDirectory() as d:
        a,b=Path(d)/'m-00001-of-00002.gguf',Path(d)/'m-00002-of-00002.gguf'
        a.write_bytes(build([],meta_bytes=2000000))
        b.write_bytes(data)
        assert gguf.local_lazy([a,b])==5024
        b.write_bytes(b'not a gguf')
        assert gguf.local_lazy([a,b])==0
    # Memory counts the model without its on-demand table.
    entry=dict(gib=30.6,lazy_gib=10.7,active_gib=1.8)
    assert abs(hardware.resident(entry)-19.9)<1e-9 and hardware.resident(dict(gib=5))==5
    hw=dict(ram_gib=24,cores=8,threads=16,gpus=[dict(name='GPU',vendor='NVIDIA',vram_mib=8192,integrated=False)],cuda=(13,5))
    assert hardware.rate(entry,hw,'cuda-13.5')[0] and not hardware.rate(dict(entry,lazy_gib=0),hw,'cuda-13.5')[0]
    print('gguf PASS')

if __name__=='__main__':main()

"""Pull Overture row groups overlapping Texas over plain HTTPS range reads."""
import cfg
import sys,io,re,requests,struct,time
from concurrent.futures import ThreadPoolExecutor
import pyarrow as pa, pyarrow.parquet as pq, pyarrow.compute as pc
B="https://overturemaps-us-west-2.s3.amazonaws.com/"; REL="release/2026-12-16.0/"
import json; W,S,E,N=json.load(open('area.json'))['bbox']
theme,cols,out=sys.argv[1],sys.argv[2].split(","),sys.argv[3]
flt=sys.argv[4] if len(sys.argv)>4 else None
import threading; L=threading.local()
def sess():
    if not hasattr(L,"s"): L.s=requests.Session()
    return L.s
def rng(url,a,b):
    for k in range(5):
        try:
            r=sess().get(url,headers={"Range":f"bytes={a}-{b-1}"},timeout=60); r.raise_for_status(); return r.content
        except Exception as e:
            err=e; time.sleep(1+k)
    raise err
class F(io.RawIOBase):
    """Seekable HTTP file, small ranges; pyarrow pre-buffers column chunks."""
    def __init__(s,url,size,tail): s.u,s.n,s.p,s.t=url,size,0,tail
    def seekable(s): return True
    def readable(s): return True
    def seek(s,o,w=0): s.p=o if w==0 else (s.p+o if w==1 else s.n+o); return s.p
    def tell(s): return s.p
    def read(s,k=-1):
        if k<0:k=s.n-s.p
        e=min(s.n,s.p+k); ts=s.n-len(s.t)
        d=s.t[s.p-ts:e-ts] if s.p>=ts else rng(s.u,s.p,e)
        s.p=e; return d
r=requests.get(B,params={"list-type":2,"prefix":REL+theme+"/"}).text
files=[(k,int(z)) for k,z in re.findall(r"<Key>([^<]+\.parquet)</Key>.*?<Size>(\d+)</Size>",r)]
def meta(f):
    u=B+f[0]; t=rng(u,f[1]-8,f[1]); n=struct.unpack("<I",t[:4])[0]
    t=rng(u,f[1]-8-n,f[1]); m=pq.ParquetFile(F(u,f[1],t)); md=m.metadata
    ix={md.schema.column(i).path:i for i in range(md.num_columns)}; keep=[]
    for g in range(md.num_row_groups):
        st=lambda c:md.row_group(g).column(ix["bbox."+c]).statistics
        if st("xmin").min<=E and st("xmax").max>=W and st("ymin").min<=N and st("ymax").max>=S: keep.append(g)
    return u,f[1],t,keep
t0=time.time()
with ThreadPoolExecutor(24) as p: ms=list(p.map(meta,files))
jobs=[(u,n,t,g) for u,n,t,k in ms for g in k]
print(theme,len(files),"files",len(jobs),"row groups",round(time.time()-t0),"s",flush=True)
def get(j):
    u,n,t,g=j; tb=pq.ParquetFile(F(u,n,t),pre_buffer=True).read_row_group(g,columns=cols+["bbox"])
    b=tb["bbox"].combine_chunks(); f=lambda c:pc.struct_field(b,c)
    m=pc.and_(pc.and_(pc.less_equal(f("xmin"),E),pc.greater_equal(f("xmax"),W)),pc.and_(pc.less_equal(f("ymin"),N),pc.greater_equal(f("ymax"),S)))
    tb=tb.filter(m)
    if flt: tb=tb.filter(pc.equal(tb["subtype"],flt))
    return tb
import os,multiprocessing as mp
def one(ij):
    i,j=ij; o=f"{out}/{i:04d}.parquet"
    if not os.path.exists(o):
        t=get(j); pq.write_table(t,o+".tmp"); os.replace(o+".tmp",o)
    return 1
if __name__=="__main__":
    with mp.get_context("fork").Pool(cfg.CORES) as p: n=sum(p.imap_unordered(one,list(enumerate(jobs))[::1]))
    print(n,round(time.time()-t0),"s")

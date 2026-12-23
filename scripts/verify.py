"""1) exhaustive engine run over every road candidate of three parks vs what the search found. 2) our spot scores vs the app's own analyze()."""
import sys,pickle,time; sys.path.insert(0,'/home/user/pota'); a=sys.argv; sys.argv=['x']
import numpy as np, multiprocessing as mp, run, score as S
def ex(ref):
    d,w,k=run.cands(ref); d=d[::max(1,len(d)//260)]; g=run.B[ref][1]; la=np.array([x[0] for x in d]); lo=np.array([x[1] for x in d]); T=S.targets(g.centroid.y,g.centroid.x); H=S.plan(T)
    D=S.Dem(lo.min()-.001,la.min()-.001,lo.max()+.001,la.max()+.001); P={h:S.profiles_for(D,la,lo,h) for h in H}
    e,x,_=S.combine(T,{h:np.array([S.run_engine(p) for p in P[h]]) for h in H}); o=pickle.load(open(f'work/fin/{ref}.pkl','rb'))['res']['drive']
    return ref,o['n'],len(d),'exhaustive best E/DX (single point)',round(e.max(),1),round(x.max(),1),'search best single-point E/DX',round(max(s['emax'] for s in o['spots']),1),round(max(s['dmax'] for s in o['spots']),1),'robust',round(o['best_east']['east'],1),round(o['best_dx']['dx'],1)
with mp.Pool(4) as p:
    for r in p.imap_unordered(ex,a[1:]): print(*r,flush=True)

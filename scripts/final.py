"""Glitch-proof the stored spots: trimmed mean of the 5 points, reselect, re-check suspicious region values with medians."""
import sys,glob,pickle,math,os; sys.path.insert(0,'/home/user/pota')
import numpy as np, multiprocessing as mp
def fix(f):
    import score as S
    o=pickle.load(open(f,'rb')); sus=0
    for m in o['res'].values():
        for s in m['spots']:
            s.setdefault('e5',s['east']); s.setdefault('d5',s['dx'])
            s['east']=(5*s['e5']-s['emin']-s['emax'])/3; s['dx']=(5*s['d5']-s['dmin']-s['dmax'])/3
        R=m['spots']; m['best_east']=max(R,key=lambda r:r['east']); m['best_dx']=max(R,key=lambda r:r['dx']); m['best_both']=max(R,key=lambda r:r['east']+r['dx'])
        m['worst_east']=min(R,key=lambda r:r['east']); m['worst_dx']=min(R,key=lambda r:r['dx']); m['worst_both']=min(R,key=lambda r:r['east']+r['dx'])
        for s in {id(x):x for x in(m['best_east'],m['best_dx'],m['best_both'],m['worst_east'],m['worst_dx'],m['worst_both'])}.values():
            if max(s['reg'].values())>12 or s['emax']-s['emin']>5 or s['dmax']-s['dmin']>5:
                sus+=1; dy=20/111320; dx=dy/math.cos(math.radians(s['lat'])); la=s['lat']+dy*np.array([0,1,-1,0,0]); lo=s['lon']+dx*np.array([0,0,0,1,-1])
                D=S.Dem(lo.min()-.001,la.min()-.001,lo.max()+.001,la.max()+.001); T=S.targets(s['lat'],s['lon'])
                G={h:np.array([S.run_engine(p) for p in S.profiles_for(D,la,lo,h)]) for h in S.plan(T)}
                e,d,reg=S.combine(T,G); s['reg']={k:float(np.median(v)) for k,v in reg.items()}; s['peak']=float(max(g.max() for g in G.values()))
    os.makedirs('work/fin',exist_ok=True); pickle.dump(o,open('work/fin/'+os.path.basename(f),'wb')); return o['name'],sus
if __name__=='__main__':
    with mp.Pool(4) as p: r=p.map(fix,glob.glob('work/res/*.pkl'))
    print(len(r),'parks',sum(x[1] for x in r),'spots re-checked')

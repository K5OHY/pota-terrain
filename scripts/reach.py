"""Which mapped roads can a car actually reach from the public network? Writes work/reach.pkl: ref -> (reachable ids, reachable without passing a gate ids)."""
import pickle,math,shapely
from shapely import wkb
import sys; sys.argv=['x']; sys.path.insert(0,'/home/user/pota')
from run import private,DRIVE,HWY,WALK,B,RD
gates=pickle.load(open('work/gates.pkl','rb')); T=shapely.STRtree(gates)
CAR=DRIVE|HWY|{'track','unknown'}
def comp(segs,bbox,cut):
    par={}
    def fd(a):
        while par.setdefault(a,a)!=a: par[a]=par[par[a]]; a=par[a]
        return a
    key=lambda c:(round(c[0],6),round(c[1],6)); ok=set()
    for i,l,cl in segs:
        cs=[key(c) for c in l.coords]; prev=None
        for c in cs:
            if c in cut: prev=None; continue
            fd(c)
            if prev is not None: par[fd(c)]=fd(prev)
            prev=c
            if cl in HWY or not(bbox[0]<=c[0]<=bbox[2] and bbox[1]<=c[1]<=bbox[3]): ok.add(c)
    good={fd(c) for c in ok}; return lambda c:(c in par) and fd(c) in good, key
def reach(ref):
    g=B[ref][1]; bb=g.buffer(.002).bounds; segs=[(i,wkb.loads(b),cl) for i,(cl,n,ar,b) in enumerate(RD.get(ref,[])) if cl in CAR and not private(ar)]
    segs=[s for s in segs if s[1].geom_type=='LineString']; near=[gates[i] for i in T.query(shapely.box(*bb))]
    f,key=comp(segs,bb,set()); allv=shapely.STRtree([l for _,l,_ in segs]); cut=set()
    for p in near:
        for j in allv.query(p.buffer(.00003)):
            l=segs[j][1]
            if l.distance(p)<.00002: cut.add(key(min(l.coords,key=lambda c:(c[0]-p.x)**2+(c[1]-p.y)**2)))
    h,_=comp(segs,bb,cut)
    # a segment counts by majority of its vertices
    fr=lambda fn,l:sum(fn(key(c)) for c in l.coords)/len(l.coords)>=.5
    return {i for i,l,_ in segs if fr(f,l)},{i for i,l,_ in segs if fr(h,l)}
if __name__=='__main__':
    R={r:reach(r) for r in B if B[r][1] is not None}; pickle.dump(R,open('work/reach.pkl','wb'))
    import glob; from shapely.geometry import Point
    n=orph=gated=0; big=[]
    for f in sorted(glob.glob('work/fin/*.pkl')):
        o=pickle.load(open(f,'rb')); r=o['ref']; 
        for k in('best_east','best_dx'):
            s=o['res']['drive'][k] if 'drive' in o['res'] else None
            if not s or s['kind'] in('grounds','edge near road'): continue
            p=Point(s['lon'],s['lat']); i=min((i for i,x in enumerate(RD[r]) if x[0] in CAR),key=lambda i:wkb.loads(RD[r][i][3]).distance(p)); n+=1
            if i not in R[r][0]: orph+=1; big.append((o['name'],k,'ORPHAN',s['road'],round(s['east'],1)))
            elif i not in R[r][1]: gated+=1; big.append((o['name'],k,'gate',s['road'],round(s['east'],1)))
    print(n,'orphan',orph,'gated',gated); print(*big,sep='\n')

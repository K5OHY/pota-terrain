import sys,os,pickle,math,time; sys.path.insert(0,'/home/user/pota')
import numpy as np, shapely, score as S
from shapely import wkb
from shapely.geometry import Point
from shapely.ops import nearest_points
B=pickle.load(open('work/bounds.pkl','rb')); RD=pickle.load(open('work/roads.pkl','rb'))
REACH=pickle.load(open('work/reach.pkl','rb')) if os.path.exists('work/reach.pkl') else {}   # roads linked to the public network
DRIVE={'service','residential','unclassified','tertiary','living_street'}; HWY={'primary','secondary'}
WALK={'path','footway','steps','bridleway','cycleway','pedestrian'}
def private(ar): return bool(ar) and ("as_private" in ar or "as_employee" in ar or ("'access_type': denied" in ar and "'when': NULL" in ar))
def along(geoms,step,la0):
    k=111320; cx=math.cos(math.radians(la0)); out=[]
    for g,tag in geoms:
        for l in (g.geoms if hasattr(g,'geoms') else [g]):
            if l.geom_type!='LineString' or l.is_empty: continue
            L=l.length*k; n=max(1,int(L/step))
            for i in range(n+1 if n>1 else 1):
                p=l.interpolate((i+.5*(n==1))/n,normalized=True); out.append((p.y,p.x,tag))
    seen={};
    for y,x,t in out: seen.setdefault((round(y*k/(step*.6)),round(x*k*cx/(step*.6))),(y,x,t))
    return list(seen.values())
def grid(g,step):
    la0=g.centroid.y; dy=step/111320; dx=dy/math.cos(math.radians(la0)); w,s,e,n=g.bounds; X,Y=np.meshgrid(np.arange(w+dx/2,e,dx),np.arange(s+dy/2,n,dy))
    m=shapely.contains_xy(g,X.ravel(),Y.ravel()); L=list(zip(Y.ravel()[m],X.ravel()[m])) or [(g.representative_point().y,g.representative_point().x)]
    return [(y,x,('grounds','')) for y,x in L]
def cands(ref):
    p,g,src,acc,_=B[ref]; shapely.prepare(g); la0=g.centroid.y; dr=[];wk=[];hw=[];near=[];tr=[]
    ok=REACH.get(ref,(set(),))[0]; ok=ok if any(RD[ref][i][0] in DRIVE for i in ok) else None
    for i0,(cl,n,ar,b) in enumerate(RD.get(ref,[])):
        l=wkb.loads(b); near.append(l)
        if not g.intersects(l): continue
        i=g.intersection(l); pr=private(ar)
        if cl in WALK: wk.append((i,(cl,n or '')))
        elif pr or (cl in DRIVE and ok is not None and i0 not in ok): wk.append((i,('closed road',n or '')))
        elif cl in DRIVE: dr.append((i,(cl,n or '')))
        elif cl in('track','unknown'): tr.append((i,(cl,n or '')))
        elif cl in HWY: hw.append((i,(cl,n or '')))
    
    if dr: wk+=tr      # dirt tracks count as on foot unless they are the only way in
    else: dr=tr
    km2=g.area*111.32**2*math.cos(math.radians(la0)); d=along(dr,45,la0)
    if km2<.4: d=grid(g,max(20,min(45,math.sqrt(km2*1e6/60)))); 
    elif not d and hw: d=along(hw,60,la0)
    elif not d and near:
        # no road inside: ground within 150 m of an outside road
        u=shapely.union_all(near).buffer(150/111320); q=g.intersection(u); d=[(y,x,('edge near road','')) for y,x,_ in grid(q,60)] if not q.is_empty else []
    w=along(wk,60,la0) if km2>=.4 else []
    if not d and not w: w=[(y,x,('no road or trail mapped','')) for y,x,_ in grid(g,max(100,math.sqrt(km2*1e6/400)))]
    return d,w,km2
def one(ref):
    f=f'work/res/{ref}.pkl'
    if os.path.exists(f): return ref,0
    t0=time.time(); p,g,src,acc,_=B[ref]; d,w,km2=cands(ref); rs=np.random.default_rng(int(ref[3:]))
    T=S.targets(g.centroid.y,g.centroid.x); H=S.plan(T); res={}
    allp=d+w; la=np.array([a[0] for a in allp]); lo=np.array([a[1] for a in allp])
    # huge parks (Big Bend) are cut into 0.25 deg cells so the terrain fits in memory
    cell=[(math.floor(y*4),math.floor(x*4)) for y,x in zip(la,lo)]; dem={}
    for c in set(cell): i=[k for k in range(len(cell)) if cell[k]==c]; dem[c]=S.Dem(lo[i].min()-.001,la[i].min()-.001,lo[i].max()+.001,la[i].max()+.001)
    def prof(y,x,c,h): return S.profiles_for(dem[c],np.array(y),np.array(x),h)
    pe=np.full(len(allp),np.nan); pd=np.full(len(allp),np.nan)
    scan=np.ones(len(allp),bool)
    for I0 in(np.arange(len(d)),np.arange(len(d),len(allp))):
        if len(I0)>9000: scan[I0]=False; scan[rs.choice(I0,9000,replace=False)]=True      # huge forests: 9,000 per mode, then local search
    for c in dem:
        idx=np.array([k for k in range(len(cell)) if cell[k]==c and scan[k]])
        if not len(idx): continue
        for a in range(0,len(idx),800):
            i=idx[a:a+800]; pe[i],pd[i]=S.proxy_score(T,{h:prof(la[i],lo[i],c,h) for h in H})
    cache={}
    def ev(y,x,c):
        k=(round(y,6),round(x,6))
        if k not in cache:
            G={h:S.run_engine(prof([y],[x],c,h)[0]) for h in H}; e,dx,reg=S.combine(T,G); cache[k]=(float(e),float(dx),{a:float(b) for a,b in reg.items()})
        return cache[k]
    for mode,rng in(('drive',range(len(d))),('walk',range(len(d),len(allp)))):
        I=np.array(rng)
        if not len(I): continue
        Q=I[scan[I]]; ran=rs.choice(I,min(14,len(I)),replace=False)
        sel=set(Q[np.argsort(-pe[Q])[:20]])|set(Q[np.argsort(-pd[Q])[:20]])|set(Q[np.argsort(pe[Q])[:14]])|set(Q[np.argsort(pd[Q])[:14]])|set(ran)
        val={k:ev(la[k],lo[k],cell[k]) for k in sel}
        for _ in range(2):          # neighbours of the best and worst so far
            best=set(sorted(val,key=lambda k:val[k][0])[:2])|set(sorted(val,key=lambda k:val[k][1])[:2])|set(sorted(val,key=lambda k:-val[k][0])[:3])|set(sorted(val,key=lambda k:-val[k][1])[:3]); add=[]
            for b in best:
                dist=np.hypot((la[I]-la[b])*111320,(lo[I]-lo[b])*111320*math.cos(math.radians(la[b]))); j=I[np.argsort(dist)[:7]]
                add+=[k for k in j if k not in val and np.hypot((la[k]-la[b])*111320,(lo[k]-lo[b])*95000)<200]
            for k in set(add): val[k]=ev(la[k],lo[k],cell[k])
        def robust(k):              # mean over the spot and 4 points 20 m away: a real spot isn't one GPS point
            dy=20/111320; dx=dy/math.cos(math.radians(la[k])); q=[val[k]]+[ev(la[k]+a*dy,lo[k]+b*dx,cell[k]) for a,b in((1,0),(-1,0),(0,1),(0,-1))]
            e=[z[0] for z in q]; x=[z[1] for z in q]
            return dict(lat=round(float(la[k]),5),lon=round(float(lo[k]),5),kind=allp[k][2][0],road=allp[k][2][1],east=float(np.mean(e)),dx=float(np.mean(x)),emin=min(e),emax=max(e),dmin=min(x),dmax=max(x),reg={a:float(np.mean([z[2][a] for z in q])) for a in q[0][2]},elev=float(prof([la[k]],[lo[k]],cell[k],0)[0,0]))
        fin={}
        for key in(lambda v:v[0],lambda v:v[1],lambda v:v[0]+v[1]):
            for k in sorted(val,key=lambda k:-key(val[k]))[:4]: fin.setdefault(k,None)
            for k in sorted(val,key=lambda k:key(val[k]))[:3]: fin.setdefault(k,None)
        R=[robust(k) for k in fin]
        res[mode]=dict(n=len(I),spots=R,best_east=max(R,key=lambda r:r['east']),best_dx=max(R,key=lambda r:r['dx']),best_both=max(R,key=lambda r:r['east']+r['dx']),
            typ_east=float(np.median([val[k][0] for k in ran])),typ_dx=float(np.median([val[k][1] for k in ran])),engine=len(val),
            proxy_gap=(max(v[0] for v in val.values())-max(val[k][0] for k in ran)))
    out=dict(ref=ref,name=p['name'],pin=(float(p['latitude']),float(p['longitude'])),src=src,acc=acc,km2=km2,res=res,heads=H,sec=time.time()-t0)
    pickle.dump(out,open(f+'.tmp','wb')); os.replace(f+'.tmp',f); return ref,out['sec']
if __name__=='__main__':
    import multiprocessing as mp
    L=sys.argv[1:] or sorted([r for r in B if B[r][1] is not None and not B[r][1].is_empty],key=lambda r:-len(RD.get(r,[])))
    with mp.Pool(4) as pool:
        for r,s in pool.imap_unordered(one,L): print(r,round(s),flush=True)

"""Find each park's best and worst spots. Every candidate is screened with a quick formula; the leaders then race on the
real engine, heaviest headings first, and drop out once they can't win."""
import sys,os,pickle,math,time
import numpy as np, shapely, score as S, cfg
from shapely import wkb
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
        i=g.intersection(l)
        if private(ar): continue      # marked private: never offered, not even on foot
        if cl in WALK: wk.append((i,(cl,n or '')))
        elif (cl in DRIVE and ok is not None and i0 not in ok): wk.append((i,('closed road',n or '')))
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
        near=[l for l in near if l.dwithin(g,150/111320)]; q=g.intersection(shapely.union_all([l.buffer(150/111320) for l in near])); d=[(y,x,('edge near road','')) for y,x,_ in grid(q,60)] if not q.is_empty else []
    w=along(wk,60,la0) if km2>=.4 else []
    if not d and not w: w=[(y,x,('no road or trail mapped','')) for y,x,_ in grid(g,max(100,math.sqrt(km2*1e6/400)))]
    return d,w,km2
IDX=np.arange(34)*4+3                      # the 1..34 degree bins, the only ones the score reads
CUT,KEEP,SLACK,STOP=.7,9,4.,1.      # how gently losers are dropped (dB and shares); cmp in HOW-IT-WORKS.md
def fom34(g,pc): n=min(34,len(pc)); return 10*np.log10((10**(np.asarray(g)[...,:n]/10)*np.asarray(pc)[:n]/100).sum(-1))
def proxy34(prof):
    a=S.ANG; S.ANG=a[IDX]
    try: return S.proxy(prof)
    finally: S.ANG=a
# Average engine score at each quick score, from 54,000 spots in Kansas, Oklahoma and New Mexico: the quick formula reads far too low on poor ground
CAL={'us':([-11.8,-10.5,-9.5,-8.5,-7.5,-6.5,-5.5,-4.5,-3.5,-2.5,-1.5,-.5,.5,1.5,2.5,3.5,4.5,5.5,8],[-9.4,-7,-4.8,-3.9,-2.6,-2,-1.6,-1.1,-.8,-.5,-.1,.2,.7,1.7,2.6,3.2,3.5,3.9,4.7]),
'dx':([-11.8,-10.5,-9.5,-8.5,-7.5,-6.5,-5.5,-4.5,-3.5,-2.5,-1.5,-.5,.5,1.5,2.5,3.5,4.5,5.5,8],[-9.8,-8,-6.9,-5.3,-4,-3.3,-2.2,-1.4,-.7,-.1,.3,.6,1.1,2.1,2.8,3.5,4,4.4,5.4]),
# one heading at a time, for a single DX region: 7,500 spots in the Black Hills area
'one':([-12,-9.5,-8.4,-7.5,-6.5,-5.4,-4.4,-3.5,-2.4,-1.5,-.4,.4,1.5,2.5,3.5,4.5,5.4,6.6],[-6.5,-2.6,-2.4,-2.2,-1.7,-1.5,-1.2,-.6,-.1,.5,.8,1.2,2,2.9,3.9,4.2,4.6,5.3])}
def fair(v,k): return np.interp(v,*CAL[k])
def one(ref,out='work/res'):
    t0=time.time(); p,g,src,acc,_=B[ref]; d,w,km2=cands(ref); rs=np.random.default_rng(int(ref[3:]))
    T=S.targets(g.centroid.y,g.centroid.x); H=S.plan(T); allp=d+w; la=np.array([a[0] for a in allp]); lo=np.array([a[1] for a in allp])
    f0=S.flat(); W={'u':sum(t[4] for t in T if t[1]=='US'),'x':sum(1 for t in T if t[1]!='US')}; TH={o:{} for o in'ux'}
    for t in T:
        o='u' if t[1]=='US' else 'x'; TH[o].setdefault(S.hd(t),[]).append((t[0],t[3],t[4] if o=='u' else 1.,float(S.fom(f0,t[3]))))
    ORD={o:sorted(TH[o],key=lambda h:-sum(z[2] for z in TH[o][h])) for o in'ux'}; WT={o:np.array([sum(z[2] for z in TH[o][h]) for h in ORD[o]])/W[o] for o in'ux'}
    def con(G,h,o,flat=None):       # this heading's share of the score
        s=0
        for n,pc,wt,f in TH[o][h]:
            v=S.fom(G,pc)-f if flat is None else fom34(G,pc)-fom34(flat,pc); s=s+wt*np.maximum(v,-S.BLOCK)
        return s/W[o]
    cell=[(math.floor(y*4),math.floor(x*4)) for y,x in zip(la,lo)]; dem={}
    for c in set(cell): i=[k for k in range(len(cell)) if cell[k]==c]; dem[c]=S.Dem(lo[i].min()-.001,la[i].min()-.001,lo[i].max()+.001,la[i].max()+.001)
    prof=lambda y,x,c,h:S.profiles_for(dem[c],np.array(y),np.array(x),h)
    PF=proxy34(np.zeros((1,len(S.DIST))))[0]; PC={o:np.full((len(ORD[o]),len(allp)),np.nan) for o in'ux'}; scan=np.ones(len(allp),bool)
    for I0 in(np.arange(len(d)),np.arange(len(d),len(allp))):
        if len(I0)>9000: scan[I0]=False; scan[rs.choice(I0,9000,replace=False)]=True
    def screen(idx):
        for c in dem:
            i0=np.array([k for k in idx if cell[k]==c])
            for a in range(0,len(i0),800):
                i=i0[a:a+800]
                for h in H:
                    G=proxy34(prof(la[i],lo[i],c,h))
                    for o in'ux':
                        if h in TH[o]: PC[o][ORD[o].index(h),i]=con(G,h,o,PF)
    screen(np.flatnonzero(scan)); cache={}; runs=[0]
    def eng(y,x,c,h):
        k=(round(y,6),round(x,6),h)
        if k not in cache: cache[k]=S.run_engine(prof([y],[x],c,h)[0]); runs[0]+=1
        return cache[k]
    def pt(y,x,c,o): return float(sum(con(eng(y,x,c,h),h,o) for h in ORD[o]))
    full={'u':{},'x':{}}
    def score(k,o):
        if k not in full[o]: full[o][k]=pt(la[k],lo[k],cell[k],o)
        return full[o][k]
    def race(C,o,sg,keep,bar=None):
        """Run the heaviest headings first; estimate the rest with the screening formula, corrected by the error seen so far."""
        C=[k for k in C if k not in full[o]]
        if len(C) and np.isnan(PC[o][0,C]).any(): screen([k for k in C if np.isnan(PC[o][0,k])])
        act={k:0. for k in C}; cum=np.cumsum(WT[o]); n=len(ORD[o]); cuts=sorted({int(np.searchsorted(cum,.35))+1,int(np.searchsorted(cum,.65))+1,n}); a=0
        for j,b in enumerate(cuts):
            b=min(b,n)
            for k in C:
                for h in ORD[o][a:b]: act[k]+=float(con(eng(la[k],lo[k],cell[k],h),h,o))
            a=b
            if a>=n: break
            est={k:act[k]+PC[o][a:,k].sum()+.5*(act[k]-PC[o][:a,k].sum())*(1-cum[a-1])/cum[a-1] for k in C}
            C=sorted(C,key=lambda k:-sg*est[k])[:max(keep,math.ceil(len(C)*CUT))]
            if bar is not None: C=[k for k in C if sg*(est[k]-bar)>-SLACK]
        for k in C: full[o][k]=act[k]
    def spot(k):                    # trimmed mean over the spot and 4 points 20 m away
        dy=20/111320; dx=dy/math.cos(math.radians(la[k])); P=[(la[k]+a*dy,lo[k]+b*dx) for a,b in((0,0),(1,0),(-1,0),(0,1),(0,-1))]; return P
    def rob(k,o):
        v=[pt(y,x,cell[k],o) for y,x in spot(k)]; return (sum(v)-min(v)-max(v))/3
    res={}
    for mode,rng in(('drive',range(len(d))),('walk',range(len(d),len(allp)))):
        I=np.array(rng)
        if not len(I): continue
        Q=I[scan[I]]; ran=[int(k) for k in rs.choice(I,min(14,len(I)),replace=False)]; mine=set(I.tolist())
        for k in ran: score(k,'u'); score(k,'x')
        R={'u':{},'x':{}}
        for o in'ux':
            pr=PC[o][:,Q].sum(0)
            for sg,nc in((1,20),(-1,14)):
                race([int(k) for k in Q[np.argsort(-sg*pr)[:nc]]],o,sg,KEEP if sg>0 else KEEP-3)
                for _ in range(2):
                    v={k:s for k,s in full[o].items() if k in mine}; top=sorted(v,key=lambda k:-sg*v[k])[:3 if sg>0 else 2]; add=set()
                    for b in top:
                        dist=np.hypot((la[I]-la[b])*111320,(lo[I]-lo[b])*111320*math.cos(math.radians(la[b]))); add|={int(k) for k in I[np.argsort(dist)[:7]] if dist[k-I[0]]<200}
                    race(sorted(add),o,sg,3,v[top[0]])
                v={k:s for k,s in full[o].items() if k in mine}
                bar=None                # averaged finalists in order of their own score; stop once the next can't realistically win
                for k in sorted(v,key=lambda k:-sg*v[k])[:4 if sg>0 else 3]:
                    if bar is not None and sg*(v[k]-bar)<-STOP: break
                    R[o][k]=rob(k,o); bar=R[o][k] if bar is None else sg*max(sg*bar,sg*R[o][k])
        # best and worst for both targets together
        S2=set(R['u'])|set(R['x'])
        for sg in(1,-1):
            for o,q in(('u','x'),('x','u')):
                for k in sorted(R[o],key=lambda k:-sg*R[o][k])[:2]:
                    if k not in R[q]: R[q][k]=rob(k,q)
        B2={k:R['u'][k]+R['x'][k] for k in S2 if k in R['u'] and k in R['x']}
        def info(k):
            V={o:[pt(y,x,cell[k],o) for y,x in spot(k)] for o in'ux'}; reg={}
            for h in ORD['x']:
                for n,pc,wt,f in TH['x'][h]: v=[max(float(S.fom(eng(y,x,cell[k],h),pc))-f,-S.BLOCK) for y,x in spot(k)]; reg[n]=(sum(v)-min(v)-max(v))/3
            tm=lambda v:(sum(v)-min(v)-max(v))/3
            return dict(lat=round(float(la[k]),5),lon=round(float(lo[k]),5),kind=allp[k][2][0],road=allp[k][2][1],us=tm(V['u']),dx=tm(V['x']),emin=min(V['u']),emax=max(V['u']),dmin=min(V['x']),dmax=max(V['x']),reg=reg,elev=float(prof([la[k]],[lo[k]],cell[k],0)[0,0]))
        pick=dict(best_us=max(R['u'],key=R['u'].get),best_dx=max(R['x'],key=R['x'].get),best_both=max(B2,key=B2.get),worst_us=min(R['u'],key=R['u'].get),worst_dx=min(R['x'],key=R['x'].get),worst_both=min(B2,key=B2.get))
        inf={k:info(k) for k in set(pick.values())}
        res[mode]=dict(n=len(I),spots=list(inf.values()),typ_us=float(np.median([full['u'][k] for k in ran])),typ_dx=float(np.median([full['x'][k] for k in ran])),**{a:inf[k] for a,k in pick.items()})
    o=dict(ref=ref,name=p['name'],pin=(float(p['latitude']),float(p['longitude'])),src=src,acc=acc,km2=km2,res=res,hole=any(z.hole for z in dem.values()),heads=H,sec=time.time()-t0,runs=runs[0])
    # a sample of the quick-formula scores for coloring the roads, and every full engine score, to check them against
    est={q:PC[q].sum(0) for q in'ux'}; Q=np.flatnonzero(~np.isnan(est['u']+est['x'])); Q=np.sort(np.random.default_rng(1).choice(Q,2500,replace=False)) if len(Q)>2500 else Q
    o['heat']=dict(lat=la[Q].astype(np.float32),lon=lo[Q].astype(np.float32),walk=Q>=len(d),us=est['u'][Q].astype(np.float16),dx=est['x'][Q].astype(np.float16))
    o['full']={q:[(round(float(la[k]),5),round(float(lo[k]),5),k>=len(d),round(v,2),round(float(est[q][k]),2)) for k,v in full[q].items()] for q in'ux'}
    if out:
        os.makedirs(out,exist_ok=True); f=f'{out}/{ref}.pkl'; pickle.dump(o,open(f+'.tmp','wb')); os.replace(f+'.tmp',f)
    return o
if __name__=='__main__':
    # search.py SHARD SHARDS: parks are dealt out in order of size so shards take about as long
    from concurrent.futures import ProcessPoolExecutor, as_completed      # unlike a Pool, this fails at once if a worker is killed
    i,n=(int(sys.argv[1]),int(sys.argv[2])) if len(sys.argv)>2 else (0,1)
    L=sorted([r for r in B if B[r][1] is not None and not B[r][1].is_empty],key=lambda r:(-len(RD.get(r,[])),r))[i::n]
    L=[r for r in L if not os.path.exists(f'work/res/{r}.pkl')]
    with ProcessPoolExecutor(cfg.CORES) as pool:
        for f in as_completed([pool.submit(one,r) for r in L]): o=f.result(); print(o['ref'],round(o['sec']),o['runs'],flush=True)

"""Per-park close-up relief pictures and the page's data file."""
import cfg,dem
import sys,os,pickle,json,math,glob; 
import numpy as np,shapely
from shapely import wkb
from PIL import Image,ImageDraw
import multiprocessing as mp
B=pickle.load(open('work/bounds.pkl','rb')); RD=pickle.load(open('work/roads.pkl','rb')); PW,PH=720,460
REACH=pickle.load(open('work/reach.pkl','rb')); CAR={'service','residential','unclassified','living_street','tertiary','track','unknown','primary','secondary'}
def gate(ref,s):
    """1 if the road in passes a mapped gate, 2 if no public road connection is mapped."""
    if s['kind'] in('grounds','edge near road') or not REACH[ref]: return 0
    p=shapely.Point(s['lon'],s['lat']); L=[(wkb.loads(x[3]).distance(p),i) for i,x in enumerate(RD.get(ref,[])) if x[0] in CAR]
    i=min(L)[1] if L else None
    return 0 if i is None or i in REACH[ref][1] else 1 if i in REACH[ref][0] else 2
def dots(o,ref,W,So,E,N):
    """Colored dots for the 3D view: h/<park>.bin holds x and y (0-65535 across the picture), then US and DX scores in 0.1 dB, then 1 for on foot."""
    if 'heat' not in o: return
    from search import fair
    h=o['heat']; x=(h['lon']-W)/(E-W); y=(N-h['lat'])/(N-So); ok=(x>=0)&(x<=1)&(y>=0)&(y<=1)
    if 'drive' not in o['res']: h=dict(h,walk=np.ones(len(x),bool))
    v=[]
    for k in('us','dx'): v.append(np.rint(fair(h[k],k)*10).astype(np.int8)[ok])
    os.makedirs(cfg.SITE+'/h',exist_ok=True)
    open(f'{cfg.SITE}/h/{ref}.bin','wb').write(b''.join(a.tobytes() for a in(np.rint(x[ok]*65535).astype('<u2'),np.rint(y[ok]*65535).astype('<u2'),v[0],v[1],h['walk'][ok].astype(np.uint8))))
def frame(o,g):
    """West, south, east and north edges of a park's picture: its spots, or the whole park if it is small."""
    pts=[m[b] for m in o['res'].values() for b in('best_us','best_dx','best_both','worst_us','worst_dx','worst_both')]
    la=[p['lat'] for p in pts]; lo=[p['lon'] for p in pts]; cy,cx=(min(la)+max(la))/2,(min(lo)+max(lo))/2; k=math.cos(math.radians(cy))
    gb=g.bounds; hy=max((max(la)-min(la))*1.35,.012); hx=max((max(lo)-min(lo))*k*1.35,.012*PW/PH)
    if (gb[3]-gb[1])<.06 and (gb[2]-gb[0])*k<.09: cy,cx=(gb[1]+gb[3])/2,(gb[0]+gb[2])/2; hy=max(hy,(gb[3]-gb[1])*1.12); hx=max(hx,(gb[2]-gb[0])*k*1.12)
    hy=max(hy,hx*PH/PW); hx=hy*PW/PH
    return cx-hx/2/k,cy-hy/2,cx+hx/2/k,cy+hy/2
def picture(ref,g,W,So,E,N):
    """Shaded relief with the park's outline, roads and trails."""
    import score as S; k=math.cos(math.radians((So+N)/2)); hy=N-So
    X,Y=np.meshgrid(np.linspace(W,E,PW),np.linspace(N,So,PH)); D=S.Dem(W,So,E,N,pad=200) if E-W<.8 else dem.Wide(W,So,E,N,PW); Z=D.at(Y.ravel(),X.ravel()).reshape(PH,PW)
    mpp=hy*111320/PH; rel=max(np.percentile(Z,98)-np.percentile(Z,2),12); ex=min(6,max(1.2,.16*hy*111320/2/rel/1.6)); gy,gx=np.gradient(Z,mpp); gx*=ex;gy*=ex
    sh=np.clip((gx*.5+gy*.5+.707)/np.sqrt(gx**2+gy**2+1),0,1); t=np.clip((Z-np.percentile(Z,2))/rel,0,1)
    st=np.array([[0,34,58,62],[.35,62,80,68],[.7,112,104,78],[1,178,158,124]]); C=np.stack([np.interp(t,st[:,0],st[:,i]) for i in(1,2,3)],-1)*(.4+.9*sh[...,None])
    im=Image.fromarray(np.clip(C,0,255).astype(np.uint8)); q=lambda c:[((x-W)/(E-W)*PW,(N-y)/(N-So)*PH) for x,y in c]
    mask=Image.new('L',(PW,PH),0); d=ImageDraw.Draw(mask); polys=[p for p in(g.geoms if hasattr(g,'geoms') else [g]) if p.geom_type=='Polygon']
    for p in polys:
        d.polygon(q(p.exterior.coords),fill=255)
        for h in p.interiors: d.polygon(q(h.coords),fill=0)
    im=Image.composite(im,Image.blend(im,Image.new('RGB',(PW,PH),(14,21,28)),.5),mask); d=ImageDraw.Draw(im); box=shapely.box(W,So,E,N)
    for cl,n,ar,b in RD.get(ref,[]):
        if E-W>.8 and cl not in('primary','secondary','tertiary'): continue      # a wide picture would be all roads
        l=wkb.loads(b)
        if not l.intersects(box): continue
        trail=cl in('path','footway','steps','bridleway','cycleway','pedestrian')
        for z in(l.geoms if hasattr(l,'geoms') else [l]): d.line(q(z.coords),fill=(150,165,150) if trail else (225,230,232),width=1 if trail or E-W>.8 else 2)
    for p in polys: d.line(q(p.exterior.coords),fill=(94,200,216),width=2)
    return im
def park(f):
    o=pickle.load(open(f,'rb')); ref=o['ref']; g=B[ref][1]
    if ('Wilderness' in o['name'] or B[ref][4].get('foot')) and 'walk' in o['res']: o['res'].pop('drive',None)      # no cars in a wilderness
    W,So,E,N=frame(o,g); k=math.cos(math.radians((So+N)/2)); hy=N-So; hx=hy*PW/PH
    picture(ref,g,W,So,E,N).save(f'work/p/{ref}.jpg',quality=74)
    dots(o,ref,W,So,E,N)
    r1=lambda v:round(v,1)
    def sp(s): return dict(a=s['lat'],o=s['lon'],k=s['kind'],r=s['road'],e=r1(s['us']),d=r1(s['dx']),el=[r1(s['emin']),r1(s['emax'])],dl=[r1(s['dmin']),r1(s['dmax'])],g={k:r1(v) for k,v in s['reg'].items()},z=round(s['elev']*3.28084),x=round((s['lon']-W)/(E-W)*100,2),y=round((N-s['lat'])/(N-So)*100,2))
    return dict(id=ref,n=o['name'],p=o['pin'],src=o['src'],acc=o['acc'],km2=round(o['km2'],2),mi=round(hx*111.32*.621371,2),bb=[round(v,5) for v in(W,So,E,N)],
        m={m:dict(**{q:{**sp(v[b]),**({'gt':gate(ref,v[b])} if m=='drive' else {})} for q,b in(('e','best_us'),('d','best_dx'),('b','best_both'),('we','worst_us'),('wd','worst_dx'),('wb','worst_both'))},te=r1(v['typ_us']),td=r1(v['typ_dx']),n=v['n']) for m,v in o['res'].items()})
if __name__=='__main__':
    os.makedirs('work/p',exist_ok=True)
    with mp.Pool(cfg.CORES) as p: R=p.map(park,sorted(glob.glob('work/res/*.pkl')),chunksize=4)
    skip=[dict(id=r,n=b[0]['name'],why=b[2]) for r,b in B.items() if b[1] is None or b[1].is_empty]
    open('work/parks.json','w').write('[\n'+',\n'.join(json.dumps(x,separators=(',',':'),ensure_ascii=False) for x in R)+'\n]\n'); print(len(R),skip,os.path.getsize('work/parks.json'))
    json.dump(skip,open('work/skip.json','w'))

"""Park list for a circle or a whole state, with boundaries from Overture/OSM and USGS PAD-US -> work/bounds.pkl"""
import csv,json,time,re,unicodedata,math,pickle,collections,sys,os,requests,shapely
from concurrent.futures import ThreadPoolExecutor
from shapely import wkb; from shapely.geometry import Point,shape; from shapely.ops import unary_union; from shapely import affinity
import pyarrow as pa,pyarrow.parquet as pq,pyarrow.compute as pc
AR=json.load(open('area.json')); STATE=AR.get('state'); REFS=AR.get('refs','US-'); HAND=json.load(open('hand.json')) if os.path.exists('hand.json') else {}
def valid(g):
    if STATE=='US-AK': return g.simplify(.001,preserve_topology=False).buffer(0)      # shorelines with millions of points take hours otherwise
    try: return shapely.make_valid(g)
    except shapely.errors.GEOSException: return shapely.make_valid(g,method='structure')
def mi(a,b,c,d):
    r=math.radians;x=math.sin(r(c-a)/2)**2+math.cos(r(a))*math.cos(r(c))*math.sin(r(d-b)/2)**2;return 7917.5*math.asin(math.sqrt(x))
P=[r for r in csv.DictReader(open('work/all_parks_ext.csv')) if r['active']=='1' and r['reference'].startswith(REFS) and r['latitude']]
W,So,E,N=AR['bbox']
if STATE:      # parks listed for the state, and only the land inside it
    P=[r for r in P if STATE in r['locationDesc'].split(',')]; d=pq.read_table('work/div.parquet',columns=['subtype','region','geometry']).to_pylist()
    box=unary_union([valid(wkb.loads(x['geometry'])) for x in d if x['subtype']=='region' and x['region']==STATE])
    box=box.intersection(shapely.box(W,So,E,N))
    if box.is_empty: sys.exit('no outline for '+STATE)
else:          # nothing beyond the search circle
    la0,lo0=AR['center']; P=[r for r in P if mi(la0,lo0,float(r['latitude']),float(r['longitude']))<=AR['miles']]
    box=shapely.box(W,So,E,N).intersection(affinity.scale(Point(lo0,la0).buffer((AR['miles']+4)/69.05,64),1/math.cos(math.radians(la0)),1))
# --- boundaries
if REFS!='US-' and not os.path.exists('work/pad_all.pkl'):      # PAD-US ends at the border. Canada has its own: the Canadian Protected and Conserved Areas Database
    F=[]
    if os.path.exists('work/cpcad.pkl'): F=pickle.load(open('work/cpcad.pkl','rb')); print('CPCAD saved copy',len(F))      # kept by the workflows' cache: the server sometimes doesn't answer
    elif REFS=='CA-':
        U='https://maps-cartes.ec.gc.ca/arcgis/rest/services/CWS_SCF/CPCAD/MapServer/0/query'
        def ask(**q):
            for k in range(20):
                try:
                    r=requests.post(U,data=dict(q,f=q.get('f','json')),timeout=(20,100)).json()
                    if 'error' in r: raise IOError(r['error'])
                    return r
                except Exception as ex: err=ex; time.sleep(min(60,5*(k+1)))
            raise err
        ids=ask(where='1=1',geometry=f"{W},{So},{E},{N}",geometryType='esriGeometryEnvelope',inSR=4326,spatialRel='esriSpatialRelIntersects',returnIdsOnly='true')['objectIds'] or []; print('CPCAD ids',len(ids))
        with ThreadPoolExecutor(6) as p: L=sum(p.map(lambda c:ask(objectIds=','.join(map(str,c)),outFields='NAME_E,NAME_F',outSR=4326,maxAllowableOffset=.0001,f='geojson')['features'],[ids[i:i+40] for i in range(0,len(ids),40)]),[])
        plain=lambda n:re.sub(r'\s*\([^)]*\)\s*$','',n or '').strip()      # "(Wilderness Class)"
        for f in L:                                # under both names, since POTA lists some parks in French
            for n in {plain(f['properties']['NAME_E']),plain(f['properties']['NAME_F'])}-{''}: F.append(dict(geometry=f['geometry'],properties=dict(Unit_Nm=n,Pub_Access='')))
        pickle.dump(F,open('work/cpcad.pkl','wb'))
    pickle.dump(F,open('work/pad_all.pkl','wb'))
GOV='CPCAD' if REFS=='CA-' else 'USGS PAD-US'
if not os.path.exists('work/pad_all.pkl'):
    U='https://edits.nationalmap.gov/arcgis/rest/services/PAD-US/PAD_US_4_1/MapServer/0/query'
    q=dict(where="Own_Type IN ('FED','STAT','LOC','JNT','TRIB','DIST','NGO') AND Des_Tp NOT IN ('LP','PREC','PCON','PPRK')",geometry=f"{W},{So},{E},{N}",geometryType='esriGeometryEnvelope',inSR=4326,spatialRel='esriSpatialRelIntersects')
    if STATE: q=dict(where=q['where']+f" AND State_Nm='{STATE[3:]}'")      # much faster than a box, and the box query never ends for Alaska
    def ask():
        for k in range(6):
            try: return requests.post(U,data=dict(q,returnIdsOnly='true',f='json'),timeout=100).json()['objectIds'] or []
            except Exception as ex: err=ex; time.sleep(5*(k+1))
        raise err
    ids=ask(); print('PAD ids',len(ids))
    AK=STATE=='US-AK'; n=1 if AK else 25      # Alaska's shapes are few but enormous
    def g(c):
        for k in range(2 if AK else 4):
            time.sleep(3*k)
            try: return requests.post(U,data=dict(objectIds=','.join(map(str,c)),outFields='Unit_Nm,Des_Tp,Pub_Access,GIS_Acres,Own_Type',outSR=4326,maxAllowableOffset=.002 if AK else .0001,f='geojson'),timeout=90).json()['features']
            except Exception as ex: err=ex
        if len(c)>1: return g(c[:len(c)//2])+g(c[len(c)//2:])      # one oversized shape shouldn't cost its neighbors
        print('fail',c,err); return []
    with ThreadPoolExecutor(6) as p: F=sum(p.map(g,[ids[i:i+n] for i in range(0,len(ids),n)]),[])
    pickle.dump(F,open('work/pad_all.pkl','wb'))
F=[(f['properties'],valid(shape(f['geometry']))) for f in pickle.load(open('work/pad_all.pkl','rb')) if f.get('geometry') and f['properties']['Unit_Nm']]
t=pq.read_table('work/lu.parquet',columns=['class','names','geometry']); t=t.append_column('n',pc.struct_field(t['names'].combine_chunks(),'primary')); t=t.filter(pc.is_valid(t['n']))
ok=['park','nature_reserve','species_management_area','wilderness_area','national_park','state_park','protected_landscape_seascape','forest','natural_monument','protected','recreation_ground','camp_site','aboriginal_land']
if REFS!='US-': ok.append('strict_nature_reserve')
named=[n for v in HAND.values() if isinstance(v,list) for n in v] if REFS!='US-' else []      # shapes named by hand can be of any class, such as a garden
t=t.filter(pc.or_(pc.is_in(t['class'],value_set=pa.array(ok)),pc.is_in(t['n'],value_set=pa.array(named,pa.string())))); A={}
for n,cl,g in zip(t['n'].to_pylist(),t['class'].to_pylist(),t['geometry'].to_pylist()):
    g=wkb.loads(g)
    if g.geom_type in('Polygon','MultiPolygon'): A.setdefault(n,[]).append((cl,valid(g)))
AB={'st':'saint','sp':'state park','wma':'wildlife management area','wa':'wildlife area','wra':'wildlife recreation area','nwr':'national wildlife refuge','mt':'mount','ft':'fort','rec':'recreation','gpa':'game production area','sna':'state natural area','sra':'state recreation area','whma':'wildlife habitat management area'}
GEN=set('state park area natural wildlife management national refuge historic site historical recreation the of and unit forest grassland grasslands a preserve trail monument conservation at memorial landmark game production habitat scenic viewpoint waypoint heritage access public fishing marine wayside corridor reserve nature department land lands complex refuges wilderness multiple use mua natl'.split())
if REFS=='CA-': GEN|=set('provincial regional municipal migratory bird sanctuary ecological urban community neighbourhood district city marine protected conservancy greenway old growth parc naturelle naturel ecologique faunique du de des la le les aux au et'.split())
def tok(s):
    s=''.join(c for c in unicodedata.normalize('NFKD',s) if not unicodedata.combining(c)); s=re.sub(r"['’‘ʻ`.]",'',s.lower()); s=re.sub(r'[^a-z0-9]+',' ',s); return ' '.join(AB.get(w,w) for w in s.split()).split()
kind=lambda x:'refuge' if 'refuge' in x else 'forest' if 'forest' in x or 'grassland' in x or 'grasslands' in x else 'wild' if {'wildlife','game','habitat'}&x else 'nat' if 'national' in x or 'monument' in x and 'state' not in x else 'other'
IDX=[(n,set(tok(n)),unary_union([g for cl,g in v if cl!='camp_site'] or [v[0][1]]),'ov') for n,v in A.items()]
D=collections.defaultdict(list); AC=collections.defaultdict(set)
for p,g in F: D[p['Unit_Nm']].append(g); AC[p['Unit_Nm']].add(p['Pub_Access'])
IDX+=[(n,set(tok(n)),unary_union(v),'pad') for n,v in D.items()]
km2=lambda g:g.area*111.32**2*math.cos(math.radians(g.centroid.y)) if not g.is_empty else 0
def here(g,pt,gap=10,most=.5):
    """Only the pieces that belong with the pin. Many states have several unrelated parks of one name; pieces are joined
    outward from the pin while the next is within `gap` km. A pin farther than `most` degrees from everything keeps it all."""
    L=list(g.geoms) if hasattr(g,'geoms') else [g]
    if len(L)<2: return g
    k=math.cos(math.radians(pt.y)); flat=[affinity.scale(x,k,1,origin=(pt.x,pt.y)) for x in L]; lim=gap/111.32
    d=[x.distance(pt) for x in flat]; i=min(range(len(L)),key=d.__getitem__)
    if d[i]>most: return g
    kept={i}|{j for j in range(len(L)) if d[j]<=lim}; todo=list(kept); tree=shapely.STRtree(flat)
    while todo:
        for j in tree.query(flat[todo.pop()],predicate='dwithin',distance=lim):
            if j not in kept: kept.add(j); todo.append(j)
    return g if len(kept)==len(L) else unary_union([L[j] for j in kept])
SPREAD=re.compile(r'National|Trail|Refuge|River|Greenway|Parkway|Grassland')      # these really are in many pieces
LINE=re.compile(r'Historic Trail|Scenic Trail|River$|Rail.?[Tt]rail|National Trail|Scenic River|Heritage Trail')
B={}; miss=[]
for p in P:
    r=p['reference']; pt=Point(float(p['longitude']),float(p['latitude'])); t=set(tok(p['name'])); core=t-GEN; h=HAND.get(r)
    if h=='skip' or (h is None and LINE.search(p['name'])): B[r]=(p,None,'none','',{}); continue
    if not pt.x and not pt.y and h is None:      # POTA has no place for it (many in Quebec), so only the same name will do, in one place
        q=[x for x in IDX if core and x[1]-GEN==core and kind(x[1])==kind(t)]; g=unary_union([x[2] for x in q]) if q else None
        if g is None or max(g.bounds[2]-g.bounds[0],g.bounds[3]-g.bounds[1])>.5 or g.intersection(box).is_empty: B[r]=(p,None,'none','',{}); print('LOST',r,p['name']); continue
        pt=g.representative_point(); p['longitude'],p['latitude']=str(round(pt.x,4)),str(round(pt.y,4)); print('PLACED',r,p['name'],'at',sorted({x[0] for x in q}))
    c=[]
    for n,s,g,src in IDX:
        if h is not None:
            if n in h: c.append((1,n,g,src,0))
            continue
        k=s-GEN
        if not core or not k or not(core<=k or (k<=core and len(k)>=max(1,len(core)-1))): continue
        d=g.distance(pt)
        if d>.12 or (kind(t)!=kind(s) and d>.003) : continue
        if kind(t)!=kind(s) and not(kind(t)=='other' and kind(s)=='other') and {kind(t),kind(s)}&{'refuge','forest','wild'}: continue
        c.append((len(t&s)/len(t|s),n,g,src,d))
    c.sort(key=lambda x:-x[0]); use=[x for x in c if x[0]>=max(.34,c[0][0]-.3)] if c else []
    go=[x for x in use if x[3]=='ov']; gp=[x for x in use if x[3]=='pad']; acc=','.join(sorted(set().union(*[AC[x[1]] for x in gp]))) if gp else ''
    if not use and h is None:   # the smallest protected area holding the pin that shares a proper word
        q=[x for x in IDX if (x[1]-GEN)&core and x[2].distance(pt)<.001 and kind(x[1])==kind(t)]
        if q: x=min(q,key=lambda x:x[2].area); use=[(0,x[0],x[2],x[3],0)]; go,gp=(use,[]) if x[3]=='ov' else ([],use)
    if not use and h is None and core:   # the pin is inside a place with the same proper name under another title (Wildlife vs Conservation Area)
        q=[x for x in IDX if x[1]-GEN==core and x[2].distance(pt)<.001]
        if q: use=[(0,x[0],x[2],x[3],0) for x in q]; go,gp=[x for x in use if x[3]=='ov'],[x for x in use if x[3]=='pad']
    if REFS=='CA-' and h is None:               # an exact name beats a near one: Bonnechere isn't Bonnechere River
        go,gp=[[x for x in q if x[0]==1 or 'addition' in tok(x[1])] if any(x[0]==1 for x in go+gp) else q for q in (go,gp)]
    fo=kind(t)=='forest'
    a=km2(unary_union([x[2] for x in go])) if go else 0; b=km2(unary_union([x[2] for x in gp])) if gp else 0
    if gp and (fo or a<(.7 if REFS=='CA-' else .1)*b): g,src=unary_union([x[2] for x in gp]),GOV
    elif go: g,src=unary_union([x[2] for x in go]),'Overture/OSM'
    else: g=affinity.scale(pt.buffer(250/111320),1/math.cos(math.radians(pt.y)),1); src='pin'; miss.append(r)
    if h and h[0]=='nearest' and hasattr(g,'geoms'): g=min(g.geoms,key=lambda x:x.distance(pt))      # one unit of a scattered park
    if src!='pin' and h is None and not SPREAD.search(p['name']):
        w=here(g,pt)
        if w is not g: print('SPLIT',r,p['name'],round(km2(g),2),'->',round(km2(w),2)); g=w
    g=g.intersection(box)
    if g.geom_type=='GeometryCollection': g=unary_union([x for x in g.geoms if 'Polygon' in x.geom_type])      # make_valid can leave stray lines, which stop the search
    B[r]=(p,g,src,acc,{'use':[x[1] for x in use],'a':a,'b':b})
pickle.dump(B,open('work/bounds.pkl','wb'))
print(len(P),collections.Counter(b[2] for b in B.values()),collections.Counter(b[3] for b in B.values()))
print('SKIP',[b[0]['name'] for b in B.values() if b[1] is None])
for r in miss:
    p=B[r][0]; pt=Point(float(p['longitude']),float(p['latitude'])); near=sorted((round(x[2].distance(pt)*111,1),x[0],x[3],round(km2(x[2]),2)) for x in IDX if x[2].distance(pt)<.02)[:4]; print('MISS',r,p['name'],p['latitude'],p['longitude'],near)
for r,b in B.items():
    x=b[4]
    if x.get('a') and x.get('b') and not .4<x['a']/x['b']<2.5: print('SIZE',r,b[0]['name'],round(x['a'],1),round(x['b'],1),x['use'][:4])
big=sorted(((round(km2(b[1])),b[0]['name'],b[2]) for b in B.values() if b[1] is not None),reverse=True)[:14]; print(big)

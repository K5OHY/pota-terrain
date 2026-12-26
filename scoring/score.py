"""Score HF terrain for spots: dB vs flat ground for a 20 m dipole at 30 ft, toward the US population and toward DX."""
import sys, math, os, json
import numpy as np, rasterio
from rasterio.windows import Window
import engine, dem as tiles
FT=3.28084; FREQ=14.2; ANT_FT=30.0; R=6371008.8
STEP=30.0; DIST=np.arange(0,4411,STEP); ANG=engine.ANGLES; HERE=os.path.dirname(os.path.abspath(__file__))
# US metros: name, lat, lon, population (millions, 2020 census metro areas, rounded)
METROS=[("New York",40.71,-74.01,20.1),("Chicago",41.88,-87.63,9.6),("Washington",38.90,-77.04,6.4),("Philadelphia",39.95,-75.17,6.2),
("Miami",25.76,-80.19,6.1),("Atlanta",33.75,-84.39,6.1),("Boston",42.36,-71.06,4.9),("Detroit",42.33,-83.05,4.4),("Tampa",27.95,-82.46,3.2),
("Baltimore",39.29,-76.61,2.8),("Orlando",28.54,-81.38,2.7),("Charlotte",35.23,-80.84,2.7),("Pittsburgh",40.44,-80.00,2.4),("Cincinnati",39.10,-84.51,2.3),
("Columbus",39.96,-83.00,2.1),("Indianapolis",39.77,-86.16,2.1),("Cleveland",41.50,-81.69,2.1),("Nashville",36.16,-86.78,2.0),("Virginia Beach",36.85,-75.98,1.8),
("Providence",41.82,-71.41,1.7),("Jacksonville",30.33,-81.66,1.6),("Raleigh",35.78,-78.64,1.4),("Richmond",37.54,-77.44,1.3),("Louisville",38.25,-85.76,1.3),
("Hartford",41.77,-72.67,1.2),("Buffalo",42.89,-78.88,1.2),("Birmingham",33.52,-86.80,1.1),("Rochester",43.16,-77.61,1.1)]
WEST=[("Los Angeles",34.05,-118.24,13.2),("Dallas",32.78,-96.80,7.6),("Houston",29.76,-95.37,7.1),("Phoenix",33.45,-112.07,4.8),("San Francisco",37.77,-122.42,4.7),("Riverside",33.95,-117.40,4.6),
("Seattle",47.61,-122.33,4.0),("Minneapolis",44.98,-93.27,3.7),("San Diego",32.72,-117.16,3.3),("Denver",39.74,-104.99,3.0),("St. Louis",38.63,-90.20,2.8),("San Antonio",29.42,-98.49,2.6),
("Portland",45.52,-122.68,2.5),("Sacramento",38.58,-121.49,2.4),("Austin",30.27,-97.74,2.3),("Las Vegas",36.17,-115.14,2.3),("Kansas City",39.10,-94.58,2.2),("San Jose",37.34,-121.89,2.0),
("Milwaukee",43.04,-87.91,1.6),("Oklahoma City",35.47,-97.52,1.4),("Memphis",35.15,-90.05,1.3),("New Orleans",29.95,-90.07,1.3),("Salt Lake City",40.76,-111.89,1.3),("Tucson",32.22,-110.97,1.0),("Tulsa",36.15,-95.99,1.0),("Fresno",36.74,-119.79,1.0)]
METROS+=WEST
CENTERS=dict(EU=(50.,12.),JA=(36.,138.),SA=(-18.,-58.),AF=(-27.,25.),OC=(-33.,150.),AS=(20.,80.))
def bearing(a,b,c,d):
    p,q,l=math.radians(a),math.radians(c),math.radians(d-b)
    return math.degrees(math.atan2(math.sin(l)*math.cos(q),math.cos(p)*math.sin(q)-math.sin(p)*math.cos(q)*math.cos(l)))%360
def km(a,b,c,d):
    p,q=math.radians(a),math.radians(c); x=math.sin((q-p)/2)**2+math.cos(p)*math.cos(q)*math.sin(math.radians(d-b)/2)**2
    return 2*6371*math.asin(math.sqrt(x))
# VOACAP results on 20 m: how often the band is open and at which arrival angles (1..40 deg)
_us={int(k):v for k,v in json.load(open(HERE+'/data/us20.json')).items()}; KM=sorted(_us)
_open=np.array([_us[k]['open'] for k in KM]); _ang=np.array([_us[k]['pct'] for k in KM])
_dx=dict(np.load(HERE+'/data/dx20.npz')); CELL={(int(a),int(b)):i for i,(a,b) in enumerate(_dx['cells'])}; REG=[str(r) for r in _dx['regions']]
_no=dict(np.load(HERE+'/data/dx20north.npz')); NORTH={(int(a),int(b)):i for i,(a,b) in enumerate(_no['cells'])}      # Canada's three territories, north of 60
def us_angles(d): return np.array([np.interp(d,KM,_ang[:,i]) for i in range(40)])
def dx_angles(lat,lon,reg):
    """Blend of the four surrounding 10 deg cells, or the nearest cell where those are ocean. reg 'US' is for stations far south of it."""
    P,C,at=(_dx['us'] if reg=='US' else _dx['pct'][:,REG.index(reg)]),CELL,_dx['cells']
    if lat>=60 and lon>-141: P,C,at=_no['pct'][:,REG.index(reg)],NORTH,_no['cells']      # Alaska was scored with the nearest cells at 50 N
    a0,o0=math.floor(lat/10)*10,math.floor(lon/10)*10; t=np.zeros(40); w=0
    for a in(a0,a0+10):
        for o in(o0,o0+10):
            i=C.get((a,o)); q=(1-abs(lat-a)/10)*(1-abs(lon-o)/10)
            if i is not None and q>0 and P[i].sum()>0: t+=q*P[i]; w+=q
    if w==0:
        i=min((i for i in C.values() if P[i].sum()>0),key=lambda i:km(lat,lon,*at[i])); t=P[i].astype(float)
    return t/t.sum()*100
def targets(lat,lon):
    """[(key, group, bearing, angle shares, weight)]. US = population x how often 20 m is open that far, which drops the skip zone."""
    M=[]
    for n,la,lo,w in METROS:
        d=km(lat,lon,la,lo); o=float(np.interp(d,KM,_open)) if d>=KM[0] else 0.
        a=us_angles(d) if lat>tiles.SOUTH else dx_angles(lat,lon,'US'); in34=a[:34].sum()/100              # the engine covers 1-34 deg; closer cities arrive steeper than that
        if o>0 and in34>=.5: M.append((n,'US',bearing(lat,lon,la,lo),a,w*o*in34))
    tot=sum(m[4] for m in M); by={}
    for m in M: by.setdefault(hd(m),[]).append(m)
    out=[m for v in by.values() if sum(m[4] for m in v)>=.02*tot for m in v]      # headings with under 2% of the people are dropped
    return out+[(r,'DX',bearing(lat,lon,*CENTERS[r]),dx_angles(lat,lon,r),1.) for r in REG]
LAND=None
def is_land(la,lo):
    """1 km land mask of the US and its surroundings, cut from the global-land-mask package (which needs 1 GB of memory per process)."""
    global LAND
    if LAND is None: LAND=dict(np.load(HERE+'/data/land.npz'))
    L=LAND; r=((la-L['lat0'])/L['dlat']).astype(int)-int(L['row0']); c=((np.maximum(lo,-179.999)-L['lon0'])/L['dlon']).astype(int)
    r=np.clip(r,0,L['bits'].shape[0]-1); c=np.clip(c,0,L['bits'].shape[1]*8-1)
    return (L['bits'][r,c>>3]>>(7-(c&7))&1).astype(bool)
class Dem:
    """1 arc-second elevation tiles (dem.py) mosaicked for one area plus the profile length."""
    def __init__(s,w,so,e,n,pad=4600):
        dy=pad/111320; dx=dy/math.cos(math.radians((so+n)/2)); w-=dx;e+=dx;so-=dy;n+=dy
        s.x0=math.floor(w*3600); s.y0=math.ceil(n*3600); nx=math.ceil(e*3600)-s.x0+2; ny=s.y0-math.floor(so*3600)+2
        s.z=np.full((ny,nx),np.nan,np.float32); s.h=0. if n<tiles.SOUTH else .5      # Copernicus points sit on whole arc-seconds, USGS pixels between them
        for la in range(math.floor(so),math.floor(n)+1):
            for lo in range(math.floor(w),math.floor(e)+1):
                f=tiles.fetch(tiles.tile(la,lo))
                if f is None: continue
                with rasterio.open(f) as d:
                    # tile pixel (r,c) centre: lon = left+(c+.5)/3600
                    ox=round(d.transform.c*3600+.5-s.h,3); oy=round(d.transform.f*3600-.5+s.h,3)
                    c0=s.x0-round(ox); r0=round(oy)-s.y0
                    a,b=max(0,r0),min(d.height,r0+ny); g,h=max(0,c0),min(d.width,c0+nx)
                    if a>=b or g>=h: continue
                    v=d.read(1,window=Window(g,a,h-g,b-a)).astype(np.float32); v[(v<-500)|(v>9000)]=np.nan
                    t=s.z[a-r0:b-r0,g-c0:h-c0]; m=np.isnan(t)&~np.isnan(v); t[m]=v[m]
        s.hole=False; m=np.isnan(s.z)
        if m.any():                            # open sea is 0 m; land with no elevation is an error, never a cliff
            r,c=np.nonzero(m); la=np.clip(n-(r+.5)/3600,-89.9,89.9); lo=w+(c+.5)/3600; land=is_land(la,lo)
            s.z[m]=0; s.z[r[land],c[land]]=np.nan; s.hole=bool(land.any())
    def at(s,lat,lon):
        fx=lon*3600-s.x0-s.h; fy=s.y0-lat*3600-s.h
        x=np.clip(np.floor(fx).astype(int),0,s.z.shape[1]-2); y=np.clip(np.floor(fy).astype(int),0,s.z.shape[0]-2)
        a=np.clip(fx-x,0,1); b=np.clip(fy-y,0,1); z=s.z
        return (z[y,x]*(1-a)+z[y,x+1]*a)*(1-b)+(z[y+1,x]*(1-a)+z[y+1,x+1]*a)*b
def profiles_for(dem,lat,lon,b):
    """Heights along bearing b (deg) for arrays of spots: (n, len(DIST))."""
    la=np.radians(lat)[:,None]; d=DIST[None]/R; br=math.radians(b)
    p2=np.arcsin(np.sin(la)*np.cos(d)+np.cos(la)*np.sin(d)*math.cos(br))
    l2=np.radians(lon)[:,None]+np.arctan2(math.sin(br)*np.sin(d)*np.cos(la),np.cos(d)-np.sin(la)*np.sin(p2))
    z=dem.at(np.degrees(p2),np.degrees(l2))
    if dem.hole and np.isnan(z).any():         # carry the last known height outward across a gap
        i=np.where(np.isnan(z),0,np.arange(z.shape[1])); np.maximum.accumulate(i,1,out=i); z=np.nan_to_num(np.take_along_axis(z,i,1))
    return z
def fom(g,pct):
    n=min(34,len(pct)); i=np.arange(n)*4+3        # 1..34 deg
    return 10*np.log10((10**(np.asarray(g)[...,i]/10)*np.asarray(pct)[:n]/100).sum(-1))
FLAT=None
BLOCK=12.0     # a direction hidden behind a mountain counts as -12 dB, however deep the shadow
def flat():
    global FLAT
    if FLAT is None: FLAT=engine.dipole(DIST*FT,np.zeros(len(DIST)),ANT_FT,FREQ)
    return FLAT
HSTEP=10
def plan(T):
    """Headings on a 10 deg grid needed for these targets."""
    return sorted({int(round(t[2]/HSTEP)*HSTEP)%360 for t in T})
def hd(t): return int(round(t[2]/HSTEP)*HSTEP)%360
def proxy(prof):
    """Fast stand-in for the engine: local slope tilts the image reflection, far terrain blocks low angles."""
    h0=prof[:,0]+ANT_FT/FT; k=2*math.pi*FREQ/299.792458
    a=np.radians(ANG)[None]; E=np.empty((len(prof),len(ANG)))
    dd=DIST[1:]; el=np.arctan2(prof[:,1:]-h0[:,None],dd[None]); hor=el.max(1)
    for i,th in enumerate(np.radians(ANG)):
        # height above ground averaged over the first Fresnel zone around the reflection point, two passes
        he=np.full(len(prof),ANT_FT/FT)
        for _ in range(3):
            c=np.clip(he/math.tan(th),STEP,4000); lo=c*.3; hi=c*3
            w=(dd[None]>=lo[:,None])&(dd[None]<=np.maximum(hi,lo+2*STEP)[:,None]); w=w/np.maximum(w.sum(1,keepdims=True),1)
            m=(prof[:,1:]*w).sum(1); he=np.clip(h0-m,1,400)
        phase=k*he*math.sin(th)
        e2=4*np.sin(phase)**2; e2=.7*e2+.3*np.where(phase>math.pi/2,2.0,e2)
        E[:,i]=np.where(th<hor,e2*np.exp(-np.degrees(hor-th)*1.0),e2)
    return 10*np.log10(E+1e-3)
def run_engine(prof_row):
    return engine.dipole(DIST*FT,prof_row*FT,ANT_FT,FREQ)
_fast=None
def fast(P):
    """Gains (dB, one row of 140 per profile) from the C port of the engine, scoring/fast: about nine times faster, and
    within 0.3 dB of run_engine nine times out of ten. For screening and colors; published spots are scored with run_engine."""
    global _fast
    import ctypes as C
    if _fast is None: _fast=C.CDLL(os.environ.get('HFTA_FAST',HERE+'/fast/hfta.so')); _fast.many.restype=None
    P=np.ascontiguousarray(np.float32(np.asarray(P)*FT),float); o=np.zeros((len(P),140)); d=C.c_double; p=lambda a:a.ctypes.data_as(C.c_void_p)
    _fast.many(len(P),P.shape[1],p(P),d(STEP*FT),d(ANT_FT),d(FREQ),d(13),d(.005),p(o)); return 10*np.log10(o)

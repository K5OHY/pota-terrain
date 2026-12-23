"""Score HF terrain for spots: dB vs flat ground, 20m dipole at 30 ft, toward the East and toward DX."""
import sys, math, os
sys.path.insert(0, '/home/user/hfta-terrain-lab')
import numpy as np, rasterio
from rasterio.windows import Window
from terrain_lab import engine, aoa
FT=3.28084; FREQ=14.2; ANT_FT=30.0; R=6371008.8
STEP=30.0; DIST=np.arange(0,4411,STEP); ANG=engine.ANGLES
# Eastern US metros: name, lat, lon, population (millions, 2020 census metro areas, rounded)
METROS=[("New York",40.71,-74.01,20.1),("Chicago",41.88,-87.63,9.6),("Washington",38.90,-77.04,6.4),("Philadelphia",39.95,-75.17,6.2),
("Miami",25.76,-80.19,6.1),("Atlanta",33.75,-84.39,6.1),("Boston",42.36,-71.06,4.9),("Detroit",42.33,-83.05,4.4),("Tampa",27.95,-82.46,3.2),
("Baltimore",39.29,-76.61,2.8),("Orlando",28.54,-81.38,2.7),("Charlotte",35.23,-80.84,2.7),("Pittsburgh",40.44,-80.00,2.4),("Cincinnati",39.10,-84.51,2.3),
("Columbus",39.96,-83.00,2.1),("Indianapolis",39.77,-86.16,2.1),("Cleveland",41.50,-81.69,2.1),("Nashville",36.16,-86.78,2.0),("Virginia Beach",36.85,-75.98,1.8),
("Providence",41.82,-71.41,1.7),("Jacksonville",30.33,-81.66,1.6),("Raleigh",35.78,-78.64,1.4),("Richmond",37.54,-77.44,1.3),("Louisville",38.25,-85.76,1.3),
("Hartford",41.77,-72.67,1.2),("Buffalo",42.89,-78.88,1.2),("Birmingham",33.52,-86.80,1.1),("Rochester",43.16,-77.61,1.1)]
DX=["EU","JA","SA","AF","OC","AS"]
def brg_km(a,b,c,d): return aoa._bearing(a,b,c,d), aoa._km(a,b,c,d)
def takeoff(km,hv):
    """One-hop takeoff angle for a virtual layer height (spherical Earth)."""
    t=km/2/6371.0
    return math.degrees(math.atan2(math.cos(t)-6371/(6371+hv),math.sin(t)))
ONEHOP=[(250,.25),(300,.35),(350,.25),(400,.15)]   # F2 virtual heights in km and weights
def metro_pct(km):
    """Arrival-angle shares per 1 deg bin (1..40) for a one-hop F2 path, smeared by +-2 deg."""
    p=np.zeros(40); a=np.arange(1,41)
    for hv,w in ONEHOP:
        t=max(1.0,takeoff(km,hv)); g=np.exp(-.5*((a-t)/1.5)**2); p+=w*g/g.sum()
    return p/p.sum()*100
def targets(lat,lon):
    """[(key, group, bearing, pct, weight)] for one park (arrival angles vary slowly, so once per park)."""
    out=[]
    for n,la,lo,w in METROS:
        b,k=brg_km(lat,lon,la,lo)
        out.append((n,"EAST",b,metro_pct(k),w))
    for r in DX:
        p=aoa.distribution(lat,lon,r,"20m")
        if p is None: continue
        b=[x["deg"] for x in aoa.regions_from(lat,lon) if x["id"]==r][0]
        out.append((r,"DX",b,np.asarray(p),1.0))
    return out
class Dem:
    """USGS 3DEP 1 arc-second tiles mosaicked for one area plus the profile length."""
    def __init__(s,w,so,e,n,pad=4600):
        dy=pad/111320; dx=dy/math.cos(math.radians((so+n)/2)); w-=dx;e+=dx;so-=dy;n+=dy
        s.x0=math.floor(w*3600); s.y0=math.ceil(n*3600); nx=math.ceil(e*3600)-s.x0+2; ny=s.y0-math.floor(so*3600)+2
        s.z=np.full((ny,nx),np.nan,np.float32)
        for la in range(math.floor(so),math.floor(n)+1):
            for lo in range(math.floor(w),math.floor(e)+1):
                f=f"/home/user/dem/n{la+1:02d}w{-lo:03d}.tif"
                if not os.path.exists(f): continue
                with rasterio.open(f) as d:
                    # tile pixel (r,c) centre: lon = left+(c+.5)/3600
                    ox=round(d.transform.c*3600-.0,3); oy=round(d.transform.f*3600,3)
                    s.off=(ox-math.floor(ox)+.5, math.ceil(oy)-oy+.5) if False else None
                    c0=s.x0-round(ox); r0=round(oy)-s.y0
                    a,b=max(0,r0),min(d.height,r0+ny); g,h=max(0,c0),min(d.width,c0+nx)
                    if a>=b or g>=h: continue
                    v=d.read(1,window=Window(g,a,h-g,b-a)).astype(np.float32); v[(v<-500)|(v>9000)]=np.nan
                    t=s.z[a-r0:b-r0,g-c0:h-c0]; m=np.isnan(t)&~np.isnan(v); t[m]=v[m]
        s.z=np.where(np.isnan(s.z),0,s.z)      # open sea has no tile
    def at(s,lat,lon):
        fx=lon*3600-s.x0-.5; fy=s.y0-lat*3600-.5
        x=np.clip(np.floor(fx).astype(int),0,s.z.shape[1]-2); y=np.clip(np.floor(fy).astype(int),0,s.z.shape[0]-2)
        a=np.clip(fx-x,0,1); b=np.clip(fy-y,0,1); z=s.z
        return (z[y,x]*(1-a)+z[y,x+1]*a)*(1-b)+(z[y+1,x]*(1-a)+z[y+1,x+1]*a)*b
def profiles_for(dem,lat,lon,b):
    """Heights along bearing b (deg) for arrays of spots: (n, len(DIST))."""
    la=np.radians(lat)[:,None]; d=DIST[None]/R; br=math.radians(b)
    p2=np.arcsin(np.sin(la)*np.cos(d)+np.cos(la)*np.sin(d)*math.cos(br))
    l2=np.radians(lon)[:,None]+np.arctan2(math.sin(br)*np.sin(d)*np.cos(la),np.cos(d)-np.sin(la)*np.sin(p2))
    return dem.at(np.degrees(p2),np.degrees(l2))
def fom(g,pct):
    n=min(34,len(pct)); i=np.arange(n)*4+3        # 1..34 deg
    return 10*np.log10((10**(np.asarray(g)[...,i]/10)*np.asarray(pct)[:n]/100).sum(-1))
FLAT=None
BLOCK=12.0     # a direction hidden behind a mountain counts as -12 dB, however deep the shadow
def flat():
    global FLAT
    if FLAT is None: FLAT=engine.pattern(DIST*FT,np.zeros(len(DIST)),[ANT_FT],[1],FREQ)
    return FLAT
HSTEP=10
def plan(T):
    """Headings on a 10 deg grid needed for these targets."""
    return sorted({int(round(t[2]/HSTEP)*HSTEP)%360 for t in T})
def hd(t): return int(round(t[2]/HSTEP)*HSTEP)%360
def combine(T,G):
    """G: {heading: (…,140) dB}. East = population-weighted mean dB vs flat; DX = mean dB over regions."""
    f=flat(); num=den=0; dx={}
    for t in T:
        a=fom(G[hd(t)],t[3]); b=fom(f,t[3]); a=np.maximum(a,b-BLOCK)
        if t[1]=="EAST": num=num+t[4]*(a-b); den+=t[4]
        else: dx[t[0]]=a-b
    return num/den, np.mean([dx[k] for k in dx],axis=0), dx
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
def proxy_score(T,P):
    G={h:proxy(P[h]) for h in P}; f=proxy(np.zeros((1,len(DIST))))[0]
    n=d=0; dx=[]
    for t in T:
        s=np.maximum(fom(G[hd(t)],t[3])-fom(f,t[3]),-BLOCK)
        if t[1]=="EAST": n=n+t[4]*s; d+=t[4]
        else: dx.append(s)
    return n/d,np.mean(dx,axis=0)
def run_engine(prof_row):
    return engine.pattern(DIST*FT,prof_row*FT,[ANT_FT],[1],FREQ)

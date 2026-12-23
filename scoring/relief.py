import cfg
import os,math,pickle,numpy as np,rasterio
from PIL import Image,ImageDraw
from rasterio.enums import Resampling
import json; AR=json.load(open('area.json')); STATE=AR.get('state')
if STATE: W,S_,E,N=AR['bbox']; kx=math.cos(math.radians((S_+N)/2)); P=1500/max(N-S_,(E-W)*kx)
else: la0,lo0=AR['center']; hr=AR['miles']/69.05*1.045; kx=math.cos(math.radians(la0)); W,E,S_,N=lo0-hr/kx,lo0+hr/kx,la0-hr,la0+hr; P=1400/(2*hr)
Z=np.full((int((N-S_)*P),int((E-W)*P)),np.nan,np.float32)
n=math.ceil(P)+1
for la in range(math.floor(S_)+1,math.floor(N)+2):
    for lo in range(math.floor(-E),math.floor(-W)+2):
        f=cfg.DEM+f'/n{la:02d}w{lo:03d}.tif'
        if not os.path.exists(f): continue
        with rasterio.open(f) as d: v=d.read(1,out_shape=(n,n),resampling=Resampling.average,window=rasterio.windows.Window(6,6,3600,3600)).astype(np.float32)
        v[(v<-500)|(v>9000)]=np.nan
        r=round((N-la)*P); c=round((-lo-W)*P); a,b=max(0,r),min(Z.shape[0],r+n); g,h=max(0,c),min(Z.shape[1],c+n)
        if a<b and g<h: Z[a:b,g:h]=v[a-r:b-r,g-c:h-c]
sea=np.isnan(Z)|(Z<=0); Z=np.where(sea,0,Z)
gy,gx=np.gradient(Z); m=111320/P; ex=3.5; gx=gx/(m*kx)*ex*2; gy=gy/m*ex*2
nrm=np.sqrt(gx**2+gy**2+1); sh=np.clip((gx*.5+gy*.5+.707)/nrm,0,1)
stops=np.array([[0,30,48,52],[150,38,56,54],[400,58,70,58],[800,86,84,64],[1300,118,102,78],[2400,170,150,122]],float)
C=np.stack([np.interp(Z,stops[:,0],stops[:,i]) for i in(1,2,3)],-1)*(0.45+.85*sh[...,None])
C[sea]=(12,20,28)
import duckdb,shapely
from shapely import wkb
import pyarrow.parquet as pq
from PIL import ImageFont
w,h=round((E-W)*P*kx),Z.shape[0]; im=Image.fromarray(np.clip(C,0,255).astype(np.uint8)).resize((w,h),Image.LANCZOS)
q=lambda c:[((x-W)*P*kx,(N-y)*P) for x,y in c]
t=pq.read_table('work/div.parquet'); G=[(r,wkb.loads(g)) for sub,cl,r,g in zip(*[t[c].to_pylist() for c in('subtype','class','region','geometry')]) if sub=='region' and cl=='land']
rings=lambda g:[q(p.exterior.coords) for p in(g.geoms if hasattr(g,'geoms') else [g]) if p.area>.001]
mask=Image.new('L',(w,h),0); m=ImageDraw.Draw(mask)
if STATE:
    for r,g in G:
        if r==STATE: [m.polygon(c,fill=255) for c in rings(g)]
else: r=AR['miles']/69.05*P; ring=(w/2-r,h/2-r,w/2+r,h/2+r); m.ellipse(ring,fill=255)
out=Image.composite(im,Image.blend(im,Image.new('RGB',(w,h),(14,21,28)),.78),mask); d=ImageDraw.Draw(out)
for _,g in G: [d.line(c,fill=(143,170,185),width=2) for c in rings(g)]
if not STATE: d.ellipse(ring,outline=(94,200,216),width=2)
import glob; ft=ImageFont.truetype(next(iter(glob.glob('/usr/share/fonts/**/DejaVuSans.ttf',recursive=True)+glob.glob('/usr/share/fonts/**/*ans*.ttf',recursive=True))),26)
for n,la,lo in AR['towns']:
    x,y=q([(lo,la)])[0]; d.rectangle((x-5,y-5,x+5,y+5),fill=(255,255,255),outline=(0,0,0)); d.text((x+11,y-15),n,font=ft,fill=(255,255,255),stroke_width=3,stroke_fill=(10,16,22))
out.save(cfg.SITE+f"/{AR['id']}.jpg",quality=80); print(out.size,[round(v,4) for v in(W,E,S_,N)])

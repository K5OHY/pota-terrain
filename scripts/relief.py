import os,math,pickle,numpy as np,rasterio
from PIL import Image,ImageDraw
from rasterio.enums import Resampling
W,E,S_,N=-107.0,-93.2,25.6,36.8; P=130     # pixels per degree of latitude
kx=math.cos(math.radians(31.3)); Z=np.full((int((N-S_)*P),int((E-W)*P)),np.nan,np.float32)
n=P
for la in range(26,38):
    for lo in range(93,108):
        f=f'dem/n{la:02d}w{lo:03d}.tif'
        if not os.path.exists(f): continue
        with rasterio.open(f) as d: v=d.read(1,out_shape=(n,n),resampling=Resampling.average,window=rasterio.windows.Window(6,6,3600,3600)).astype(np.float32)
        v[(v<-500)|(v>9000)]=np.nan
        r=round((N-la)*P); c=round((-lo-W)*P); a,b=max(0,r),min(Z.shape[0],r+n); g,h=max(0,c),min(Z.shape[1],c+n)
        if a<b and g<h: Z[a:b,g:h]=v[a-r:b-r,g-c:h-c]
sea=np.isnan(Z)|(Z<=0); Z=np.where(sea,0,Z)
gy,gx=np.gradient(Z); m=111320/P; ex=6; gx=gx/(m*kx)*ex*2; gy=gy/m*ex*2
nrm=np.sqrt(gx**2+gy**2+1); sh=np.clip((gx*.5+gy*.5+.707)/nrm,0,1)
stops=np.array([[0,30,48,52],[150,38,56,54],[400,58,70,58],[800,86,84,64],[1300,118,102,78],[2400,170,150,122]],float)
C=np.stack([np.interp(Z,stops[:,0],stops[:,i]) for i in(1,2,3)],-1)*(0.45+.85*sh[...,None])
C[sea]=(12,20,28)
tx,_=pickle.load(open('work/areas.pkl','rb')); w,h=int((E-W)*P*kx),Z.shape[0]
im=Image.fromarray(np.clip(C,0,255).astype(np.uint8)).resize((w,h),Image.LANCZOS)
mask=Image.new('L',(w,h),0); dr=ImageDraw.Draw(mask); q=lambda c:[((x-W)*P*kx,(N-y)*P) for x,y in c]
geo=[g for g in(tx.geoms if hasattr(tx,'geoms') else [tx]) if g.area>.001]
for g in geo: dr.polygon(q(g.exterior.coords),fill=255)
out=Image.composite(im,Image.blend(im,Image.new('RGB',(w,h),(14,21,28)),.78),mask); d=ImageDraw.Draw(out)
for g in geo: d.line(q(g.exterior.coords),fill=(143,170,185),width=2)
out.save('site/texas.jpg',quality=82); print(out.size,os.path.getsize('site/texas.jpg'))

import sys; sys.path.insert(0,'/home/user/pota')
import score as S,numpy as np,pickle
from terrain_lab import model,aoa
for la,lo,n in((32.23347,-101.48912,'Big Spring'),(30.59627,-103.92176,'Davis Mtns'),(34.9793,-101.68126,'Palo Duro')):
    D=S.Dem(lo-.01,la-.01,lo+.01,la+.01)
    for brg,reg in((40,'EU'),(130,'SA'),(320,'JA')):
        r=model.analyze(model.Request(lat=la,lon=lo,brg=brg,ant='dipole',band='20m',h_ft=30,region=reg)); f=r.get('aoa') or r.get('fom') or {k:v for k,v in r.items() if isinstance(v,dict) and 'fom_delta_db' in v}
        f=f if 'fom_delta_db' in f else next(iter(f.values()))
        g=S.run_engine(S.profiles_for(D,np.array([la]),np.array([lo]),brg)[0]); p=aoa.distribution(la,lo,reg,'20m'); print(n,brg,reg,'app',f['fom_delta_db'],'ours',round(float(S.fom(g,p)-S.fom(S.flat(),p)),2),r.get('source'))

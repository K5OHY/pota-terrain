import cfg
import json,os
AID=json.load(open('area.json'))['id']; SITE=cfg.SITE+'/'
from PIL import Image
P=json.load(open('work/parks.json')); o=lambda p:-max((p['m'].get('drive') or p['m'].get('walk'))[k][k] for k in('e','d'))
for i,p in enumerate(sorted(P,key=o)):
    if i%12==0: im=Image.new('RGB',(2160,1840))
    im.paste(Image.open(f"work/p/{p['id']}.jpg"),((i%3)*720,(i%12//3)*460)); p['s']=[i//12,i%3,i%12//3]
    if i%12==11 or i==len(P)-1: im.save(f'{SITE}s/{AID}-{i//12:02d}.jpg',quality=70)
open(f'{SITE}{AID}.json','w').write('[\n'+',\n'.join(json.dumps(p,separators=(',',':'),ensure_ascii=False) for p in P)+'\n]\n')

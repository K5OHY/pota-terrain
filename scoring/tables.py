"""Write lib/quick.json, the tables quick.js needs to score a clicked spot (run from the repository's top folder)."""
import ast, json, os, re
import numpy as np
import score as S

src = open(os.path.join(S.HERE, "search.py")).read()       # importing search.py needs an area's data
cal = ast.literal_eval(re.search(r"^CAL=(\{.*?\})$", src, re.M | re.S)[1])
r = lambda a: np.round(np.asarray(a, float), 2).tolist()
json.dump(dict(metros=[[la, lo, p] for _, la, lo, p in S.METROS], km=S.KM, open=np.round(S._open, 4).tolist(), us=r(S._ang),
               cells=S._dx["cells"].tolist(), dx=r(S._dx["pct"]), far=r(S._dx["us"]), north=dict(cells=S._no["cells"].tolist(), dx=r(S._no["pct"])), south=S.tiles.SOUTH, names=S.REG, centers=[S.CENTERS[k] for k in S.REG], cal=cal),
          open("lib/quick.json", "w"), separators=(",", ":"))

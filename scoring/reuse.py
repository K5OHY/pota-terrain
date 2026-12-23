"""Keep earlier scores for parks whose boundary has not changed, so only the others are scored again (run in the area's folder)."""
import glob, math, os, pickle

B = pickle.load(open("work/bounds.pkl", "rb"))
kept, old = 0, 0
stay = set()
for f in glob.glob("work/res/*.pkl"):
    o = pickle.load(open(f, "rb"))
    p, g, src = B.get(o["ref"], (None, None, None))[:3]
    area = 0 if g is None else g.area * 111.32 ** 2 * math.cos(math.radians(g.centroid.y)) if not g.is_empty else 0
    if area and src == o["src"] and abs(area - o["km2"]) <= .001 * area and "heat" in o:
        kept += 1
        stay.add(o["ref"])
    else:
        os.remove(f)
        old += 1
new = sorted(r for r, b in B.items() if b[1] is not None and not b[1].is_empty and r not in stay)
open("work/redo.txt", "w").write("\n".join(new) + "\n")      # for ground.yml
print(f"kept {kept} parks, dropped {old}, to score {len(new)}")

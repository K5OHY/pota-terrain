"""Write areas/<state>.json for every state (run once): the land's edges and a few well-spaced towns to label.
Needs Overture's US region outlines and localities:  states.py div.parquet loc.parquet"""
import json, math, os, sys
import pyarrow.parquet as pq
from shapely import wkb

STATES = """
AL Alabama, AK Alaska, AZ Arizona, AR Arkansas, CA California, CO Colorado, CT Connecticut, DE Delaware, DC
Washington DC, FL Florida, GA Georgia, HI Hawaii, ID Idaho, IL Illinois, IN Indiana, IA Iowa, KS Kansas, KY
Kentucky, LA Louisiana, ME Maine, MD Maryland, MA Massachusetts, MI Michigan, MN Minnesota, MS Mississippi, MO
Missouri, MT Montana, NE Nebraska, NV Nevada, NH New Hampshire, NJ New Jersey, NM New Mexico, NY New York, NC
North Carolina, ND North Dakota, OH Ohio, OK Oklahoma, OR Oregon, PA Pennsylvania, RI Rhode Island, SC South
Carolina, SD South Dakota, TN Tennessee, TX Texas, UT Utah, VT Vermont, VA Virginia, WA Washington, WV West
Virginia, WI Wisconsin, WY Wyoming
"""
CROP = {"HI": (-160.4, 18.8, -154.6, 22.4), "AK": (-180, 51, -129.9, 71.5)}      # leave off the far north-west islands

if __name__ == "__main__":
    div = [r for r in pq.read_table(sys.argv[1]).to_pylist() if r["country"] == "US" and r["class"] == "land"]
    loc = [r for r in pq.read_table(sys.argv[2]).to_pylist() if r["country"] == "US" and r["population"]]
    for ab, name in (x.strip().split(" ", 1) for x in STATES.replace("\n", " ").split(",")):
        g = [wkb.loads(r["geometry"]) for r in div if r["region"] == "US-" + ab]
        b = [p.bounds for q in g for p in getattr(q, "geoms", [q])]
        box = CROP.get(ab) or (min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b))
        w, s, e, n = box if ab in CROP else (box[0] - .05, box[1] - .05, box[2] + .05, box[3] + .05)
        k = math.cos(math.radians((s + n) / 2))
        gap, towns = .16 * max((e - w) * k, n - s), []
        for r in sorted((r for r in loc if r["region"] == "US-" + ab), key=lambda r: -r["population"]):
            p = wkb.loads(r["geometry"])
            clear = all(math.hypot((p.x - x) * k, p.y - y) > gap for _, y, x in towns)
            inside = w + .02 * (e - w) < p.x < e - .16 * (e - w) and s + .03 * (n - s) < p.y < n - .03 * (n - s)
            if clear and inside and len(towns) < 6:
                towns.append([r["names"]["primary"], round(p.y, 3), round(p.x, 3)])
        a = dict(id=ab.lower(), name="Washington, DC" if ab == "DC" else name, state="US-" + ab, bbox=[round(v, 3) for v in (w, s, e, n)], towns=towns)
        f = f"areas/{ab.lower()}.json"
        if not os.path.exists(f):
            json.dump(a, open(f, "w"), ensure_ascii=False)
        print(ab, a["bbox"], [t[0] for t in towns])

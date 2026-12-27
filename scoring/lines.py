"""The park outlines, roads and trails the page draws its pictures from: lines.py AREA OUT  (run in the area's folder)

OUT/<area>-<park>.gz holds one or two layers, first the card's close-up and then, where ground.py's grid shows a wider
view, the whole park. Each layer: uint16 length of a JSON head {"bb": edges, "n": lines}, the head, then every line as
varints: 4 x points + kind (0 outline ring, 1 road, 2 trail), then zigzag x, y steps on a grid of GX x GY from the north-west corner."""
import gzip, json, os, pickle, sys
import numpy as np, shapely, shapely.prepared
from shapely import wkb

GX, GY = 2880, 1840
TRAIL = {"path", "footway", "steps", "bridleway", "cycleway", "pedestrian"}


def varints(v):
    out = bytearray()
    for n in v:
        while n > 127:
            out.append(n & 127 | 128)
            n >>= 7
        out.append(n)
    return bytes(out)


def layer(bb, park, roads):
    w, s, e, n = bb
    box = shapely.box(w, s, e, n)
    grid = lambda g: shapely.transform(g, lambda c: np.column_stack(((c[:, 0] - w) / (e - w) * GX, (n - c[:, 1]) / (n - s) * GY)))
    groups = [(0, []), (1, []), (2, [])]
    near = shapely.box(w - .01 * (e - w), s - .01 * (n - s), e + .01 * (e - w), n + .01 * (n - s))
    rings = [shapely.boundary(p) for p in shapely.get_parts(shapely.intersection(park, near)) if p.geom_type == "Polygon"]      # closed just outside the view
    wide = e - w > .8
    inside = wide and shapely.prepared.prep(shapely.buffer(shapely.simplify(park, .0002), .001))
    for cl, _, _, b in roads:
        g = wkb.loads(b)
        if wide and cl not in ("primary", "secondary", "tertiary") and not inside.intersects(g):       # small roads outside a wide park would fill the picture
            continue
        groups[2 if cl in TRAIL else 1][1].append(g)
    out, count = bytearray(), 0
    for kind, L in groups:
        if kind == 0:
            parts = [l for g in rings for l in shapely.get_parts(shapely.simplify(grid(g), .8))]
        elif L:
            g = shapely.intersection(np.array(L, object), box)
            g = shapely.get_parts(g[~shapely.is_empty(g)])
            g = grid(shapely.union_all(g[shapely.get_type_id(g) == 1]))      # a road that only touches the view's edge leaves a point, and mixed with lines those would all be lost
            parts = shapely.simplify(shapely.get_parts(shapely.line_merge(g) if g.geom_type == "MultiLineString" else g), .8)      # one line at a time: all together takes an hour in a city
        else:
            parts = []
        for l in parts:
            if l.geom_type != "LineString" or l.length < 3:
                continue
            c = np.rint(shapely.get_coordinates(l)).astype(int)
            c = c[np.r_[True, np.any(np.diff(c, axis=0) != 0, axis=1)]]
            if len(c) < 2:
                continue
            d = np.diff(c, axis=0, prepend=[[0, 0]]).ravel()
            out += varints([4 * len(c) + kind, *np.where(d < 0, -2 * d - 1, 2 * d).tolist()])
            count += 1
    head = json.dumps(dict(bb=[round(v, 5) for v in bb], n=count), separators=(",", ":")).encode()
    return len(head).to_bytes(2, "little") + head + bytes(out)


if __name__ == "__main__":
    area, dest = sys.argv[1:3]
    top = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    B, R = pickle.load(open("work/bounds.pkl", "rb")), pickle.load(open("work/roads.pkl", "rb"))
    os.makedirs(dest, exist_ok=True)
    total = made = 0
    for p in json.load(open(f"{top}/{area}.json")):
        if p["id"] not in B or B[p["id"]][1] is None:
            print("no shape", p["id"], p["n"])
            continue
        views, f = [p["bb"]], f"{top}/g/{area}-{p['id']}.gz"
        if os.path.exists(f):
            b = gzip.open(f).read()
            h = json.loads(b[6:6 + int.from_bytes(b[4:6], "little")])
            if h.get("own"):
                views.append(h["bb"])
        z = gzip.compress(b"".join(layer(v, B[p["id"]][1], R.get(p["id"], [])) for v in views), 9, mtime=0)
        open(f"{dest}/{area}-{p['id']}.gz", "wb").write(z)
        total, made = total + len(z), made + 1
    print(area, made, "parks,", round(total / 1e6, 2), "MB,", round(total / max(made, 1) / 1000, 1), "KB each")

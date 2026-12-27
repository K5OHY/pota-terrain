"""Score a long trail that has no boundary, such as the Old Spanish National Historic Trail: trail.py REF OUT  (trails.json lists them)

POTA counts a trail as activated from public property within 100 feet of it, so this looks along the route itself:
  car   a public road within 25 m of the route. The spot is on the road.
  foot  the route on public land (PAD-US, owned outright). State trust land, tribal land, bases, closed land and water are left out.
Every STEP m with such a place, the C port of the engine scores the route toward each target. The leaders of each state, by car and on foot, are then
scored like a park's labeled spots: the original engine, at the spot and four points 20 m away.
Writes OUT/<ref>.json (the best spots of each state) and OUT/<ref>.gz (the colored line)."""
import collections, gzip, io, json, math, os, pickle, re, struct, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
import multiprocessing as mp
import numpy as np, requests, shapely
from shapely import wkb
from shapely.geometry import shape
from shapely.ops import substring
import cfg, score as S

LINES = "https://services1.arcgis.com/{}/arcgis/rest/services/{}/FeatureServer/{}/query"
ORG = dict(nps="fBc8EJBxQRMcHlei", usfs="gGHDlz6USftL5Pau")     # National Park Service, Forest Service
USGS = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Tran/GPKG/TRAN_{}_State_GPKG.zip"
PAD = "https://edits.nationalmap.gov/arcgis/rest/services/PAD-US/PAD_US_4_1/MapServer/0/query"
OVER, REL = "https://overturemaps-us-west-2.s3.amazonaws.com/", "release/2026-12-16.0/"
STEP, NEAR, CELL, APART = 100, 25, .2, 4000                 # m along the route, m to a road, degrees, m between two listed spots
M = 111320
ROAD = {"residential", "unclassified", "tertiary", "living_street", "primary", "secondary"}      # public unless marked otherwise
LANE = {"service", "track", "unknown"}                      # these can be somebody's driveway, so only on public land
T = ["e", "d", "b", *S.REG]
ROWS = ["subtype", "class", "names", "access_restrictions", "road_flags", "geometry"]
LIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trails.json")
net = threading.local()


def ask(url, data=None, **k):
    if not hasattr(net, "s"):
        net.s = requests.Session()
    for n in range(6):
        try:
            r = net.s.post(url, data=data, timeout=90, **k) if data else net.s.get(url, timeout=90, **k)
            r.raise_for_status()
            j = r.json() if data else r
            if data and "error" in j:
                raise IOError(j["error"])
            return j
        except Exception as ex:
            err = ex
            time.sleep(2 ** n / 2)
    raise err


def designated(state, name):
    """The pieces of a national trail in USGS's trail file of one state."""
    import sqlite3, tempfile, zipfile
    with tempfile.TemporaryDirectory() as d:
        open(d + "/z", "wb").write(ask(USGS.format(state)).content)
        z = zipfile.ZipFile(d + "/z")
        f = z.extract(next(n for n in z.namelist() if n.endswith(".gpkg")), d)
        R = sqlite3.connect(f).execute("select SHAPE from Trans_TrailSegment where nationaltraildesignation = ?", (name,)).fetchall()
    return [wkb.loads(g[8 + (0, 32, 48, 48, 64)[g[3] >> 1 & 7]:]) for g, in R]      # after a GeoPackage header


def route(t):
    """The trail as lines, one copy where branches share the way."""
    L = []
    for org, name, layer in t.get("from", []):
        n = 0
        while True:
            j = ask(LINES.format(ORG[org], requests.utils.quote(name), layer), dict(where=t.get("where", "1=1"), outFields="", outSR=4326, maxAllowableOffset=.00003, f="geojson", resultOffset=n, resultRecordCount=500))
            L += [shape(f["geometry"]) for f in j["features"] if f.get("geometry")]
            n += len(j["features"])
            if not j["features"] or not (j.get("exceededTransferLimit") or j.get("properties", {}).get("exceededTransferLimit")):
                break
    if "usgs" in t:
        L += [g for s in t["usgs"][1] for g in designated(s, t["usgs"][0])]
    g = shapely.force_2d(shapely.union_all(L))
    return [l for l in shapely.get_parts(shapely.line_merge(g) if g.geom_type == "MultiLineString" else g) if l.geom_type == "LineString"]


def points(lines):
    """Every STEP m: latitude, longitude, number of the line. A second branch within 60 m of the first is left out."""
    out, seen = [], set()
    for n, l in enumerate(lines):
        c = shapely.get_coordinates(l)
        k = math.cos(math.radians(c[:, 1].mean()))
        s = np.r_[0, np.cumsum(np.hypot(np.diff(c[:, 0]) * k, np.diff(c[:, 1])) * M)]
        if s[-1] < 50 and len(lines) > 50:
            continue
        for d in np.linspace(0, s[-1], max(2, round(s[-1] / STEP) + 1)):
            x, y = np.interp(d, s, c[:, 0]), np.interp(d, s, c[:, 1])
            q = round(y * M / 60), round(x * M * math.cos(math.radians(y)) / 60)
            if not any((q[0] + a, q[1] + b, m) in seen for a in (-1, 0, 1) for b in (-1, 0, 1) for m in range(max(0, n - 400), n)) if n and len(lines) <= 60 else q not in seen:
                out.append((y, x, n))
            seen.add((*q, n) if len(lines) <= 60 else q)
    return np.array(out)


def valid(g):
    try:
        return shapely.make_valid(g)
    except shapely.errors.GEOSException:
        return shapely.make_valid(g, method="structure")


def public(cells):
    """Land owned by the public and open to it: {cell: prepared shape}."""
    where = "Own_Type IN ('FED','STAT','LOC','JNT','DIST') AND Own_Name NOT IN ('SLB','DOD','TRIB') AND Pub_Access IN ('OA','RA') AND Des_Tp NOT IN ('MIL','TRIBL')"
    box = lambda c: ",".join(f"{v:.4f}" for v in (c[1] * CELL - .002, c[0] * CELL - .002, (c[1] + 1) * CELL + .002, (c[0] + 1) * CELL + .002))
    with ThreadPoolExecutor(8) as p:
        ids = dict(zip(cells, p.map(lambda c: ask(PAD, dict(where=where, geometry=box(c), geometryType="esriGeometryEnvelope", inSR=4326, spatialRel="esriSpatialRelIntersects",
                                                          returnIdsOnly="true", f="json")).get("objectIds") or [], cells)))
        every = sorted({i for v in ids.values() for i in v})

        def get(c):
            try:
                return ask(PAD, dict(objectIds=",".join(map(str, c)), outFields="OBJECTID,Unit_Nm,Mang_Name", outSR=4326, maxAllowableOffset=.0001, f="geojson"))["features"]
            except Exception:
                if len(c) == 1:
                    raise
                return get(c[:len(c) // 2]) + get(c[len(c) // 2:])
        F = sum(p.map(get, [every[i:i + 20] for i in range(0, len(every), 20)]), [])
    G, N = {}, {}
    for f in F:
        if f.get("geometry") and not re.search("Trust Land|Submerged|Resource Water", f["properties"]["Unit_Nm"] or ""):
            i = f["properties"]["OBJECTID"]
            G[i], N[i] = valid(shape(f["geometry"])), f["properties"]["Unit_Nm"] or ""
    print(len(every), "pieces of public land", len(G), "with a shape", flush=True)
    return {c: [(shapely.clip_by_rect(G[i], (c[1] - .02) * CELL, (c[0] - .02) * CELL, (c[1] + 1.02) * CELL, (c[0] + 1.02) * CELL), N[i]) for i in v if i in G] for c, v in ids.items()}


class File(io.RawIOBase):
    """A file on the web, read in ranges."""
    def __init__(s, url, size, tail):
        s.u, s.n, s.p, s.t = url, size, 0, tail
    seekable = readable = lambda s: True
    tell = lambda s: s.p

    def seek(s, o, w=0):
        s.p = o if w == 0 else s.p + o if w == 1 else s.n + o
        return s.p

    def read(s, k=-1):
        e, at = min(s.n, s.p + k) if k >= 0 else s.n, s.n - len(s.t)
        d = s.t[s.p - at:e - at] if s.p >= at else ask(s.u, headers={"Range": f"bytes={s.p}-{e - 1}"}).content
        s.p = e
        return d


def overture(theme, columns, cells):
    """Rows of an Overture theme whose box touches one of the cells."""
    import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq
    keep = np.zeros((900, 1800), bool)
    for a, b in cells:
        keep[a + 450, b + 900] = True
    total = np.pad(keep.cumsum(0).cumsum(1), ((1, 0), (1, 0)))

    def hit(x0, y0, x1, y1):
        i = lambda v, z, m: np.clip(np.floor(np.asarray(v, float) / CELL).astype(int) + z, 0, m - 1)
        a, b, c, d = i(y0, 450, 900), i(y1, 450, 900) + 1, i(x0, 900, 1800), i(x1, 900, 1800) + 1
        return total[b, d] - total[a, d] - total[b, c] + total[a, c] > 0
    text = ask(f"{OVER}?list-type=2&prefix={REL}{theme}/").text
    files = [(OVER + k, int(z)) for k, z in re.findall(r"<Key>([^<]+\.parquet)</Key>.*?<Size>(\d+)</Size>", text)]

    def head(f):
        u, n = f
        tail = ask(u, headers={"Range": f"bytes={n - 8}-{n - 1}"}).content
        tail = ask(u, headers={"Range": f"bytes={n - 8 - struct.unpack('<I', tail[:4])[0]}-{n - 1}"}).content
        md = pq.ParquetFile(File(u, n, tail)).metadata
        ix = {md.schema.column(i).path: i for i in range(md.num_columns)}
        st = lambda g, c: md.row_group(g).column(ix["bbox." + c]).statistics
        return [(u, n, tail, g) for g in range(md.num_row_groups) if hit(st(g, "xmin").min, st(g, "ymin").min, st(g, "xmax").max, st(g, "ymax").max)]

    def read(j):
        u, n, tail, g = j
        t = pq.ParquetFile(File(u, n, tail), pre_buffer=True).read_row_group(g, columns=[*columns, "bbox"])
        b = t["bbox"].combine_chunks()
        f = lambda c: pc.struct_field(b, c).to_numpy(zero_copy_only=False)
        return t.filter(pa.array(hit(f("xmin"), f("ymin"), f("xmax"), f("ymax")))).select(columns)
    with ThreadPoolExecutor(16) as p:
        jobs = sum(p.map(head, files), [])
    print(theme, len(jobs), "row groups", flush=True)
    with ThreadPoolExecutor(8) as p:
        return pa.concat_tables(p.map(read, jobs))


def private(ar):                                            # as in search.py
    return bool(ar) and ("as_private" in ar or "as_employee" in ar or ("'access_type': denied" in ar or "'access_type': 'denied'" in ar) and ("'when': NULL" in ar or "'when': None" in ar))


def no_cars(rules):
    """Closed to motor vehicles in both directions, such as a trail mapped as a track."""
    for r in rules or []:
        w = r.get("when") or {}
        if r["access_type"] == "denied" and {"motor_vehicle", "car"} & set(w.get("mode") or []) and not any(w.get(k) for k in ("heading", "during", "vehicle", "recognized", "using")):
            return True
    return False


def ground(g, flags):
    """A road without its bridges and tunnels."""
    cut = sorted(f.get("between") or [0, 1] for f in flags or [] if {"is_bridge", "is_tunnel", "is_covered"} & set(f["values"] or []))
    out, a = [], 0
    for b, c in cut + [[1, 1]]:
        if b - a > 1e-6:
            out.append(substring(g, a, b, normalized=True) if cut else g)
        a = max(a, c)
    return out


def access(P, lines):
    """Per point: 2 by car, 1 on foot, 0 neither, where the car stands, the road's name and the land's name."""
    cells = sorted({(math.floor(a / CELL), math.floor(b / CELL)) for a, b, _ in P})
    print(len(P), "points in", len(cells), "cells", flush=True)
    with ThreadPoolExecutor(3) as p:
        wet = p.submit(overture, "theme=base/type=water", ["is_intermittent", "geometry"], cells)
        land, seg = p.submit(public, cells), p.submit(overture, "theme=transportation/type=segment", ROWS, cells)
        land, seg, wet = land.result(), seg.result(), wet.result()
    own, name = np.zeros(len(P), bool), [""] * len(P)
    at = collections.defaultdict(list)
    for i, (a, b, _) in enumerate(P):
        at[math.floor(a / CELL), math.floor(b / CELL)].append(i)
    for c, I in at.items():
        for g, n in land[c]:
            if not g.is_empty:
                shapely.prepare(g)
                for i in np.array(I)[shapely.contains_xy(g, P[I, 1], P[I, 0])]:
                    own[i], name[i] = True, name[i] or n
    lakes = [g for g in (wkb.loads(g) for w, g in zip(wet["is_intermittent"].to_pylist(), wet["geometry"].to_pylist()) if not w) if shapely.get_dimensions(g) == 2]
    own[np.unique(shapely.STRtree(lakes).query(shapely.points(P[:, 1], P[:, 0]), predicate="within")[0])] = False      # nobody stands in a lake or river
    R = []
    for s, c, n, ar, fl, g in zip(*[seg[k].to_pylist() for k in ROWS]):
        if s == "road" and c in ROAD | LANE and not private(str(ar) if ar else "") and not no_cars(ar):
            R += [(c, (n or {}).get("primary") or "", l) for l in ground(wkb.loads(g), fl)]
    print(len(R), "roads", flush=True)
    flat = lambda g, k: shapely.transform(g, lambda q: q * [k * M, M])
    kind, spot, road = own.astype(int), P[:, :2].copy(), [("", "")] * len(P)
    for c, I in at.items():                                 # in meters, cell by cell
        k = math.cos(math.radians((c[0] + .5) * CELL))
        b = shapely.box((c[1] - .02) * CELL, (c[0] - .02) * CELL, (c[1] + 1.02) * CELL, (c[0] + 1.02) * CELL)
        J = TREE(R).query(b)
        if not len(J):
            continue
        G = [flat(R[j][2], k) for j in J]
        t = shapely.STRtree(G)
        pts = shapely.points(P[I, 1] * k * M, P[I, 0] * M)
        for q, near in zip(*t.query(pts, predicate="dwithin", distance=NEAR)):
            i, (cl, nm, _) = I[q], R[J[near]]
            if cl in LANE and not own[i]:
                continue
            d = pts[q].distance(G[near])
            if kind[i] < 2 or d < best[i]:
                e = G[near].interpolate(G[near].project(pts[q]))
                kind[i], spot[i], road[i] = 2, (e.y / M, e.x / k / M), (cl, nm)
                best[i] = d
    return kind, spot, road, name


tree, best = None, {}


def TREE(R):
    global tree
    if tree is None:
        tree = shapely.STRtree([r[2] for r in R])
    return tree


def heads(a, b):
    """{heading: [(target, angles, weight, flat ground)]} and the weights' sums, for a place."""
    H, total = {}, {}
    for t in S.targets(a, b):
        for q in ["e"] if t[1] == "US" else ["d", t[0]]:
            w = t[4] if q == "e" else 1.
            H.setdefault(S.hd(t), []).append((q, t[3], w, float(S.fom(S.flat(), t[3]))))
            total[q] = total.get(q, 0) + w
    return H, total


def rate(D, H, total, la, lo, engine):
    out = {q: np.zeros(len(la)) for q in total}
    for h, v in H.items():
        G = engine(S.profiles_for(D, la, lo, h))
        for q, pc, w, f in v:
            out[q] += w / total[q] * np.maximum(S.fom(G, pc) - f, -S.BLOCK)
    out["b"] = (out["e"] + out["d"]) / 2
    return np.stack([out.get(q, np.full(len(la), np.nan)) for q in T], 1)


def block(job):
    """Fast scores of a cell's points, or with `five` those of one spot on that engine, averaged over 5 places as in search.py."""
    I, la, lo, five = job
    a, b = la.mean(), lo.mean()
    H, total = heads(a, b)
    if five:
        dy = 20 / M
        dx = dy / math.cos(math.radians(a))
        la, lo = a + dy * np.array([0, 1, -1, 0, 0]), b + dx * np.array([0, 0, 0, 1, -1])
    D = S.Dem(lo.min() - .003, la.min() - .003, lo.max() + .003, la.max() + .003)
    if five:
        v = rate(D, H, total, la, lo, S.fast if five == "fast" else lambda P: np.array([S.run_engine(p) for p in P]))
        return I, (v.sum(0) - v.min(0) - v.max(0)) / 3, float(D.at(np.array([a]), np.array([b]))[0])
    return I, np.concatenate([rate(D, H, total, la[i:i + 500], lo[i:i + 500], S.fast) for i in range(0, len(la), 500)])


def states():
    f = os.path.join(cfg.SITE, "states.pkl")
    if not os.path.exists(f):
        t = overture("theme=divisions/type=division_area", ["subtype", "class", "region", "geometry"], [(a, b) for a in range(90, 360) for b in range(-900, -330)])
        G = collections.defaultdict(list)
        for s, c, r, g in zip(*[t[k].to_pylist() for k in ("subtype", "class", "region", "geometry")]):
            if s == "region" and c == "land" and (r or "").startswith("US-"):
                G[r].append(shapely.make_valid(wkb.loads(g)))
        pickle.dump({r: shapely.simplify(shapely.union_all(v), .0002) for r, v in G.items()}, open(f, "wb"))
    return pickle.load(open(f, "rb"))


def varints(v):
    out = bytearray()
    for n in v:
        while n > 127:
            out.append(n & 127 | 128)
            n >>= 7
        out.append(n)
    return bytes(out)


def leaders(st, kind, spot, V):
    """{(state, kind, target): the 12 best points by the fast engine, APART from each other}"""
    want = {}
    for s in sorted(set(st) - {""}):
        for k in (2, 1):
            I = np.flatnonzero((st == s) & (kind == k))
            for q in range(len(T)):
                got = []
                for i in I[np.argsort(-np.nan_to_num(V[I, q], nan=-99))]:
                    if all(math.hypot((spot[i, 0] - spot[j, 0]) * M, (spot[i, 1] - spot[j, 1]) * M * math.cos(math.radians(spot[i, 0]))) > APART for j in got):
                        got.append(i)
                    if len(got) == 12:
                        break
                want[s, k, q] = got
    return want


def main(ref, dest):
    t0 = time.time()
    t = next(x for x in json.load(open(LIST)) if x["id"] == ref)
    os.makedirs(cfg.SITE, exist_ok=True)
    L = route(t)
    P = points(L)
    G = states()
    st = np.full(len(P), "", object)
    for r, g in G.items():
        shapely.prepare(g)
        st[shapely.contains_xy(g, P[:, 1], P[:, 0])] = r[3:]
    print(ref, t["name"], len(L), "lines", len(P), "points", dict(collections.Counter(st)), round(time.time() - t0), "s", flush=True)
    kind, spot, road, land = access(P, L)
    print("by car", (kind == 2).sum(), "on foot", (kind == 1).sum(), "private or closed", (kind == 0).sum(), round(time.time() - t0), "s", flush=True)
    V = np.full((len(P), len(T)), np.nan)
    cells = collections.defaultdict(list)
    for i, (a, b) in enumerate(spot):
        if kind[i]:                                        # nowhere to stop, so no score
            cells[math.floor(a * 4), math.floor(b * 4)].append(i)
    jobs = [(np.array(I), spot[I, 0], spot[I, 1], None) for I in cells.values()]
    with mp.get_context("fork").Pool(cfg.CORES) as pool:
        for n, (I, v) in enumerate(pool.imap_unordered(block, jobs)):
            V[I] = v
            if n % 40 == 0:
                print(n, "of", len(jobs), "blocks", round(time.time() - t0), "s", flush=True)
        want = leaders(st, kind, spot, V)
        one = lambda i, five: (np.array([i]), spot[[i], 0], spot[[i], 1], five)
        near = {int(I[0]): v for I, v, z in pool.imap_unordered(block, [one(i, "fast") for i in sorted({i for v in want.values() for i in v})])}
        some = sorted({i for (s, k, q), v in want.items() for i in sorted(v, key=lambda i: -near[i][q])[:7]})      # these go to the original engine
        print(len(some), "leaders for the original engine", round(time.time() - t0), "s", flush=True)
        F = {int(I[0]): (v, z) for I, v, z in pool.imap_unordered(block, [one(i, "original") for i in some])}
    pickle.dump(dict(P=P, st=st, kind=kind, spot=spot, road=road, land=land, V=V, F=F), open(os.path.join(cfg.SITE, ref + ".pkl"), "wb"))
    write(t, dest)
    print("done", ref, os.path.getsize(f"{dest}/{ref}.gz") // 1000, "KB", round(time.time() - t0), "s")


def write(t, dest):
    """The two files for the page, from what main() kept."""
    ref = t["id"]
    P, st, kind, spot, road, land, V, F = (lambda d: [d[k] for k in ("P", "st", "kind", "spot", "road", "land", "V", "F")])(pickle.load(open(os.path.join(cfg.SITE, ref + ".pkl"), "rb")))
    out, want = {}, leaders(st, kind, spot, V)
    for s in sorted(set(st) - {""}):
        mine = st == s
        at = P[mine]
        o = out[s] = dict(box=[[round(float(f(at[:, 0])), 3), round(float(f(at[:, 1])), 3)] for f in (np.min, np.max)], km=[int((mine & (kind == k)).sum() * STEP / 1000) for k in (2, 1, 0)], spots=[])
        for k in (2, 1):
            use = sorted({i for q in range(len(T)) for i in sorted(F.keys() & set(want[s, k, q]), key=lambda i: -F[i][0][q])[:5]}, key=lambda i: -F[i][0][2])
            for i in use:
                v, z = F[i]
                o["spots"].append([round(spot[i, 0], 5), round(spot[i, 1], 5), "car" if k == 2 else "foot", road[i][0], road[i][1], land[i], round(z), *[round(float(x), 1) for x in v]])
    json.dump(dict(id=ref, name=t["name"], t=T, step=STEP, credit=t["credit"], exact=t.get("exact", ""), states={s: o for s, o in out.items() if o["spots"]}), open(f"{dest}/{ref}.json", "w"), separators=(",", ":"), ensure_ascii=False)
    # the line: runs of points, each a varint count, then zigzag steps in 1e-5 degree, then the kinds, then the scores in half dB by target
    runs, a = [], 0
    for i in range(1, len(P) + 1):
        if i == len(P) or P[i, 2] != P[a, 2] or abs(P[i, 0] - P[i - 1, 0]) + abs(P[i, 1] - P[i - 1, 1]) > .004:
            runs.append((a, i))
            a = i
    z = lambda d: np.where(d < 0, -2 * d - 1, 2 * d)
    q = np.rint(P[:, :2] * 1e5).astype(int)
    b = varints([len(runs), *[j - i for i, j in runs]]) + varints(z(np.diff(q, axis=0, prepend=[[0, 0]])).ravel().tolist())
    b = struct.pack("<II", len(P), len(b)) + b + kind.astype(np.int8).tobytes() + b"".join(np.where(np.isnan(V[:, j]), -128, np.clip(np.rint(np.nan_to_num(V[:, j]) * 2), -127, 127)).astype(np.int8).tobytes() for j in range(len(T)))
    open(f"{dest}/{ref}.gz", "wb").write(gzip.compress(b, 9, mtime=0))
    with open(LIST) as f:                                   # the page's menu
        done = [dict(id=x["id"], n=x["name"]) for x in json.load(f) if os.path.exists(f"{dest}/{x['id']}.gz")]
    json.dump(done, open(f"{dest}/trails.json", "w"), separators=(",", ":"), ensure_ascii=False)


if __name__ == "__main__":
    main(*sys.argv[1:3])

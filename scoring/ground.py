"""Color the whole park for the 3D view, roads or not, and find its best and worst ground (ground.py SHARD SHARDS).

A grid of points over the park is scored with the quick formula, leaving out open water. The leaders and losers are
searched more closely and checked on the engine. Reads work/res/<park>.pkl from search.py and writes work/g/<park>.gz:
  uint16 columns, rows, JSON length | JSON {"bb": edges, "own": 1 if work/g/<park>.jpg is its picture, "n": points,
  "e", "d", "b": [best, worst] for US, DX and both} each [lat, lon, dB] | US then DX grid, int8, 0.1 dB, -128 = not scored
"""
import glob, gzip, json, math, os, pickle, sys, time
import numpy as np, shapely
import cfg, export, search, score as S

NX, NY = 144, 92
BEST, WORST = 40, 9                          # quick-score leaders tried on the engine, for the best and the worst ground
VERSION = 2                                 # of the search; ground.yml redoes parks made by an older one
DY = 30 / 111320


def whole(o, g):
    """Edges for the whole park: the page picture's own where that shows nearly all of it, else wider ones."""
    a = export.frame(o, g)
    w, s, e, n = g.bounds
    if g.intersection(shapely.box(*a)).area > .97 * g.area:
        return a, 0
    for m in o["res"].values():                            # spots sit in the park or just beside it
        for v in m["spots"]:
            w, s, e, n = min(w, v["lon"]), min(s, v["lat"]), max(e, v["lon"]), max(n, v["lat"])
    cy, cx = (s + n) / 2, (w + e) / 2
    k = math.cos(math.radians(cy))
    hy = max((n - s) * 1.06, (e - w) * k * 1.06 * export.PH / export.PW)
    hx = hy * export.PW / export.PH / k
    return (cx - hx / 2, cy - hy / 2, cx + hx / 2, cy + hy / 2), 1


def ground(ref):
    t0 = time.time()
    o = pickle.load(open(f"work/res/{ref}.pkl", "rb"))
    g = export.B[ref][1]
    (W, So, E, N), own = whole(o, g)
    shapely.prepare(g)

    def points(W, So, E, N):
        lon, lat = np.meshgrid(W + (np.arange(NX) + .5) / NX * (E - W), N - (np.arange(NY) + .5) / NY * (N - So))
        lon, lat = lon.ravel(), lat.ravel()
        return lon, lat, np.flatnonzero(shapely.contains_xy(g, lon, lat))

    lon, lat, inside = points(W, So, E, N)
    if len(inside) < 60 and own:                           # small pieces far apart: show the ones around the road spots
        (W, So, E, N), own = export.frame(o, g), 0
        lon, lat, inside = points(W, So, E, N)
    if len(inside) < 12:
        return ref, 0, 0
    la, lo = lat[inside], lon[inside]
    T = S.targets(g.centroid.y, g.centroid.x)
    flat = S.flat()
    pflat = search.proxy34(np.zeros((1, len(S.DIST))))[0]
    H = {}
    for t in T:
        q = "e" if t[1] == "US" else "d"
        H.setdefault(S.hd(t), []).append((q, t[3], t[4] if q == "e" else 1., float(S.fom(flat, t[3]))))
    total = {q: sum(x[2] for v in H.values() for x in v if x[0] == q) for q in "ed"}
    cell = [(math.floor(y * 4), math.floor(x * 4)) for y, x in zip(la, lo)]      # one small elevation block at a time
    dem = {}

    def block(c):
        if c not in dem:
            i = [k for k in range(len(cell)) if cell[k] == c]
            if len(dem) > 12:
                dem.clear()
            dem[c] = S.Dem(lo[i].min() - .001, la[i].min() - .001, lo[i].max() + .001, la[i].max() + .001)
        return dem[c]

    def water(c, y, x):                                    # lakes and the sea are perfectly level in the elevation data
        z = np.array([block(c).at(y + a * DY, x + b * DY) for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))])
        return np.ptp(z, axis=0) < .01

    def quick(c, y, x):
        out = {q: np.zeros(len(y)) for q in "ed"}
        for h, v in H.items():
            G = search.proxy34(S.profiles_for(block(c), y, x, h))
            for q, pc, wt, _ in v:
                out[q] += wt / total[q] * np.maximum(search.fom34(G, pc) - search.fom34(pflat, pc), -S.BLOCK)
        out["b"] = (out["e"] + out["d"]) / 2
        return out

    est = {q: np.full(len(inside), np.nan) for q in "edb"}
    for c in sorted(set(cell)):
        i = np.array([k for k in range(len(cell)) if cell[k] == c])
        i = i[~water(c, la[i], lo[i])]
        for a in range(0, len(i), 800):
            for q, v in quick(c, la[i[a:a + 800]], lo[i[a:a + 800]]).items():
                est[q][i[a:a + 800]] = v
    dry = np.flatnonzero(~np.isnan(est["e"]))
    if len(dry) < 12:
        return ref, 0, 0
    est = {q: search.fair(est[q], k) for q, k in (("e", "us"), ("d", "dx"))}

    est["b"] = (est["e"] + est["d"]) / 2                    # both together

    order = {q: sorted((h for h in H if any(a[0] == q for a in H[h])), key=lambda h: -sum(a[2] for a in H[h] if a[0] == q)) for q in "ed"}
    share = {q: np.cumsum([sum(a[2] for a in H[h] if a[0] == q) for h in order[q]]) / total[q] for q in "ed"}
    ran = {}

    def engine(y, x, c, q, rough=False):
        """dB vs flat ground. rough: only the headings that carry the first 60% of the weight, to choose between points."""
        if q == "b":
            return (engine(y, x, c, "e", rough) + engine(y, x, c, "d", rough)) / 2
        n = int(np.searchsorted(share[q], .6)) + 1 if rough else len(order[q])
        s = 0
        for h in order[q][:n]:
            k = (round(y, 6), round(x, 6), h)
            if k not in ran:
                ran[k] = S.run_engine(S.profiles_for(block(c), np.array([y]), np.array([x]), h)[0])
            s += sum(wt / total[q] * max(float(S.fom(ran[k], pc)) - f, -S.BLOCK) for o, pc, wt, f in H[h] if o == q)
        return s / share[q][n - 1]

    def finer(k, q, sign):
        """The best point near grid point k: a 9 x 9 search inside its grid square, down to about 30 m."""
        dy, dx = (N - So) / NY, (E - W) / NX
        m = max(1, min(4, round(dy / 2 / DY)))
        u = np.linspace(-.5, .5, 2 * m + 1)
        X, Y = [v.ravel() for v in np.meshgrid(lo[k] + u * dx, la[k] + u * dy)]
        ok = shapely.contains_xy(g, X, Y) & ~water(cell[k], Y, X)
        if not ok.any():
            return la[k], lo[k]
        v = quick(cell[k], Y[ok], X[ok])[q]
        j = np.argmax(sign * v)
        return Y[ok][j], X[ok][j]

    metres = lambda a, b: math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * math.cos(math.radians(a[0])))

    def around(p, r, n=4):
        """n points r meters from p that are dry and in the park, plus p itself."""
        dy = r / 111320
        dx = dy / math.cos(math.radians(p[0]))
        t = np.arange(n) * 2 * math.pi / n
        y, x = p[0] + dy * np.sin(t), p[1] + dx * np.cos(t)
        ok = shapely.contains_xy(g, x, y) & ~water(p[2], y, x)
        return [p] + [(a, b, p[2]) for a, b in zip(y[ok], x[ok])]

    def steady(p, q):
        """Trimmed mean over the spot and four points 20 m away, as for the road spots."""
        if q == "b":                                       # each target trimmed on its own, so this agrees with the two scores
            return (steady(p, "e") + steady(p, "d")) / 2
        dy = 20 / 111320
        dx = dy / math.cos(math.radians(p[0]))
        v = [engine(p[0] + a * dy, p[1] + b * dx, p[2], q) for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))]
        return (sum(v) - min(v) - max(v)) / 3

    def spread(q, sign, count, gap):
        """Leaders of the quick scores, at least gap meters apart."""
        use = []
        for k in dry[np.argsort(-sign * est[q][dry])]:
            if all(metres((la[k], lo[k]), (la[j], lo[j])) > gap for j in use):
                use.append(k)
            if len(use) == count:
                break
        return use

    def search_best(q, sign, count, extra, before):
        """The quick formula can't tell the leaders apart (it is off by about 1 dB), so many of them race on the engine:
        all on the headings that matter most, the front third on every heading, then the ground around the first few."""
        P = [(*finer(k, q, sign), cell[k]) for k in spread(q, sign, count, gap)] + list(extra)
        rank = lambda P, rough: sorted(set(P), key=lambda p: -sign * engine(*p, q, rough))
        P = rank(rank(P, True)[:max(6, len(P) // 3)], False)
        for r, lead in (60, 4), (30, 3):
            P = rank(P + [b for p in P[:lead] for b in around(p, r)], False)
        final = []
        for p in P:                                        # finalists 25 m apart or more
            if all(metres(p, f) > 25 for f in final):
                final.append(p)
            if len(final) == 5:
                break
        final += [p for p in before if p not in final]     # the last run's answer, so a new search never does worse
        v = {p: steady(p, q) for p in final}
        p = max(v, key=lambda p: sign * v[p])
        return p, v[p]

    db = dict(e=lambda t: t["us"], d=lambda t: t["dx"], b=lambda t: (t["us"] + t["dx"]) / 2)
    area = g.area * 111320 ** 2 * math.cos(math.radians(g.centroid.y))
    gap = max(40, min(150, math.sqrt(area / 150)))         # leaders from different places, not one hilltop
    old = {}
    if os.path.exists(f"work/old/{ref}.gz"):
        b = gzip.open(f"work/old/{ref}.gz").read()
        old = json.loads(b[6:6 + int.from_bytes(b[4:6], "little")])
    ends = {q: [] for q in "edb"}
    for sign, count in (1, BEST), (-1, WORST):
        won = []
        for q in "edb":
            before = [(y, x, (math.floor(y * 4), math.floor(x * 4))) for y, x, _ in old.get(q, [])[sign < 0:][:1]]
            before = [p for p in before if p[2] in cell and shapely.contains_xy(g, p[1], p[0])]
            p, v = search_best(q, sign, count if q != "b" else count // 2, won, before)
            won.append(p)
            road = max((t for m in o["res"].values() for t in m["spots"]), key=lambda t: sign * db[q](t))
            if sign * db[q](road) >= sign * v:             # the road search looks closer, so it can win
                p, v = (road["lat"], road["lon"]), db[q](road)
            ends[q].append([round(float(p[0]), 5), round(float(p[1]), 5), round(float(v), 1)])
    os.makedirs("work/g", exist_ok=True)
    head = json.dumps(dict(v=VERSION, bb=[round(v, 5) for v in (W, So, E, N)], own=own, n=len(dry), **ends), separators=(",", ":")).encode()
    out = [np.array([NX, NY, len(head)], "<u2").tobytes(), head]
    for q in "ed":
        z = np.full(NX * NY, -128, np.int8)
        z[inside[dry]] = np.clip(np.rint(est[q][dry] * 10), -127, 127).astype(np.int8)
        out.append(z.tobytes())
    open(f"work/g/{ref}.gz", "wb").write(gzip.compress(b"".join(out), 9, mtime=0))
    export.dots(o, ref, *export.frame(o, g))               # road dots again, in case they were made before the last correction
    if own:
        export.picture(ref, g, W, So, E, N).save(f"work/g/{ref}.jpg", quality=70)
    return ref, len(dry), round(time.time() - t0)


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor, as_completed
    i, n = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 1)
    L = sys.argv[3:] or sorted(os.path.basename(f)[:-4] for f in glob.glob("work/res/*.pkl"))
    L = [r for r in L if export.B.get(r, (0, None))[1] is not None]      # scored once, but left out of the area since (areas/<area>.names.json)
    L.sort(key=lambda r: -export.B[r][1].area)
    with ProcessPoolExecutor(cfg.CORES) as p:
        jobs = {p.submit(ground, r): r for r in L[i::n]}
        bad = []
        for f in as_completed(jobs):
            try:
                print(*f.result(), flush=True)
            except Exception as ex:                        # one odd park must not cost the rest their colors
                bad.append(jobs[f])
                print(jobs[f], "FAILED", repr(ex)[:300], flush=True)
    if len(bad) > max(3, len(jobs) / 20):
        sys.exit(f"{len(bad)} of {len(jobs)} parks failed")

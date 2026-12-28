"""Best and worst spots toward each DX region on its own (region.py SHARD SHARDS), and the ground colored for it.

A region is one heading, so this is far cheaper than the full search: every spot is screened with the quick formula and
the leaders race on the engine. Needs work/res/<park>.pkl from search.py. Writes, for each park,
  work/r/<park>.json  {"EU": {"drive": {"b": spot, "w": spot, "t": typical dB}, "walk": ..., "any": [lat, lon, dB]}, ...}
                      spot = [lat, lon, kind, road, elevation ft, dB, lowest and highest dB within 20 m, gate]
  work/q/<park>.gz    uint16 columns, rows, JSON length | JSON {"bb": edges} | a grid per region in score.py's order,
                      int8, half dB steps, -128 = not scored
"""
import glob, gzip, json, math, os, pickle, sys, time
import numpy as np, shapely
import cfg, export, ground, search, score as S

NX, NY, MOST = ground.NX, ground.NY, 9000
LEADERS, LOSERS, FINAL = 22, 9, 4


def region(ref):
    t0 = time.time()
    o = pickle.load(open(f"work/res/{ref}.pkl", "rb"))
    g = export.B[ref][1]
    shapely.prepare(g)
    rng = np.random.default_rng(int(ref[3:]))
    d, w, _ = search.cands(ref)
    sets = {"drive": d, "walk": w}
    if "Wilderness" in o["name"] and w:                    # as in export.py: no cars in a wilderness
        sets.pop("drive")

    def points(W, So, E, N):
        lon, lat = np.meshgrid(W + (np.arange(NX) + .5) / NX * (E - W), N - (np.arange(NY) + .5) / NY * (N - So))
        return lon.ravel(), lat.ravel(), np.flatnonzero(shapely.contains_xy(g, lon.ravel(), lat.ravel()))

    edges, own = ground.whole(o, g)
    lon, lat, inside = points(*edges)
    if len(inside) < 60 and own:
        edges = export.frame(o, g)
        lon, lat, inside = points(*edges)
    W, So, E, N = edges
    open_ground = export.B[ref][2] != "pin" and len(inside) >= 12

    dem = {}
    where = {}                                             # the points that each quarter-degree block of elevation must cover
    for y, x in [(c[0], c[1]) for l in sets.values() for c in l] + list(zip(lat[inside], lon[inside])):
        c = (math.floor(y * 4), math.floor(x * 4))
        b = where.setdefault(c, [y, x, y, x])
        b[:] = min(b[0], y), min(b[1], x), max(b[2], y), max(b[3], x)

    def cell(y, x):
        c = (math.floor(y * 4), math.floor(x * 4))
        return c if c in where else min(where, key=lambda k: abs(k[0] - c[0]) + abs(k[1] - c[1]))

    def block(c):
        if c not in dem:
            if len(dem) > 12:
                dem.clear()
            a = where[c]
            dem[c] = S.Dem(a[1] - .004, a[0] - .004, a[3] + .004, a[2] + .004)
        return dem[c]

    def water(y, x):
        out = np.zeros(len(y), bool)
        for c, i in groups(y, x):
            z = [block(c).at(y[i] + a * ground.DY, x[i] + b * ground.DY) for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))]
            out[i] = np.ptp(np.array(z), axis=0) < .01
        return out

    def groups(y, x):
        by = {}
        for i, (a, b) in enumerate(zip(y, x)):
            by.setdefault(cell(a, b), []).append(i)
        return [(c, np.array(i)) for c, i in sorted(by.items())]

    flat = S.flat()
    pflat = search.proxy34(np.zeros((1, len(S.DIST))))[0]
    T = [t for t in S.targets(g.centroid.y, g.centroid.x) if t[1] != "US"]
    shapes = {}                                            # quick patterns, kept while a heading is in use

    def quick(y, x, h, pc):
        y, x = np.asarray(y, float), np.asarray(x, float)
        out = np.full(len(y), np.nan)
        for c, i in groups(y, x):
            for a in range(0, len(i), 800):
                j = i[a:a + 800]
                G = search.proxy34(S.profiles_for(block(c), y[j], x[j], h))
                out[j] = np.maximum(search.fom34(G, pc) - search.fom34(pflat, pc), -S.BLOCK)
        return search.fair(out, "one")

    metres = lambda a, b: math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * math.cos(math.radians(a[0])))
    ran = {}

    def engine(p, h, pc, f):
        k = (round(p[0], 6), round(p[1], 6), h)
        if k not in ran:
            ran[k] = S.run_engine(S.profiles_for(block(cell(*p[:2])), np.array([p[0]]), np.array([p[1]]), h)[0])
        return max(float(S.fom(ran[k], pc)) - f, -S.BLOCK)

    def five(p, r=20):
        dy = r / 111320
        dx = dy / math.cos(math.radians(p[0]))
        return [(p[0] + a * dy, p[1] + b * dx) for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))]

    def steady(p, one):
        """Trimmed mean, lowest and highest over the spot and four points 20 m away."""
        v = [one(q) for q in five(p)]
        return (sum(v) - min(v) - max(v)) / 3, min(v), max(v)

    def spread(est, P, sign, count, gap):
        use = []
        for k in np.argsort(-sign * np.where(np.isnan(est), -sign * 99, est)):
            if all(metres(P[k], P[j]) > gap for j in use):
                use.append(int(k))
            if len(use) == count:
                break
        return use

    def finish(P, one, sign, extra=()):
        """Steady scores for the first few places at least 25 m apart: (score, low, high, place)."""
        final = []
        for p in sorted(P, key=lambda p: -sign * one(p)):
            if all(metres(p, q) > 25 for q in final):
                final.append(p)
            if len(final) == FINAL:
                break
        return max(((*steady(p, one), p) for p in [*final, *extra]), key=lambda v: sign * v[0])

    dry = inside[~water(lat[inside], lon[inside])] if open_ground else []
    open_ground = len(dry) >= 12
    thin = {m: [l[i] for i in np.sort(rng.choice(len(l), MOST, replace=False))] if len(l) > MOST else l for m, l in sets.items()}
    res, grids = {}, []
    for name, _, b, pc, _ in T:
        h = S.hd((0, 0, b))
        f = float(S.fom(flat, pc))
        one = lambda p: engine(p, h, pc, f)
        out = {}
        for m, l in sets.items():
            if not l:
                continue
            P = thin[m]
            est = quick([p[0] for p in P], [p[1] for p in P], h, pc)
            y, x = np.array([p[0] for p in l]), np.array([p[1] for p in l])
            gap = 40 if len(l) < 200 else 90
            typ = float(np.median([one(l[i]) for i in rng.choice(len(l), min(9, len(l)), replace=False)]))
            out[m] = dict(t=round(typ, 1))
            old = [s for s in o["res"].get(m, {}).get("spots", [])]
            for key, sign, count in ("b", 1, LEADERS), ("w", -1, LOSERS):
                Q = [P[i] for i in spread(est, P, sign, count, gap)]
                lead = sorted(old, key=lambda s: -sign * s["reg"][name])[:1]      # the full search's best answer for this region
                more = [(s["lat"], s["lon"], (s["kind"], s["road"])) for s in lead]
                for p in sorted(Q, key=lambda p: -sign * one(p))[:3]:             # then the mapped points beside the leaders
                    r = np.hypot((y - p[0]) * 111320, (x - p[1]) * 111320 * math.cos(math.radians(p[0])))
                    Q += [l[i] for i in np.argsort(r)[1:6] if r[i] < 200]
                v, lo, hi, p = finish(list({(round(q[0], 6), round(q[1], 6)): q for q in Q}.values()), one, sign, more)
                z = float(S.profiles_for(block(cell(*p[:2])), np.array([p[0]]), np.array([p[1]]), 0)[0, 0])
                s = dict(lat=p[0], lon=p[1], kind=p[2][0], road=p[2][1])
                out[m][key] = [round(p[0], 5), round(p[1], 5), p[2][0], p[2][1], round(z * 3.28084), round(v, 1), round(lo, 1), round(hi, 1), export.gate(ref, s) if m == "drive" else 0]
        if open_ground:
            P = list(zip(lat[dry], lon[dry]))
            est = quick(lat[dry], lon[dry], h, pc)
            dy, dx = (N - So) / NY, (E - W) / NX
            u = np.linspace(-.5, .5, 2 * max(1, min(4, round(dy / 2 / ground.DY))) + 1)
            Q = []
            for i in spread(est, P, 1, LEADERS, 60):       # the best point inside each leading grid square
                X, Y = [v.ravel() for v in np.meshgrid(P[i][1] + u * dx, P[i][0] + u * dy)]
                ok = shapely.contains_xy(g, X, Y) & ~water(Y, X)
                if ok.any():
                    j = int(np.argmax(quick(Y[ok], X[ok], h, pc)))
                    Q.append((float(Y[ok][j]), float(X[ok][j])))
                else:
                    Q.append(P[i])
            for r in 60, 30:
                N8 = [q for p in sorted(Q, key=lambda p: -one(p))[:3] for q in five(p, r)[1:]]
                y, x = np.array([q[0] for q in N8]), np.array([q[1] for q in N8])
                Q += [q for q, k in zip(N8, shapely.contains_xy(g, x, y) & ~water(y, x)) if k]
            v, _, _, p = finish(list(dict.fromkeys(Q)), one, 1)
            road = max((out[m]["b"] for m in out), key=lambda s: s[5])
            out["any"] = [road[0], road[1], road[5]] if road[5] >= v else [round(float(p[0]), 5), round(float(p[1]), 5), round(v, 1)]
            z = np.full(NX * NY, -128, np.int8)
            z[dry] = np.clip(np.rint(est * 2), -127, 127).astype(np.int8)
            grids.append(z.tobytes())
        res[name] = out
    for k in "rq":
        os.makedirs("work/" + k, exist_ok=True)
    json.dump(res, open(f"work/r/{ref}.json", "w"), separators=(",", ":"), ensure_ascii=False)
    if grids:
        head = json.dumps(dict(bb=[round(v, 5) for v in edges]), separators=(",", ":")).encode()
        open(f"work/q/{ref}.gz", "wb").write(gzip.compress(np.array([NX, NY, len(head)], "<u2").tobytes() + head + b"".join(grids), 9, mtime=0))
    return ref, len(ran), round(time.time() - t0)


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor, as_completed
    i, n = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 1)
    L = sys.argv[3:] or sorted(os.path.basename(f)[:-4] for f in glob.glob("work/res/*.pkl"))
    L = [r for r in L if export.B.get(r, (0, None))[1] is not None]      # scored once, but left out of the area since (areas/<area>.names.json)
    L.sort(key=lambda r: -export.B[r][1].area)
    with ProcessPoolExecutor(cfg.CORES) as p:
        jobs = {p.submit(region, r): r for r in L[i::n]}
        bad = []
        for f in as_completed(jobs):
            try:
                print(*f.result(), flush=True)
            except Exception as ex:                        # one odd park must not cost the rest theirs
                bad.append(jobs[f])
                print(jobs[f], "FAILED", repr(ex)[:300], flush=True)
    if len(bad) > max(3, len(jobs) / 20):
        sys.exit(f"{len(bad)} of {len(jobs)} parks failed")

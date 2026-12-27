"""Color every park with the terrain engine itself (colors.py SHARD SHARDS), and look again for the best ground anywhere.

ground.py and region.py color parks with the quick formula, which reads close to average nearly everywhere: good ground looks
too poor and poor ground too good. This runs the C port of the engine (scoring/fast) at the same grid points. The best few
points for each target are then followed up on the original engine, and replace "Best anywhere" where they beat it.
Reads work/old/<park>.gz from ground.py, work/old/<park>.json from region.py and work/res/<park>.pkl. Writes
  work/g/<park>.gz    as ground.py does
  work/q/<park>.gz    as region.py does
  work/r/<park>.json  as region.py does, with every mapped spot tried on the engine toward each region
"""
import glob, gzip, json, math, os, pickle, sys, time
import numpy as np, shapely
import cfg, export, ground, search, score as S

LEAD, FINAL, BETTER = 10, 3, .15                            # places followed up, finalists, and dB needed to move a label
MOST = 9000                                                # road or trail spots tried in the largest parks


def color(ref):
    t0 = time.time()
    raw = gzip.open(f"work/old/{ref}.gz").read()
    nx, ny, n = np.frombuffer(raw, "<u2", 3)
    nx, ny, n = int(nx), int(ny), int(n)
    head = json.loads(raw[6:6 + n])
    old = np.frombuffer(raw, np.int8, nx * ny, 6 + n)
    W, So, E, N = head["bb"]
    g = export.B[ref][1]
    shapely.prepare(g)
    lon, lat = np.meshgrid(W + (np.arange(nx) + .5) / nx * (E - W), N - (np.arange(ny) + .5) / ny * (N - So))
    dry = np.flatnonzero(old != -128)
    la, lo = lat.ravel()[dry], lon.ravel()[dry]

    flat = S.flat()
    H, total = {}, {}
    for t in S.targets(g.centroid.y, g.centroid.x):
        for q in ["e"] if t[1] == "US" else ["d", t[0]]:
            w = t[4] if q == "e" else 1.
            H.setdefault(S.hd(t), []).append((q, t[3], w, float(S.fom(flat, t[3]))))
            total[q] = total.get(q, 0) + w

    dem = {}
    cells = np.array([(math.floor(y * 4), math.floor(x * 4)) for y, x in zip(la, lo)])

    def block(c):
        if c not in dem:
            i = (cells == c).all(1)
            if len(dem) > 12:
                dem.clear()
            dem[c] = S.Dem(lo[i].min() - .003, la[i].min() - .003, lo[i].max() + .003, la[i].max() + .003)
        return dem[c]

    def score(c, y, x, engine, only=None):
        """{target: dB over flat ground at each point}. only: skip the headings that this target doesn't use."""
        out = {q: np.zeros(len(y)) for q in total}
        for h, v in H.items():
            if only and not any(t[0] == only or only == "b" and t[0] in "ed" for t in v):
                continue
            G = engine(S.profiles_for(block(c), y, x, h))
            for q, pc, w, f in v:
                out[q] += w / total[q] * np.maximum(S.fom(G, pc) - f, -S.BLOCK)
        out["b"] = (out["e"] + out["d"]) / 2
        return out

    def toward(D, y, x, q, engine):
        """dB toward one region, which is a single heading"""
        h, pc, f = next((h, t[1], t[3]) for h, v in H.items() for t in v if t[0] == q)
        return np.maximum(S.fom(engine(S.profiles_for(D, np.asarray(y), np.asarray(x), h)), pc) - f, -S.BLOCK)

    est = {q: np.full(nx * ny, np.nan) for q in [*total, "b"]}
    for c in sorted({tuple(c) for c in cells.tolist()}):
        i = np.flatnonzero((cells == c).all(1))
        for a in range(0, len(i), 500):
            j = i[a:a + 500]
            for q, v in score(c, la[j], lo[j], S.fast).items():
                est[q][dry[j]] = v

    if (N - So) / ny * 111320 < 35:                        # small squares: average the neighbors, as the labels average 20 m around
        for q in est:
            z = np.pad(est[q].reshape(ny, nx), 1, constant_values=np.nan)
            near = np.stack([z[1 + a:1 + a + ny, 1 + b:1 + b + nx] for a in (-1, 0, 1) for b in (-1, 0, 1)])
            k = (~np.isnan(near)).sum(0)
            est[q] = np.where(np.isnan(est[q]), np.nan, (np.nansum(near, 0) / np.maximum(k, 1)).ravel())

    metres = lambda a, b: math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * math.cos(math.radians(a[0])))
    original = lambda P: np.array([S.run_engine(p) for p in P])

    def five(p, r):
        dy = r / 111320
        dx = dy / math.cos(math.radians(p[0]))
        return np.array([(p[0] + a * dy, p[1] + b * dx) for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))])

    def dryland(c, P):
        z = np.array([block(c).at(P[:, 0] + a * ground.DY, P[:, 1] + b * ground.DY) for a, b in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))])
        return shapely.contains_xy(g, P[:, 1], P[:, 0]) & (np.ptp(z, axis=0) >= .01)

    def follow(q, sign):
        """Best (or worst) ground: around the leading grid points on the fast engine, then a few finalists on the original."""
        use = []
        for k in np.argsort(-sign * est[q][dry]):
            if all(metres((la[k], lo[k]), (la[j], lo[j])) > 60 for j in use):
                use.append(k)
            if len(use) == LEAD:
                break
        def steady(p, c, engine):
            A = five(p, 20)
            v = score(c, A[:, 0], A[:, 1], engine, q)
            return float(np.mean([np.sort(v[t])[1:4].mean() for t in (("e", "d") if q == "b" else (q,))]))      # each target trimmed on its own, as in search.py

        P = []
        for k in use:                                      # climb from each leader, 40 m at a time and then 20
            c, p = tuple(cells[k].tolist()), np.array([la[k], lo[k]])
            for r in (40, 20):
                M = five(p, r)
                M = M[dryland(c, M) | (np.arange(5) == 0)]
                p = M[np.argmax(sign * score(c, M[:, 0], M[:, 1], S.fast, q)[q])]
            P.append((tuple(p), c))
        P = sorted(set(P), key=lambda p: -sign * steady(*p, S.fast))[:FINAL if sign > 0 else 1]
        v = [steady(*p, original) for p in P]
        k = int(np.argmax(sign * np.array(v)))
        best = [round(float(P[k][0][0]), 5), round(float(P[k][0][1]), 5), round(v[k], 1)]
        return best

    if len(dry) >= 12:
        for q in "edb":
            for i, sign in enumerate((1, -1)):
                p = follow(q, sign)
                if sign * p[2] > sign * head[q][i][2] + BETTER:
                    head[q][i] = p

    f = f"work/old/{ref}.json"
    R = json.load(open(f)) if os.path.exists(f) else {}
    if R:
        d, w, _ = search.cands(ref)
        for m, L in ("drive", d), ("walk", w):
            if not L or m not in next(iter(R.values())):
                continue
            if len(L) > MOST:
                L = [L[i] for i in np.sort(np.random.default_rng(int(ref[3:])).choice(len(L), MOST, replace=False))]
            y, x = np.array([p[0] for p in L]), np.array([p[1] for p in L])
            at = np.array([(math.floor(a * 4), math.floor(b * 4)) for a, b in zip(y, x)])
            v = {q: np.zeros(len(L)) for q in R}
            for c in sorted({tuple(c) for c in at.tolist()}):
                i = np.flatnonzero((at == c).all(1))
                D = S.Dem(x[i].min() - .003, y[i].min() - .003, x[i].max() + .003, y[i].max() + .003)
                for q in R:
                    v[q][i] = toward(D, y[i], x[i], q, S.fast)
            for q in R:
                for key, sign in ("b", 1), ("w", -1):
                    use = []
                    for k in np.argsort(-sign * v[q]):
                        if all(metres(L[k], L[j]) > 25 for j in use):
                            use.append(k)
                        if len(use) == LEAD:
                            break
                    near = {k: S.Dem(x[k] - .003, y[k] - .003, x[k] + .003, y[k] + .003) for k in use}
                    five_ = lambda k, engine: np.sort(toward(near[k], *five(L[k], 20).T, q, engine))
                    use = sorted(use, key=lambda k: -sign * five_(k, S.fast)[1:4].mean())[:FINAL]
                    n5 = {k: five_(k, original) for k in use}
                    k = max(use, key=lambda k: sign * n5[k][1:4].mean())
                    best = float(n5[k][1:4].mean())
                    if sign * best > sign * R[q][m][key][5] + BETTER:
                        p = L[k]
                        z = float(near[k].at(np.array([p[0]]), np.array([p[1]]))[0])
                        s = dict(lat=p[0], lon=p[1], kind=p[2][0], road=p[2][1])
                        R[q][m][key] = [round(p[0], 5), round(p[1], 5), p[2][0], p[2][1], round(z * 3.28084), round(best, 1),
                                        round(float(n5[k][0]), 1), round(float(n5[k][4]), 1), export.gate(ref, s) if m == "drive" else 0]
        for q, v in R.items():
            if "any" in v and len(dry) >= 12:
                p = follow(q, 1)
                road = max((v[m]["b"] for m in ("drive", "walk") if m in v), key=lambda s: s[5])
                if p[2] > max(v["any"][2], road[5]) + BETTER:
                    v["any"] = p
                elif road[5] >= v["any"][2]:
                    v["any"] = [road[0], road[1], road[5]]

    for k in "g", "q", "r":
        os.makedirs("work/" + k, exist_ok=True)

    def save(path, head, qs, scale):
        out = [b""]
        for q in qs:
            z = np.full(nx * ny, -128, np.int8)
            z[dry] = np.clip(np.rint(est[q][dry] * scale), -127, 127).astype(np.int8)
            out.append(z.tobytes())
        h = json.dumps(head, separators=(",", ":")).encode()
        open(path, "wb").write(gzip.compress(np.array([nx, ny, len(h)], "<u2").tobytes() + h + b"".join(out), 9, mtime=0))

    save(f"work/g/{ref}.gz", {**head, "c": 1}, "ed", 10)   # c: colored by the engine
    save(f"work/q/{ref}.gz", dict(bb=head["bb"]), S.REG, 2)
    if R:
        json.dump(R, open(f"work/r/{ref}.json", "w"), separators=(",", ":"), ensure_ascii=False)
    return ref, len(dry), round(time.time() - t0)


if __name__ == "__main__":
    from concurrent.futures import ProcessPoolExecutor, as_completed
    i, n = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 1)
    L = sys.argv[3:] or sorted(os.path.basename(f)[:-3] for f in glob.glob("work/old/*.gz"))
    L = [r for r in L if export.B.get(r, (0, None))[1] is not None]      # scored once, but left out of the area since (areas/<area>.names.json)
    L.sort(key=lambda r: -export.B[r][1].area)
    with ProcessPoolExecutor(cfg.CORES) as p:
        jobs = {p.submit(color, r): r for r in L[i::n]}
        bad = []
        for f in as_completed(jobs):
            try:
                print(*f.result(), flush=True)
            except Exception as ex:                        # one odd park must not cost the rest their colors
                bad.append(jobs[f])
                print(jobs[f], "FAILED", repr(ex)[:300], flush=True)
    if len(bad) > max(1, len(jobs) / 20):
        sys.exit(f"{len(bad)} of {len(jobs)} parks failed")

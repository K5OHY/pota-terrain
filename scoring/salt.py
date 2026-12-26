"""Where salt water beside a park makes a vertical the better antenna, and in which directions -> salt/<area>.json

    python salt.py AREA OUT.json [PARK ...]      (run in the area's work folder, after prep.sh and
    python overture_big.py theme=base/type=water subtype,class,is_salt,names,geometry work/water)

Per park, by car ("drive") and on foot or trail ("walk"): s = spots, t = which spot is best for each target. A spot has ft = feet to
the water, g = dB the water adds to a vertical at 5 degrees on headings 0, 10 ... 350, and v = for each target, at the angles
signals arrive from there, [dB the water adds to a vertical, dB that vertical is then ahead of a 30 ft dipole].

A vertical over soil loses its low angles below the pseudo-Brewster angle, about 15 degrees on 20 m. Salt water brings that angle
under 1 degree, but only on headings that cross the water, and only if it starts close to the antenna.

Water: Overture's base/water, which holds OpenStreetMap's coastline. See salty() for what counts as salt.
Ground, and the patterns of both antennas: Antenna Bench (https://github.com/K5OHY/antenna-bench), NEC, 20 m.
Mixed ground: the field at an antenna near the surface is solved step by step along each heading, land and water each with their
own surface impedance, so the gain fades smoothly as the shore gets farther away. It is compared with the same heading over soil.
Flat ground only, so spots more than HIGH feet above the water are skipped. Not checked against on-air tests."""
import glob, json, math, multiprocessing as mp, os, sys
import numpy as np

MHZ, LAM = 14.2, 299.792458 / 14.2
SOIL, SALT = (13, .005), (81, 5.0)                     # relative permittivity, S/m: "average ground" and "salt water" in Antenna Bench
# dBi at 0, 2, 4 ... 36 degrees over average ground: quarter-wave vertical, base at 4 ft, 2 radials; flat dipole at 30 ft, broadside
VERT = [-30, -13.1, -8.1, -5.5, -3.9, -2.8, -2.0, -1.4, -1.0, -.7, -.5, -.4, -.3, -.3, -.4, -.5, -.6, -.7, -.9]
DIPOLE = [-30, -12.5, -6.6, -3.3, -1.0, .8, 2.1, 3.2, 4.0, 4.7, 5.3, 5.7, 6.0, 6.3, 6.5, 6.6, 6.7, 6.8, 6.8]
CELL, FAR, STEP = 10, 3000, LAM / 4                    # meters: map cell, how far out the water is read, step along a heading
HIGH, NEAR = 30, 400                                   # feet above the water, meters from the water
HELP = 3.                                              # dB at 5 degrees that salt water has to add on some heading for a park to be listed
ELEV = np.array([1, 2, 3, 4, 6, 8, 10, 13, 16, 20, 25, 30, 34])
ONE = np.arange(1, 35)                                 # the angles the scores use
N = int(FAR / STEP)
OUT = (np.arange(N) + .5) * STEP                       # distances from the antenna


def impedance(ground, th):
    e = ground[0] - 60j * LAM * ground[1]
    e = np.conj(e)                                     # fields go as exp(-iwt) here
    return np.sqrt(e - np.cos(th) ** 2) / e


def gain(share):
    """dB gained over all-soil ground at ELEV, for (profiles, N) shares of salt water, nearest the antenna first."""
    k = 2 * math.pi / LAM
    th = np.radians(ELEV)[None]
    q = 1 - np.cos(th)
    s = share[:, ::-1, None]                           # the wave comes in from far away
    beyond = (share[:, -int(500 / STEP):].mean(1) > .5)[:, None]
    zl, zs = impedance(SOIL, th), impedance(SALT, th)
    c = k / 2 * math.sqrt(2 / (math.pi * k)) * np.exp(-.25j * math.pi)
    full = np.sqrt(math.pi / (k * q)) * np.exp(.25j * math.pi)
    lag = np.arange(N)
    w = (2 * (np.sqrt(lag + 1) - np.sqrt(lag)) * math.sqrt(STEP))[:, None] * np.exp(1j * k * q * (lag[:, None] + .5) * STEP)
    z0 = np.where(beyond, zs, zl)
    u0 = 2 / (1 + c * z0 * full)
    tail = full - np.cumsum(w, 0)
    zu = np.empty((len(share), N, len(ELEV)), complex)
    for i in range(N):
        z = zl + (zs - zl) * s[:, i]
        past = np.einsum("pja,ja->pa", zu[:, :i], w[i:0:-1]) if i else 0
        u = (2 - c * z0 * u0 * tail[i] - c * past) / (1 + c * z * w[0])
        zu[:, i] = z * u
    return 20 * np.log10(np.abs(u) / np.abs(2 / (1 + c * zl * full)))


def salty(files):
    """Salt water as one shape. Overture rarely says is_salt, but its ocean already runs into most bays. Added to it: what is
    marked salt and joins it, and bays, lagoons and tidal channels that open into it. Rivers, canals, reservoirs and lakes
    are left out unless marked salt, so the upper ends of estuaries are not claimed."""
    import duckdb, shapely
    from shapely import wkb
    rows = duckdb.connect().execute("select subtype,class,is_salt,coalesce(names.primary,''),geometry from read_parquet(?)", [files]).fetchall()
    S, more = [], []
    for sub, cl, salt, name, g in rows:
        g = wkb.loads(bytes(g))
        if g.geom_type not in ("Polygon", "MultiPolygon"):
            continue
        if sub == "ocean":
            S.append(g)
        elif salt or salt is None and cl in ("bay", "lagoon", "tidal_channel", "strait", "water") and "lake" not in name.lower():
            more.append(g)
    more, left = np.array(more, object), np.ones(len(more), bool)
    last = np.array(S, object)
    for _ in range(3):                                 # ocean, a bay off it, and a smaller bay off that
        hit = np.unique(shapely.STRtree(more).query(last, "dwithin", .0002)[1])
        hit = hit[left[hit]]
        left[hit] = False
        last = more[hit]
        S += list(last)
        if not len(hit):
            break
    return S


def raster(shapes, w, s, e, n):
    """CELL-sized map of salt water, and how to look it up."""
    import shapely
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    kx = 111320 * math.cos(math.radians((s + n) / 2))
    nx, ny = math.ceil((e - w) * kx / CELL), math.ceil((n - s) * 111320 / CELL)
    T = shapely.STRtree(shapes)
    g = [shapes[i] for i in T.query(shapely.box(w, s, e, n), "intersects")]
    m = rasterize(g, (ny, nx), transform=from_bounds(w, s, e, n, nx, ny), dtype=np.uint8) if g else np.zeros((ny, nx), np.uint8)
    return m, lambda la, lo: ((lo - w) * kx / CELL, (n - la) * 111320 / CELL)


def shares(m, x, y, head):
    """Share of salt water at each distance out along the headings, across the width that carries the wave there: (headings, N)."""
    a = np.radians(np.asarray(head, float))[:, None, None]
    off = np.linspace(-1, 1, 5)[None, None] * np.minimum(.5 * np.sqrt(LAM * OUT), 120)[None, :, None]
    d = OUT[None, :, None]
    c = np.clip((x + (d * np.sin(a) + off * np.cos(a)) / CELL).astype(int), 0, m.shape[1] - 1)
    r = np.clip((y - (d * np.cos(a) - off * np.sin(a)) / CELL).astype(int), 0, m.shape[0] - 1)
    return m[r, c].mean(2)


def fom(db, pct):
    return 10 * math.log10((10 ** (np.asarray(db) / 10) * np.asarray(pct)[:34] / 100).sum())


def lead(G, T):
    """How far the vertical is ahead of the dipole for each target, from gains by heading (deg / 10): e, d, b and the six DX regions."""
    v, d = np.interp(ONE, np.arange(19) * 2, VERT), np.interp(ONE, np.arange(19) * 2, DIPOLE)
    out, us, tot = {}, 0, 0
    for name, group, brg, pct, wt in T:
        x = fom(v + np.interp(ONE, ELEV, G[round(brg / 10) % 36]), pct) - fom(d, pct)
        if group == "US":
            us, tot = us + wt * x, tot + wt
        else:
            out[name] = x
    out["d"] = sum(out.values()) / len(out)
    out["e"] = us / tot
    out["b"] = (out["e"] + out["d"]) / 2
    return out


def park(ref):
    import score as S, search
    import shapely
    from scipy.ndimage import distance_transform_edt
    g = search.B[ref][1]
    pad = (FAR + 300) / 111320
    w, s, e, n = g.bounds
    px = pad / math.cos(math.radians(n))
    m, at = raster(SHAPES, w - px, s - pad, e + px, n + pad)
    if not m.any():
        return ref, None
    dist = distance_transform_edt(m == 0) * CELL
    drive, walk, _ = search.cands(ref)
    T = S.targets(g.centroid.y, g.centroid.x)
    inland = lead(np.zeros((36, len(ELEV))), T)
    want = {}
    for t in T:
        for k in ([t[0], "d"] if t[1] == "DX" else ["e"]):
            want.setdefault(k, {}).setdefault(round(t[2] / 10) % 36, 0)
            want[k][round(t[2] / 10) % 36] += t[4]
    res = {}
    for mode, L in ("drive", drive), ("walk", walk):
        P = []
        for la, lo, tag in L:
            x, y = at(la, lo)
            r, c = int(y), int(x)
            if 0 < dist[r, c] <= NEAR:
                P.append((la, lo, tag, x, y, dist[r, c]))
        if not P:
            continue
        near = OUT < 800
        wt = 1 / np.sqrt(OUT[near] + 5)
        Q = np.array([(shares(m, p[3], p[4], range(0, 360, 10))[:, near] * wt).sum(1) for p in P])
        pick = set()
        for heads in want.values():                    # the most promising for each target go to the full sum
            v = sum(Q[:, h] * x for h, x in heads.items())
            pick |= set(np.argsort(-v)[:8].tolist())
        done = []
        for i in sorted(pick):
            la, lo, tag, x, y, far = P[i]
            G = gain(shares(m, x, y, range(0, 360, 10)))
            G5 = np.array([np.interp(5, ELEV, v) for v in G])
            done.append((lead(G, T), i, G5))
        done = [q for q in done if height(P[q[1]][0], P[q[1]][1]) <= HIGH]
        if not done:
            continue
        o, ids = {}, {}
        spots = []
        for k in [*S.REG, "e", "d", "b"]:
            q = max(done, key=lambda q: q[0][k])
            if q[1] not in ids:
                la, lo, tag, x, y, far = P[q[1]]
                ids[q[1]] = len(spots)
                spots.append(dict(a=round(la, 5), o=round(lo, 5), k=tag[0], r=tag[1], ft=int(round(far * 3.281, -1)), g=[round(float(v), 1) for v in q[2]],
                                  v={t: [round(float(v - inland[t]), 1), round(float(v), 1)] for t, v in q[0].items()}))
            o[k] = ids[q[1]]
        if max(max(x["g"]) for x in spots) >= HELP:
            res[mode] = dict(s=spots, t=o)
    return ref, res or None


def height(la, lo):
    """Feet above sea level."""
    import score as S
    d = S.Dem(lo - .0002, la - .0002, lo + .0002, la + .0002, pad=60)
    return float(d.at(np.array([la]), np.array([lo]))[0]) * 3.281


SHAPES = None

if __name__ == "__main__":
    import shapely, search
    SHAPES = np.array(salty(sorted(glob.glob("work/water/*.parquet"))), object)
    near = shapely.STRtree(SHAPES)
    refs = [r for r, b in search.B.items() if b[1] is not None and not b[1].is_empty and len(near.query(b[1], "dwithin", NEAR / 90000))]
    if len(sys.argv) > 3:
        refs = [r for r in refs if r in sys.argv[3:]]
    print(len(refs), "parks near salt water", flush=True)
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    with mp.get_context("fork").Pool(int(os.environ.get("POTA_CORES", os.cpu_count() or 4))) as p:
        R = {}
        for ref, r in p.imap_unordered(park, refs):
            print(ref, search.B[ref][0]["name"], "yes" if r else "no", flush=True)
            if r:
                R[ref] = r
    json.dump(dict(sorted(R.items())), open(sys.argv[2], "w"), separators=(",", ":"))

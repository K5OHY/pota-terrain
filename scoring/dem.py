"""Download the USGS 3DEP 1 arc-second tiles this area's parks need (dem.py SHARD SHARDS), or everything for the area's maps
(dem.py area)."""
import json, math, os, pickle, sys
from concurrent.futures import ThreadPoolExecutor
import requests, cfg
URL = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/{0}/USGS_1_{0}.tif"


def tiles(bounds, pad=0.07):
    w, s, e, n = bounds
    k = pad / math.cos(math.radians(n))
    return {f"n{la + 1:02d}w{-lo:03d}" for la in range(math.floor(s - pad), math.floor(n + pad) + 1)
            for lo in range(math.floor(w - k), math.floor(e + k) + 1)}


def get(t):
    f = f"{cfg.DEM}/{t}.tif"
    if os.path.exists(f):
        return t, "have"
    for k in range(5):
        try:
            with requests.get(URL.format(t), stream=True, timeout=60) as r:
                if r.status_code in (403, 404):
                    return t, "none"              # open sea or another country
                r.raise_for_status()
                size = 0
                with open(f + ".part", "wb") as o:
                    for b in r.iter_content(1 << 20):
                        size += o.write(b)
                if size != int(r.headers["content-length"]):
                    raise IOError("short download")
            os.replace(f + ".part", f)
            return t, "new"
        except Exception as ex:
            err = ex
    raise SystemExit(f"tile {t}: {err}")


if __name__ == "__main__":
    if sys.argv[1:] == ["area"]:                  # every tile under the overview map
        a = json.load(open("area.json"))
        if a.get("state"):
            need = tiles(a["bbox"], 0)
        else:
            r = a["miles"] / 69.05 * 1.05
            (la, lo), k = a["center"], math.cos(math.radians(a["center"][0]))
            need = tiles((lo - r / k, la - r, lo + r / k, la + r), 0)
        sys.argv[1:] = []
    else:
        need = set()
    B, RD = pickle.load(open("work/bounds.pkl", "rb")), pickle.load(open("work/roads.pkl", "rb"))
    i, n = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 1)
    L = sorted([r for r in B if B[r][1] is not None and not B[r][1].is_empty], key=lambda r: (-len(RD.get(r, [])), r))[i::n]
    need = need.union(*[tiles(p.bounds) for r in L for p in getattr(B[r][1], "geoms", [B[r][1]])])
    os.makedirs(cfg.DEM, exist_ok=True)
    with ThreadPoolExecutor(8) as p:
        R = list(p.map(get, sorted(need)))
    print(len(need), "tiles;", "no tile:", [t for t, s in R if s == "none"])

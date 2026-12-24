"""1 arc-second elevation tiles, USGS 3DEP for the US and Copernicus GLO-30 south of it, fetched the first time they are needed and shared by every process."""
import fcntl, os
import requests, cfg
URL = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/{0}/USGS_1_{0}.tif"


COP = "https://copernicus-dem-30m.s3.amazonaws.com/{0}/{0}.tif"      # a surface model: it includes trees and buildings
SOUTH = 13                                     # below this latitude USGS has nothing the site needs


def url(t):
    return (COP if t.startswith("Cop") else URL).format(t)


def tile(la, lo):
    """Name of the tile whose south-west corner is (la, lo)."""
    if la < SOUTH:
        return f"Copernicus_DSM_COG_10_{'S' if la < 0 else 'N'}{abs(la):02d}_00_{'W' if lo < 0 else 'E'}{abs(lo):03d}_00_DEM"
    return f"n{la + 1:02d}w{-lo:03d}"


def fetch(t):
    """Path of the tile on disk, or None where USGS has none (open sea, or far into another country)."""
    f = f"{cfg.DEM}/{t}.tif"
    if os.path.exists(f):
        return f
    if os.path.exists(f + ".none"):
        return None
    os.makedirs(cfg.DEM, exist_ok=True)
    with open(f + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.exists(f):                      # another process got it while we waited
            return f
        for _ in range(5):
            try:
                with requests.get(url(t), stream=True, timeout=60) as r:
                    if r.status_code in (403, 404):
                        open(f + ".none", "w").close()
                        return None
                    r.raise_for_status()
                    size = 0
                    with open(f + ".part", "wb") as o:
                        for b in r.iter_content(1 << 20):
                            size += o.write(b)
                    if size != int(r.headers["content-length"]):
                        raise IOError("short download")
                os.replace(f + ".part", f)
                return f
            except Exception as ex:
                err = ex
    raise RuntimeError(f"tile {t}: {err}")


class Wide:
    """Coarse elevation for a picture several degrees across, where full tiles would fill the memory. Used like score.Dem."""
    def __init__(s, w, so, e, n, width):
        import math
        from concurrent.futures import ThreadPoolExecutor
        import numpy as np
        s.k = k = max(16, min(1200, math.ceil(width / (e - w))))      # points per degree
        s.x0, s.y0 = math.floor(w), math.floor(n) + 1
        nx, ny = math.floor(e) + 1 - s.x0, s.y0 - math.floor(so)
        s.z = np.zeros((ny * k, nx * k), np.float32)
        T = [(r, c) for r in range(ny) for c in range(nx)]
        with ThreadPoolExecutor(12) as p:
            for (r, c), v in zip(T, p.map(lambda t: overview(tile(s.y0 - 1 - t[0], s.x0 + t[1]), k), T)):
                if v is not None:
                    s.z[r * k:(r + 1) * k, c * k:(c + 1) * k] = np.nan_to_num(v)

    def at(s, lat, lon):
        import numpy as np
        r = np.clip(((s.y0 - lat) * s.k).astype(int), 0, s.z.shape[0] - 1)
        c = np.clip(((lon - s.x0) * s.k).astype(int), 0, s.z.shape[1] - 1)
        return s.z[r, c]


def overview(t, n):
    """The whole tile averaged down to n x n, read from the server without downloading it all. None where there is no tile."""
    import numpy as np, rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import Window
    f = f"{cfg.DEM}/{t}.tif"
    if not os.path.exists(f):
        for _ in range(5):
            try:
                code = requests.head(url(t), timeout=30).status_code
                break
            except requests.RequestException as ex:
                err = ex
        else:
            raise err
        if code in (403, 404):
            return None
        f = "/vsicurl/" + url(t)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY=6, GDAL_HTTP_RETRY_DELAY=1), rasterio.open(f) as d:
        v = d.read(1, out_shape=(n, n), resampling=Resampling.average, window=Window(6, 6, 3600, 3600)).astype(np.float32)
    v[(v < -500) | (v > 9000)] = np.nan
    return v

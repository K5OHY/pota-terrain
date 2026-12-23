"""USGS 3DEP 1 arc-second elevation tiles, fetched the first time they are needed and shared by every process."""
import fcntl, os
import requests, cfg
URL = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/{0}/USGS_1_{0}.tif"


def tile(la, lo):
    """Name of the tile whose south-west corner is (la, lo)."""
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
                with requests.get(URL.format(t), stream=True, timeout=60) as r:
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


def overview(t, n):
    """The whole tile averaged down to n x n, read from the server without downloading it all. None where there is no tile."""
    import numpy as np, rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import Window
    f = f"{cfg.DEM}/{t}.tif"
    if not os.path.exists(f):
        for _ in range(5):
            try:
                code = requests.head(URL.format(t), timeout=30).status_code
                break
            except requests.RequestException as ex:
                err = ex
        else:
            raise err
        if code in (403, 404):
            return None
        f = "/vsicurl/" + URL.format(t)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY=6, GDAL_HTTP_RETRY_DELAY=1), rasterio.open(f) as d:
        v = d.read(1, out_shape=(n, n), resampling=Resampling.average, window=Window(6, 6, 3600, 3600)).astype(np.float32)
    v[(v < -500) | (v > 9000)] = np.nan
    return v

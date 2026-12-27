"""1 arc-second elevation tiles, USGS 3DEP for the US, Canada's MRDEM for Canada and Copernicus GLO-30 far south, fetched the first time they are needed and shared by every process."""
import fcntl, json, os
import requests, cfg
URL = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/{0}/USGS_1_{0}.tif"


COP = "https://copernicus-dem-30m.s3.amazonaws.com/{0}/{0}.tif"      # a surface model: it includes trees and buildings
SOUTH = 13                                     # below this latitude USGS has nothing the site needs


# Canadian areas use Canada's own bare-ground map wherever it has data, a little way into the US too, so there is no step at the border.
# The USGS files do cover Canada, but with old data that is off by 30 to 100 m in much of the mountains and the north.
MRDEM = "https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif"
# An area's work folder must therefore say which area it is. Without that, Canadian parks would quietly get the USGS files.
if os.path.isdir("work") and not os.path.exists("area.json"):
    raise SystemExit("area.json is missing from this work folder, so the right elevation map isn't known")
CANADA = os.path.exists("area.json") and json.load(open("area.json")).get("refs") == "CA-"
NET = dict(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_HTTP_MAX_RETRY=6, GDAL_HTTP_RETRY_DELAY=1, GDAL_HTTP_TIMEOUT=60, GDAL_NUM_THREADS="ALL_CPUS", GDAL_HTTP_MULTIPLEX="YES", VSI_CACHE="TRUE")


def mrdem(la, lo, n, how="bilinear"):
    """MRDEM on an n x n grid over the 1 degree square with south-west corner (la, lo). NaN where it has nothing."""
    import numpy as np, rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.warp import reproject, transform_bounds
    from rasterio.windows import Window
    z = np.full((n, n), np.nan, np.float32)
    with rasterio.Env(**NET), rasterio.open("/vsicurl/" + MRDEM) as d:
        k = next((k for k in reversed([1] + d.overviews(1)) if 111320 / n >= 30 * k * 1.5), 1)      # a smaller copy is enough for a coarse grid
        w, s, e, o = transform_bounds("EPSG:4326", d.crs, lo, la, lo + 1, la + 1, densify_pts=41)
        t = d.transform
        c0, c1 = max(0, int((w - t.c) / 30) - 4 * k), min(d.width, int((e - t.c) / 30) + 4 * k)
        r0, r1 = max(0, int((t.f - o) / 30) - 4 * k), min(d.height, int((t.f - s) / 30) + 4 * k)
        if c0 >= c1 or r0 >= r1:
            return z
        h, b = max(1, (r1 - r0) // k), max(1, (c1 - c0) // k)      # the whole window at once: far fewer trips to the server
        v = d.read(1, window=Window(c0, r0, c1 - c0, r1 - r0), out_shape=(h, b))
        at = d.window_transform(Window(c0, r0, c1 - c0, r1 - r0)) * rasterio.Affine.scale((c1 - c0) / b, (r1 - r0) / h)
        reproject(v, z, src_transform=at, src_crs=d.crs, src_nodata=d.nodata, dst_transform=from_bounds(lo, la, lo + 1, la + 1, n, n), dst_crs="EPSG:4326",
                  dst_nodata=np.nan, resampling=Resampling[how], num_threads=4, tolerance=.02)
    z[(z < -500) | (z > 9000)] = np.nan
    return z


def canada(t, f):
    """Write the tile of a Canadian area: MRDEM, and USGS where that ends. False where neither has anything."""
    import numpy as np, rasterio
    from rasterio.transform import from_bounds
    from rasterio.windows import Window
    la, lo = int(t[4:6]) - 1, -int(t[7:10])
    z = mrdem(la, lo, 3600)
    m = np.isnan(z)
    if m.any() and (u := fetch(t[3:])):
        with rasterio.open(u) as d:
            c, r = round((lo - d.transform.c) * 3600), round((d.transform.f - la - 1) * 3600)
            v = d.read(1, window=Window(c, r, 3600, 3600)).astype(np.float32)
        v[(v < -500) | (v > 9000)] = np.nan
        z[m] = v[m]
    if np.isnan(z).all():
        return False
    with rasterio.open(f, "w", driver="GTiff", width=3600, height=3600, count=1, dtype="float32", crs="EPSG:4326", nodata=-999999, tiled=True,
                       blockxsize=512, blockysize=512, compress="lzw", predictor=3, transform=from_bounds(lo, la, lo + 1, la + 1, 3600, 3600)) as o:
        o.write(np.where(np.isnan(z), -999999, z).astype(np.float32), 1)
    return True


def url(t):
    return (COP if t.startswith("Cop") else URL).format(t)


def tile(la, lo):
    """Name of the tile whose south-west corner is (la, lo)."""
    if la < SOUTH:
        return f"Copernicus_DSM_COG_10_{'S' if la < 0 else 'N'}{abs(la):02d}_00_{'W' if lo < 0 else 'E'}{abs(lo):03d}_00_DEM"
    return f"{'ca_' if CANADA else ''}n{la + 1:02d}w{-lo:03d}"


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
                if t.startswith("ca_"):
                    if not canada(t, f + ".part"):
                        open(f + ".none", "w").close()
                        return None
                    os.replace(f + ".part", f)
                    return f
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
    if t.startswith("ca_"):
        for _ in range(5):
            try:
                v = mrdem(int(t[4:6]) - 1, -int(t[7:10]), n, "average")
                break
            except rasterio.errors.RasterioError as ex:
                err = ex
        else:
            raise err
        if np.isnan(v).any() and int(t[4:6]) <= 50 and (u := overview(t[3:], n)) is not None:      # over the border
            v = np.where(np.isnan(v), u, v)
        return v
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

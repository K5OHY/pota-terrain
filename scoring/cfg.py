"""Folders. Scripts run inside the area's work folder; DEM tiles are shared between areas."""
import os
DEM = os.environ.get("POTA_DEM", "dem")
SITE = os.environ.get("POTA_SITE", "site")
CORES = int(os.environ.get("POTA_CORES", os.cpu_count() or 4))

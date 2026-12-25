#!/usr/bin/env bash
# Map data for one area: prep.sh rc  (reads areas/rc.json, works in run/rc; STEPS="parks roads" stops after the roads)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); area=$1
mkdir -p "$here/../run/$area/work/seg"; cd "$here/../run/$area"
cp "$here/../areas/$area.json" area.json
python - "$here"/../areas/*.names.json <<'PY'      # boundaries matched by hand, from every area
import json, sys
json.dump({k: v for f in sys.argv[1:] for k, v in json.load(open(f)).items()}, open("hand.json", "w"))
PY
export PYTHONPATH=$here
[ -f work/all_parks_ext.csv ] || curl -sSf --retry 4 -o work/all_parks_ext.csv https://pota.app/all_parks_ext.csv
python "$here/overture.py" theme=base/type=land_use id,subtype,class,names,geometry,sources work/lu.parquet
python "$here/overture.py" theme=base/type=infrastructure subtype,class,geometry,names work/infra.parquet barrier
python "$here/overture.py" theme=divisions/type=division_area subtype,class,names,region,geometry work/div.parquet
python "$here/overture_big.py" theme=transportation/type=segment class,names,road_surface,access_restrictions,geometry,subtype work/seg road
for s in ${STEPS:-parks roads gates reach}; do echo "== $s"; python "$here/$s.py"; done

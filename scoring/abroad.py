"""Boundaries for parks outside the US, where there is no PAD-US -> work/bounds.pkl. The area's file names each park's
shape in OpenStreetMap by hand: "parks": {"CL-0324": {"osm": "Parque Natural Las Hualtatas", "foot": true}}. foot: no cars inside."""
import csv, json, math, pickle
import pyarrow.parquet as pq, shapely
from shapely import wkb
from shapely.ops import unary_union

area = json.load(open("area.json"))
info = {r["reference"]: r for r in csv.DictReader(open("work/all_parks_ext.csv")) if r["reference"] in area["parks"]}
land = pq.read_table("work/lu.parquet", columns=["names", "geometry"]).to_pylist()
B = {}
for ref, park in area["parks"].items():
    name = park["osm"]
    g = unary_union([shapely.make_valid(wkb.loads(r["geometry"])) for r in land if r["names"] and r["names"]["primary"] == name])
    if g.is_empty:
        raise SystemExit(f"{ref}: no shape named {name}")
    p = info[ref]
    B[ref] = (p, g, "Overture/OSM", "", {"foot": park.get("foot", False)})
    print(ref, p["name"], round(g.area * 111.32 ** 2 * math.cos(math.radians(g.centroid.y)), 2), "km2,", g.geom_type,
          "pin inside" if g.contains(shapely.Point(float(p["longitude"]), float(p["latitude"]))) else "pin outside")
pickle.dump(B, open("work/bounds.pkl", "wb"))

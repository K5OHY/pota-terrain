"""Mapped gates from Overture's infrastructure layer -> work/gates.pkl"""
import pickle
import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq
from shapely import wkb
t = pq.read_table("work/infra.parquet", columns=["class", "geometry"])
t = t.filter(pc.is_in(t["class"], value_set=pa.array(["gate", "lift_gate", "swing_gate", "bollard", "barrier", "chain"])))
G = [g if g.geom_type == "Point" else g.centroid for g in (wkb.loads(b) for b in t["geometry"].to_pylist())]
pickle.dump(G, open("work/gates.pkl", "wb"))
print(len(G), "gates")

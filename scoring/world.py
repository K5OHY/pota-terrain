"""all-parks.json: [number, name, state or region] of every active POTA park in the world, for the search box.
Run from the repository's top folder now and then to pick up new parks."""
import csv, io, json, urllib.request

T = urllib.request.urlopen("https://pota.app/all_parks_ext.csv").read().decode("utf-8")
P = [[r["reference"], r["name"].strip(), r["locationDesc"].split(",")[0]] for r in csv.DictReader(io.StringIO(T)) if r["active"] == "1"]
json.dump(P, open("all-parks.json", "w"), ensure_ascii=False, separators=(",", ":"))
print(len(P))

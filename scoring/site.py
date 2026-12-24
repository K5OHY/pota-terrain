"""Put one area's results on the page: site.py AREA RESULTS_FOLDER  (run from the repository's top folder).
Copies the pictures and data, then rebuilds areas.json and pota-spots.csv from everything on the page."""
import csv, glob, gzip, json, math, os, shutil, struct, sys
from PIL import Image
import score

SPOTS = (("e", "Best for US"), ("d", "Best for DX"), ("b", "Best for both"),
         ("we", "Avoid for US"), ("wd", "Avoid for DX"), ("wb", "Avoid for both"))


def grid(la, lo):
    x, y = lo + 180, la + 90
    return "".join((chr(65 + int(x // 20)), chr(65 + int(y // 10)), str(int(x % 20 // 2)), str(int(y % 10))))


def entry(aid):
    """What the page needs to know about an area: name, map edges, middle grid square, main US heading."""
    a, parks = json.load(open(f"areas/{aid}.json")), json.load(open(f"{aid}.json"))
    if "state" in a:
        w, s, e, n = a["bbox"]
        la, lo, label, where = (s + n) / 2, (w + e) / 2, a["name"], a.get("in", a["name"])
    else:
        (la, lo), r = a["center"], a["miles"] / 69.05 * 1.045          # as in relief.py
        k = r / math.cos(math.radians(la))
        w, s, e, n, label, where = lo - k, la - r, lo + k, la + r, a["label"], f"the parks scored in {a['name']}" if "parks" in a else f"the {a['name']} area"
    heads = {}
    for t in score.targets(la, lo):
        if t[1] == "US":
            heads[round(t[2] / 10) * 10 % 360] = heads.get(round(t[2] / 10) * 10 % 360, 0) + t[4]
    im = Image.open(f"{aid}.jpg").size
    more = dict(abroad=True, places=[[n, y, x, 1e6] for n, y, x in a["towns"]]) if "parks" in a else {}
    return dict(**more, id=aid, label=label, where=where, state="state" in a, n=len(parks), grid=grid(la, lo),
                us=max(heads, key=heads.get), aspect=round(im[0] / im[1], 4), edges=[round(v, 4) for v in (w, e, s, n)])


def anywhere(aid):
    """Add the best ground in each whole park, from ground.py, to the area's data: "g": {"e", "d", "b": [lat, lon, dB]}."""
    parks = json.load(open(f"{aid}.json"))
    for p in parks:
        f = f"g/{aid}-{p['id']}.gz"
        p.pop("g", None)
        if p["src"] != "pin" and os.path.exists(f):
            b = gzip.open(f).read()
            head = json.loads(b[6:6 + struct.unpack("<H", b[4:6])[0]])
            p["g"] = {q: head[q][0] for q in "edb"}
    with open(f"{aid}.json", "w") as o:
        o.write("[\n" + ",\n".join(json.dumps(p, separators=(",", ":"), ensure_ascii=False) for p in parks) + "\n]\n")


def regions(aid, src):
    """Put region.py's results on the page: r/<area>-<region>.json with every park's spots, and q/<area>-<park>.gz with the colors."""
    os.makedirs("r", exist_ok=True)
    os.makedirs("q", exist_ok=True)
    parks = {os.path.basename(f)[:-5]: json.load(open(f)) for f in sorted(glob.glob(f"{src}/r/*.json"))}
    for v in parks.values():                               # the two searches score different places, so on a tiny trail "worst" can win
        for m in [m for r in v.values() for n, m in r.items() if n != "any"]:
            if m["w"][5] > m["b"][5]:
                m["b"], m["w"] = m["w"], m["b"]
    for k in score.REG:
        json.dump({p: v[k] for p, v in parks.items() if k in v}, open(f"r/{aid}-{k}.json", "w"), separators=(",", ":"), ensure_ascii=False)
    for f in glob.glob(f"{src}/q/*.gz"):
        shutil.copy(f, f"q/{aid}-{os.path.basename(f)}")


if __name__ == "__main__":
    if sys.argv[1:2] == ["regions"]:                       # site.py regions AREA FOLDER
        sys.exit(regions(*sys.argv[2:4]))
    for aid, src in zip(sys.argv[1::2], sys.argv[2::2]):
        for f in glob.glob(f"s/{aid}-*.jpg"):
            os.remove(f)
        os.makedirs("h", exist_ok=True)
        for f in [f"{aid}.json", f"{aid}.jpg", *(os.path.relpath(p, src) for p in glob.glob(f"{src}/s/*.jpg"))]:
            shutil.copy(f"{src}/{f}", f)
        for p in glob.glob(f"{src}/h/*.bin"):              # a park in two states has a picture, and so dots, for each
            shutil.copy(p, f"h/{aid}-{os.path.basename(p)}")
        os.makedirs("g", exist_ok=True)
        for p in glob.glob(f"{src}/g/*"):                  # colors for the whole park, from ground.py
            shutil.copy(p, f"g/{aid}-{os.path.basename(p)}")
    # areas marked "preview" go only to areas-preview.json, which preview.html reads
    have = [os.path.basename(f)[:-5] for f in glob.glob("areas/*.json") if not f.endswith(".names.json")]
    A = [entry(a) for a in have if os.path.exists(a + ".json")]
    for a in A:
        anywhere(a["id"])
    A.sort(key=lambda a: (a["state"], a["label"]))
    draft = {a for a in have if json.load(open(f"areas/{a}.json")).get("preview")}
    if draft:
        json.dump(A, open("areas-preview.json", "w"), indent=0, ensure_ascii=False)
        A = [a for a in A if a["id"] not in draft]
    json.dump(A, open("areas.json", "w"), indent=0, ensure_ascii=False)
    with open("pota-spots.csv", "w", newline="", encoding="utf-8-sig") as o:
        w = csv.writer(o)
        w.writerow(["Area", "Reference", "Park", "Boundary known", "Access", "Spot", "Latitude", "Longitude", "US dB", "DX dB",
                    "Location kind", "Road or trail", "Elevation ft"])
        for a in A:
            for p in json.load(open(a["id"] + ".json")):
                for m, v in p["m"].items():
                    for k, name in SPOTS:
                        s = v[k]
                        w.writerow([a["label"], p["id"], p["n"], "no" if p["src"] == "pin" else "yes", "car" if m == "drive" else "trail" if s["k"] != "no road or trail mapped" else "on foot",
                                    name, s["a"], s["o"], s["e"], s["d"], s["k"], s["r"] or "", s["z"]])
                for k, name in SPOTS[:2]:
                    if "g" in p:
                        la, lo, db = p["g"][k]
                        w.writerow([a["label"], p["id"], p["n"], "yes", "may not be reachable", name + ", anywhere in the park", la, lo,
                                    db if k == "e" else "", db if k == "d" else "", "terrain only, check access and safety", "", ""])
    print(len(A), "areas", sum(a["n"] for a in A), "parks")

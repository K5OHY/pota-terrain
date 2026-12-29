"""Put one area's results on the page: site.py AREA RESULTS_FOLDER  (run from the repository's top folder).
Copies the pictures and data, then rebuilds areas.json, us10.json, parks.json and pota-spots.csv from everything on the page."""
import csv, glob, gzip, json, math, os, re, shutil, struct, sys
from PIL import Image
import score

SPOTS = (("e", "Best for US"), ("d", "Best for DX"), ("b", "Best for both"),
         ("we", "Avoid for US"), ("wd", "Avoid for DX"), ("wb", "Avoid for both"))

ROUTE = re.compile(r"\bTrail$|Byway|Scenic Corridor")           # routes, not areas, so what is mapped is only a piece of them
NOT_US10 = {"US-3781",                                          # Breaks Interstate Park: only a sliver of it is mapped in Kentucky
            "US-4894"}                                          # Davis-White State Forest: got the White Mountain National Forest's boundary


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
    more = dict(abroad=True, places=[[n, y, x, 1e6] for n, y, x in a["towns"]]) if a.get("parks") or a.get("refs") else {}
    if a.get("refs") == "CA-":
        more["canada"] = True                                     # the page's own heights then come from Canada's map, as the scores do (dem.py)
    if os.path.exists(f"salt/{aid}.json"):
        more["salt"] = True                                       # the page then loads the notes about salt water, from salt.py
    return dict(**more, id=aid, label=label, where=where, state="state" in a, n=len(parks), grid=grid(la, lo),
                us=max(heads, key=heads.get), aspect=round(im[0] / im[1], 4), edges=[round(v, 4) for v in (w, e, s, n)])


def index():
    """parks.json: [number, name, areas it is listed in] for every park on the page, for the search box. The area whose middle is
    nearest the park's pin comes first, and opens when the park is picked.
    places.json: [number, latitude, longitude, area] for every park whose whole ground is colored (g/ and q/<area>-<park>.gz). HF Terrain
    Lab's desktop app shows them on its map and opens them (terrain_lab/ready.py there)."""
    L, at = {}, {}
    for a in json.load(open("areas.json")):
        for p in json.load(open(a["id"] + ".json")):
            w, e, s, n = a["edges"]
            far = max(abs(p["p"][1] - (w + e) / 2) / (e - w), abs(p["p"][0] - (s + n) / 2) / (n - s))
            L.setdefault(p["id"], [p["id"], p["n"], []])[2].append((far, a["id"]))
            if all(os.path.exists(f"{k}/{a['id']}-{p['id']}.gz") for k in "gq"):
                at.setdefault(p["id"], []).append((far, *p["p"], a["id"]))
    rows = [[i, n, " ".join(x[1] for x in sorted(ar))] for i, n, ar in sorted(L.values(), key=lambda v: (len(v[0]), v[0]))]
    json.dump(rows, open("parks.json", "w"), separators=(",", ":"), ensure_ascii=False)
    json.dump([[r[0], round(la, 4), round(lo, 4), a] for r in rows if r[0] in at for _, la, lo, a in [min(at[r[0]])]], open("places.json", "w"), separators=(",", ":"))


def us10():
    """us10.json, for the page's list of the ten best and ten worst parks in the country, for each target.
    Best is by the best car spot. Worst is by the best score anywhere in the park, so a park with one bad road isn't called bad.
    Rows: [area, park, name, dB, square km, kind of road, gate]. "all" is every state, "48" leaves out Alaska and Hawaii."""
    parks, targets = {}, ["e", "d", "b", *score.REG]
    for a in json.load(open("areas.json")):
        if a.get("abroad"):
            continue
        R = {k: json.load(open(f"r/{a['id']}-{k}.json")) for k in score.REG}
        for p in json.load(open(f"{a['id']}.json")):
            (w, s, e, n), (la, lo) = p["bb"], p["p"]
            # no boundary, a route, or a boundary that is somewhere else than POTA's own pin: not safe to put on a national list
            # (a huge BLM "site" from PAD-US has the boundary of its whole field office)
            office = "BLM" in p["n"] and p["src"] == "USGS PAD-US" and p["km2"] > 400
            if p["src"] == "pin" or office or p["id"] in NOT_US10 or ROUTE.search(p["n"]) or not (s <= la <= n and w <= lo <= e):
                continue
            row = {}
            for t in targets:
                car, top, typ = None, [], []
                if t in R:
                    v = R[t].get(p["id"], {})
                    for m in p["m"]:
                        if m in v:
                            x = v[m]["b"]
                            top.append(x[5])
                            typ.append(v[m]["t"])
                            if m == "drive":
                                car = dict(a=x[0], o=x[1], k=x[2], gt=x[8], v=x[5])
                    top += [v["any"][2]] if v.get("any") else []
                else:
                    db = lambda x: x["e"] if t == "e" else x["d"] if t == "d" else (x["e"] + x["d"]) / 2
                    for m, v in p["m"].items():
                        top.append(db(v[t]))
                        typ.append(dict(e=v["te"], d=v["td"], b=(v["te"] + v["td"]) / 2)[t])
                        if m == "drive":
                            car = dict(v[t], v=db(v[t]))
                    top += [p["g"][t][2]] if "g" in p else []
                # "by car" has to mean it here: a road inside the park with a way in, or a small site you park at
                if car and (car["gt"] == 2 or car["k"] in ("edge near road", "no road or trail mapped") or p["acc"] == "XA"):
                    car = None
                row[t] = car, round(max(top), 2) if top else None, max(typ, default=0)
            parks.setdefault(p["id"], []).append((a["id"], p, row))
    out = {}
    for t in targets:
        good, bad = [], []
        for copies in parks.values():                      # a park in several states counts once, by its best state
            cars = [(r[t][0]["v"], r[t][2], a, p, r[t][0]) for a, p, r in copies if r[t][0]]
            tops = [(r[t][1], r[t][2], a, p, None) for a, p, r in copies if r[t][1] is not None]
            good += [max(cars, key=lambda x: x[:2])] if cars else []
            bad += [max(tops, key=lambda x: x[:2])] if tops else []
        good.sort(key=lambda x: (-round(x[0], 2), -x[1], x[3]["id"]))
        bad.sort(key=lambda x: (x[0], x[1], x[3]["id"]))
        out[t] = {}
        for name, keep in ("all", lambda a: True), ("48", lambda a: a not in ("ak", "hi")):
            o = out[t][name] = {}
            for q, full in ("best", good), ("worst", bad):
                full, rows, at = [x for x in full if keep(x[2])], [], set()
                for v, _, a, p, c in full:
                    spot = c and (round(c["a"], 4), round(c["o"], 4))
                    if spot and spot in at:                # two parks on the same ground, such as Diamond Head's two listings
                        continue
                    at.add(spot)
                    rows.append([a, p["id"], p["n"], round(v, 2), p["km2"], c["k"] if c else "", c["gt"] if c else 0])
                    if len(rows) == 10:
                        break
                o[q] = rows
                o[q + "Tie"] = sum(abs(x[0] - full[0][0]) <= 1.001 for x in full)
    json.dump(dict(n=len(parks), t=out), open("us10.json", "w"), separators=(",", ":"), ensure_ascii=False)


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


def road_near(f):
    """Whether a park's close-up (l/<area>-<park>.gz, from lines.py) shows any road a car can use."""
    b = gzip.open(f).read()
    p = 2 + int.from_bytes(b[:2], "little")
    for _ in range(json.loads(b[2:p])["n"]):
        steps, seen = None, 0                    # a line is a varint 4 x points + kind, then two varints a point
        while steps is None or seen < steps:
            v = shift = 0
            while True:
                c = b[p]
                p += 1
                v |= (c & 127) << shift
                shift += 7
                if c < 128:
                    break
            if steps is None:
                if v & 3 == 1:
                    return True
                steps = 2 * (v >> 2)
            else:
                seen += 1
    return False


def cut_off(aid):
    """Small sites count as "by car" anywhere on the grounds. Where the close-up shows no road at all, the site is an island or
    far from any road, so mark its spots as having no link to a public road (gate 2) and the page leaves it out of the ranking."""
    parks, R = json.load(open(f"{aid}.json")), {k: json.load(open(f"r/{aid}-{k}.json")) for k in score.REG if os.path.exists(f"r/{aid}-{k}.json")}
    hit = 0
    for p in parks:
        car, f = p["m"].get("drive"), f"l/{aid}-{p['id']}.gz"
        if p["src"] == "pin" or not car or car["e"]["k"] != "grounds" or not os.path.exists(f) or road_near(f):
            continue
        hit += 1
        for s in car.values():
            if isinstance(s, dict) and s.get("k") == "grounds":
                s["gt"] = 2
        for r in R.values():
            for x in (r.get(p["id"], {}).get("drive") or {}).values():
                if isinstance(x, list) and len(x) > 8 and x[2] == "grounds":
                    x[8] = 2
    if hit:
        with open(f"{aid}.json", "w") as o:
            o.write("[\n" + ",\n".join(json.dumps(p, separators=(",", ":"), ensure_ascii=False) for p in parks) + "\n]\n")
        for k, r in R.items():
            json.dump(r, open(f"r/{aid}-{k}.json", "w"), separators=(",", ":"), ensure_ascii=False)
    return hit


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
        os.makedirs("h", exist_ok=True)
        for f in [f"{aid}.json", f"{aid}.jpg"]:            # park pictures are drawn in the browser, from l/ (lines.py)
            shutil.copy(f"{src}/{f}", f)
        for p in glob.glob(f"{src}/h/*.bin"):              # a park in two states has a picture, and so dots, for each
            shutil.copy(p, f"h/{aid}-{os.path.basename(p)}")
        os.makedirs("g", exist_ok=True)
        for p in glob.glob(f"{src}/g/*.gz"):                # colors for the whole park, from ground.py
            shutil.copy(p, f"g/{aid}-{os.path.basename(p)}")
    # areas marked "preview" go only to areas-preview.json, which preview.html reads
    have = [os.path.basename(f)[:-5] for f in glob.glob("areas/*.json") if not f.endswith(".names.json")]
    A = [entry(a) for a in have if os.path.exists(a + ".json")]
    for a in A:
        anywhere(a["id"])
        cut_off(a["id"])
    A.sort(key=lambda a: (a["state"], a["label"]))
    draft = {a for a in have if json.load(open(f"areas/{a}.json")).get("preview")}
    if draft:
        json.dump(A, open("areas-preview.json", "w"), indent=0, ensure_ascii=False)
        A = [a for a in A if a["id"] not in draft]
    json.dump(A, open("areas.json", "w"), indent=0, ensure_ascii=False)
    us10()
    index()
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

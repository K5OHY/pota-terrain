"""List the parks in a folder of ground.py results that the current version of the search made: current.py FOLDER"""
import glob, gzip, json, os, re, sys

VERSION = int(re.search(r"^VERSION = (\d+)", open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ground.py")).read(), re.M)[1])
for f in glob.glob(sys.argv[1] + "/*.gz"):
    b = gzip.open(f).read()
    if json.loads(b[6:6 + int.from_bytes(b[4:6], "little")]).get("v", 1) >= VERSION:
        print(os.path.basename(f)[:-3])

# POTA Terrain

Where to set up in a Parks on the Air park, and where not to, judged by how the ground helps or blocks a 20 m signal.

**Open the maps: https://k5ohy.github.io/pota-terrain/**

The search box finds any POTA park in the world. Parks without scores yet open on a map (`park.html`), where you tap a spot and open it in HF Terrain Lab. `python scoring/world.py` refreshes that list of parks.

It covers all 50 states, Washington, DC, and all of Canada. Click a park's picture for a 3D view with the whole park colored by score. **3D print** there downloads the park as an STL file for a 3D printer, as a square block (`stl.js`, the same file as in HF Terrain Lab). **Puzzle** cuts it into jigsaw pieces or stacking layers first (`puzzle.js`, `puzzle-cut.js` and `puzzle-worker.js`, also the same files there, with [Manifold](https://github.com/elalish/manifold), Apache-2.0, in `vendor/manifold`). **Trails and camps** adds hiking trails, camping areas, peaks and water from OpenStreetMap (`trails.js`, also the same file in both).

Long trails, such as the Old Spanish Trail, have [their own map](https://k5ohy.github.io/pota-terrain/trail.html) with the best spots in each state.

Every park has its best spot by car, on a trail and anywhere in the park, and the spot to avoid, for the US population and for long-haul DX, either all six DX regions averaged or just one, such as Europe or Japan. All the spots are also in [pota-spots.csv](pota-spots.csv).

## How it works

- Scores are dB compared with the same antenna over flat ground: a dipole at 30 ft on 20 m, broadside to each target.
- Terrain comes from USGS 3DEP elevation data, or Canada's MRDEM-30 for Canadian parks, and is run through [OpenHFTA](https://github.com/RioDXGroup/openhfta), the engine behind [HF Terrain Lab](https://hfta-lab.web.app/).
- US population is 54 metro areas, each weighted by its population and by how often 20 m is open at that distance. Long-haul DX is the average of six regions.
- −12 dB is the lowest score given and means a hill blocks the path.
- These are terrain calculations, not signal reports. Noise, trees, conditions and power aren't included. Compare parks within an area, not between areas.

Check that a spot is open, legal and safe before you go.

The page also lists the 10 best and 10 worst parks in the country for each target ([us10.json](us10.json), made by `scoring/site.py`).

For the full method, timings and open questions, see [HOW-IT-WORKS.md](HOW-IT-WORKS.md).

## Data credits

Park list from [POTA](https://pota.app). Boundaries and roads from [Overture Maps](https://overturemaps.org), including data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) under the [ODbL](https://opendatacommons.org/licenses/odbl/). More boundaries from USGS PAD-US 4.1 and the [Canadian Protected and Conserved Areas Database](https://www.canada.ca/en/environment-climate-change/services/national-wildlife-areas/protected-conserved-areas-database.html), Environment and Climate Change Canada, under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada). Elevation from USGS 3DEP and, for Canada, Natural Resources Canada's MRDEM-30 (contains information licensed under the Open Government Licence – Canada). Topo and satellite backgrounds from USGS The National Map. Town names from [GeoNames](https://www.geonames.org/) ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). State borders from the US Census Bureau through [us-atlas](https://github.com/topojson/us-atlas). The map uses [Leaflet](https://leafletjs.com). This is an independent project, not affiliated with POTA. World map shapes from [Natural Earth](https://www.naturalearthdata.com) (public domain).

The page code is under the [MIT license](LICENSE). Data from the sources above keeps its own license.

# How the POTA Terrain works, and what we want to speed up

Written for an outside reviewer (human or AI). December 22, 2026.

## The idea

For every Parks on the Air (POTA) park in an area, find the spot where the ground helps a 20 m signal most, and the spot to avoid. Do it separately for the US population and for long-haul DX.

- Live page: https://k5ohy.github.io/pota-terrain/
- Repository: https://github.com/K5OHY/pota-terrain
- All spots as a table: https://raw.githubusercontent.com/K5OHY/pota-terrain/main/pota-spots.csv
- Scoring math: https://raw.githubusercontent.com/K5OHY/pota-terrain/main/scoring/score.py
- Spot search: https://raw.githubusercontent.com/K5OHY/pota-terrain/main/scoring/search.py
- The terrain engine we call: https://github.com/RioDXGroup/openhfta
- The parent app, HF Terrain Lab: https://hfta-lab.web.app/ (its repository is private; nothing from it is needed here)

## Status

| Area | Parks scored | On GitHub, start to finish |
| --- | --- | --- |
| Black Hills, 200 miles around Rapid City | 159 | 7½ minutes |
| Texas | 218 | 10½ minutes |
| 150 miles around Walla Walla | 303 | 19 minutes |

That averages 43 core-seconds a park, down from 66. These were the first three areas. All 50 states and Washington, DC are now scored, so the two town areas were folded into their states.

## What changed after the first review

- **Target.** "Eastern US" became "US population": 54 metro areas across the country, weighted by population and by how often VOACAP says 20 m is open at that distance. This also replaced the one-hop arrival angles, which made Washington State look far better than it should.
- **Arrival angles.** Two mistakes in the VOACAP table were fixed. Each band had its neighbor's angles, and the sunspot number was read as a hundredth of its value.
- **Search.** Headings are run in order of weight, and a spot is dropped once it can't win. Against the slow search at three parks, best spots were within 0.3 dB with 23% to 39% fewer engine runs.
- **Computers.** GitHub Actions scores each area on eight machines. Everything needed is in `scoring/`.
- **Access.** Roads marked private are never offered, even on foot.

## Steps

1. **Parks.** Active parks in the area from POTA's public CSV.
2. **Boundaries.** Matched by name and distance to Overture Maps (which includes OpenStreetMap) and USGS PAD-US 4.1. Parks with no match get a 250 m circle around their pin and are listed but not ranked. (`parks.py`)
3. **Roads and trails.** Overture segments inside each boundary. Highways and private roads are left out. A "car" road must connect to the public network; mapped gates are flagged. (`roads.py`, `reach.py`)
4. **Candidate spots.** A point every 45 m along roads and 60 m along trails, at most 9,000 of each per park.
5. **Fast screening.** An approximate formula scores every candidate on every heading, using local slope, reflection height and the horizon. (`proxy` in `score.py`)
6. **Full engine.** OpenHFTA runs on the best 20 and worst 14 candidates for each target, 14 random spots, then neighbours of the leaders. Each run is one terrain profile (148 points, 30 m apart, 4.4 km) on one heading. (`search.py`)
7. **Final score.** The finalists are re-run at four points 20 m away. The score is the mean after dropping the highest and lowest. (`search.py`)
8. **Page.** One JSON file per area. Browsers draw the park pictures from the outlines, roads and trails in `l/`. (`export.py`, `relief.py`, `lines.py`)

### Scoring

- Dipole at 30 ft, 14.2 MHz, broadside to each target. Score = dB compared with the same antenna over flat ground, weighted by arrival angle.
- **US population:** 54 metro areas weighted by population and VOACAP open time, with VOACAP arrival angles for each distance.
- **Long-haul DX:** mean of Europe, Japan, South America, southern Africa, Oceania and South Asia, with arrival angles from a VOACAP-based table.
- Headings are rounded to 10°. Each direction is floored at −12 dB.

## Where the time goes

(Measured on the first version.) Three parks timed side by side, each on its own core:

| Park | Total | Engine | Fast screening | Engine runs |
| --- | --- | --- | --- | --- |
| Davis Mountains State Park (US-3003) | 162 s | 157 s | 4 s | 3,030 |
| Franklin Mountains (US-3012) | 193 s | 174 s | 18 s | 2,750 |
| Umatilla National Forest (US-4385) | 285 s | 191 s | 79 s | 3,990 |

One engine run takes about 50 to 60 ms. **The engine is 67% to 97% of the time.** Downloading map data takes minutes per area and is not the bottleneck.

### Constraints on the engine

- Fortran, x86-64 only: it relies on x87 floating point to match the original HFTA.
- It keeps state in COMMON blocks, so it is not thread-safe. We use one process per core.
- The stock build is `-O0` with run-time checks. We tried `-O1` and `-O2`: no speedup, and some angles changed by up to 10 dB, so we kept the stock build.
- It returns 140 angles (0.25° to 35°). Our score uses only every fourth one.

## What we checked

- At four Texas parks, the search found a spot at least as good as running the full engine on an even sample of the road candidates.
- Compared with HF Terrain Lab using a different elevation dataset, single headings differ by 0.4 to 2.8 dB in Texas and 0.2 to 1.8 dB at three Washington spots.
- The engine itself matched the original HFTA within 0.1 dB (0.2 dB in deep nulls) over 1,508 cases.
- **Not checked yet:** any comparison with on-air reports, and any park by someone who knows it.

## Salt water and verticals

Along the Gulf and East Coasts, from Texas to Maine, parks close to salt water also say where a vertical would gain from it and in which directions. This is separate from the scores, which are for a dipole. `scoring/salt.py` works it out ahead of time for the best spots, and `salt.js` does the same sums in the browser when you click a spot in the 3D view.

- The ground is flat, average soil up to the shore and sea water beyond it, followed step by step out to about 2 miles in 36 directions. Spots more than 30 ft above sea level get no numbers, because flat ground doesn't describe a bluff.
- The vertical is a quarter wave with its base at 4 ft and two radials. The dipole is flat at 30 ft and broadside to the target. Both use the arrival angles behind the scores.
- Water comes from Overture Maps. Rivers, lakes and the fresher ends of estuaries are left out by hand (`FRESH`), and wide, brackish river mouths are added (`MOUTHS`). Water at 5 parts per thousand of salt does nearly as much as the sea. Salinity moves with rain and season, so treat estuaries as less certain.
- Against a full two-way solution in eight cases, it was within 0.1 dB, except 0.8 dB too high at the edge of a narrow strip of water. It hasn't been checked on the air.

### The plots in "Why not verticals?"

They compare a 20 m dipole at 30 ft with a quarter-wave vertical, base at 4 ft, over flat ground of one kind: poor soil (relative permittivity 5, 0.001 S/m), good soil (20, 0.03) and salt water (81, 5). They use plane-wave (Fresnel) reflection only, with no radial or near-field loss. At 5 degrees the dipole changes by 0.2 dB, and the vertical by 5.6 dB from poor to good soil and 13.7 dB from poor soil to salt water.

## Questions for a reviewer

1. Is −12 dB a sensible floor for a blocked direction?
2. How would you check the ranking against RBN, WSPR or POTA spot data without distance, power and antennas swamping the terrain effect?
3. What did we miss?

## Run it yourself

Add `areas/<id>.json` and push a branch named `score/<id>`. The results land on a branch named `results/<id>`, and `scoring/site.py` puts them on the page. `areas/*.names.json` holds boundary matches that were set by hand.

## Colors for the whole park (3D view)

`scoring/ground.py` puts a grid of points over the whole park, roads or not, and scores each with the quick formula. Open water is left out. The 40 leading places, well apart, then race on the engine, followed by the ground around the winners, which gives "Best anywhere in the park". "Worst anywhere" is found the same way from 9 places. If a road or trail spot scores better, that one takes the label. The best spot anywhere is chosen for its terrain alone, so there may be no safe or legal way to reach it, and the page says so. In very large parks the grid points are far apart, so a better spot can sit between them.

Roads and trails take the colors of the ground they cross. At 225 random road spots in 75 US parks, those were within 0.2 to 1 dB of the engine on average, and 1.5 dB in the very largest parks, where the grid points are over 250 m apart. The quick formula was off by 0.8 to 1.6 dB.

**Fast mode** is for slower computers: a flat park picture on the front page in place of the turning 3D map, and the phones' lighter 3D view. The scores are the same. It starts by itself when the browser draws 3D without a graphics chip, on fewer than 4 processor cores, or when the turning map stays under about 18 pictures a second for two stretches of 40. The checkbox at the top of the page (windows 1000 px and wider) overrides that, and the browser remembers it.

"Sharper colors up close" in the 3D view sharpens the colors of the part you are looking at. It starts switched on for computers and off for phones and older machines (under 4 processor cores or 4 GB of memory), and each browser remembers the choice. In a big park the stored points are far apart, so once the view stands still, `sharp.js` scores new ones in the visitor's browser: a single point on the engine every 200, 400 or 800 ft, whichever fits in about a minute of work, in the background (`sharp-worker.js`). Against 40 to 80 random clicks toward one region, the share more than 3 dB off fell from 38% to 6% in Franklin Mountains, 53% to 3% in the Great Smoky Mountains and 62% to 8% in the Grand Canyon.

Clicking the ground, or a labeled spot, in the 3D view opens a card with the score toward every region. It runs the engine itself at that exact point, in the browser, with the same five-point average as the labeled spots (`quick.js`, with tables from `scoring/tables.py`). The engine there is `scoring/fast/hfta.c`, a port of the OpenHFTA core to C that `scoring/fast/build.sh` compiles for browsers. On 1,920 spots from 80 map tiles around the country the port was within 0.3 dB of the original nine times out of ten. Checked again on December 27 at 883 labeled US spots, the click was within 0.35 dB of the label nine times out of ten, and never more than 1.5 dB away. A labeled spot is the best of many, so clicks beside it usually read a little lower.

The quick formula reads close to average nearly everywhere: good ground looks too poor and poor ground too good. So it only picks which places to try. `scoring/colors.py` then colors every park again with the C port of the engine, run at each grid point toward every target, and follows up the best points. It also tries every mapped road and trail spot (up to 9,000 in the largest parks) toward each DX region. Labels only move when the original engine confirms a better spot. In 22 areas checked this way, the best single-region spots gained 0.1 to 0.3 dB on average and up to 5.7 dB.

In very large parks the grid points are over 100 m apart, and the ground between them can score quite differently: 12% to 22% of random clicks there were more than 3 dB from the color. The page says so on those parks.

Until December 28, 2026, the colors, "Best anywhere" and single-region spots in Canada came from the USGS files instead of Canada's own map, and a quarter of the single-region labels were off by more than 1.5 dB. All were done again, and 860 new labels checked.

To make them: push `main` to `ground/<area>` once `results/<area>` exists. The colors land on `shade/<area>`.

## One DX region at a time

The long-haul score averages six regions, but the side of a hill that helps toward Europe can hurt toward Japan. `scoring/region.py` repeats the search for each region alone: every mapped spot gets the quick formula, the leaders race on the engine, and the winner gets the same five-point average as the main scores. The best spot the full search had already tried for that region is always one of the candidates. One region is one heading, so its quick estimates are rougher: half are within 0.7 dB of the full score and nine in ten within 2.5 dB. The labeled spots have the full score.

To make them: push `main` to `region/<area>` once `results/<area>` exists. They land on `regions/<area>`, and `python scoring/site.py regions <area> <folder>` puts them on the page as `r/<area>-<region>.json` (spots) and `q/<area>-<park>.gz` (colors).

For the engine colors, push `main` to `colors/<area>` after both of those exist. The new colors and spots go back onto `shade/<area>` and `regions/<area>`.

## Long trails

The big national trails have no boundary, so `scoring/trail.py` follows the route itself, with a point every 100 m, and `trail.html` shows it. A point counts "by car" when a public road runs within 25 m of the route, bridges and tunnels left out, and "on foot" when the route there is on land the public owns outright (PAD-US). State trust land, tribal land, bases, closed land and water don't count, nor do tracks closed to cars. Everywhere else the line is gray. The C port of the engine scores every point, and each state's leaders go through the original engine, as in the parks.

The weak spot is the line itself. Historic trails were mostly drawn from 1:100,000 scale maps, and POTA wants you within 100 feet of the trail. On the Old Spanish Trail, only 9 of the Park Service's 54 marked sites are within 100 feet of its own line. So the page says to look for trail signs. `scoring/trails.json` lists the trails and where each route comes from.

## Parks with the same name

Some states have several unrelated parks of one name, such as New York's two Beaver Creek state forests. Only the pieces around the park's own pin are used: starting from the pin, pieces are joined while the next one is within 10 km. National parks, forests and refuges, trails and rivers keep all their pieces. After a boundary change, push `main` to `fix/<area>` to score only the parks it touched.

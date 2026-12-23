# How the POTA terrain ranking works, and what we want to speed up

Written for an outside reviewer (human or AI). December 22, 2026.

## The idea

For every Parks on the Air (POTA) park in an area, find the spot where the ground helps a 20 m signal most, and the spot to avoid. Do it separately for the eastern US and for long-haul DX.

- Live page: https://k5ohy.github.io/pota-terrain/
- Repository: https://github.com/K5OHY/pota-terrain
- All spots as a table: https://raw.githubusercontent.com/K5OHY/pota-terrain/main/pota-spots.csv
- Scoring math: https://raw.githubusercontent.com/K5OHY/pota-terrain/main/scripts/score.py
- Spot search: https://raw.githubusercontent.com/K5OHY/pota-terrain/main/scripts/run.py
- The terrain engine we call: https://github.com/RioDXGroup/openhfta
- The parent app, HFTA Terrain Lab: https://hfta-terrain-lab.onrender.com/ (its repository is private; we use its engine wrapper and its table of arrival angles)

## Status

| Area | Parks scored | Processor time |
| --- | --- | --- |
| Texas | 218 | 2.6 core-hours |
| Black Hills, 200 miles around Rapid City | 159 | 2.1 core-hours |
| 150 miles around Walla Walla | 303 | 7.9 core-hours |

That averages about 66 core-seconds a park on a 4-core cloud machine. POTA lists 13,086 active US parks, so the whole country is about 240 core-hours, or roughly 60 hours on this machine. That is a straight-line estimate; steep areas run slower.

## Steps

1. **Parks.** Active parks in the area from POTA's public CSV.
2. **Boundaries.** Matched by name and distance to Overture Maps (which includes OpenStreetMap) and USGS PAD-US 4.1. Parks with no match get a 250 m circle around their pin and are listed but not ranked. (`match2.py`)
3. **Roads and trails.** Overture segments inside each boundary. Highways and private roads are left out. A "car" road must connect to the public network; mapped gates are flagged. (`roads.py`, `reach.py`)
4. **Candidate spots.** A point every 45 m along roads and 60 m along trails, at most 9,000 of each per park.
5. **Fast screening.** An approximate formula scores every candidate on every heading, using local slope, reflection height and the horizon. (`proxy` in `score.py`)
6. **Full engine.** OpenHFTA runs on the best 20 and worst 14 candidates for each target, 14 random spots, then neighbours of the leaders. Each run is one terrain profile (148 points, 30 m apart, 4.4 km) on one heading. (`run.py`)
7. **Final score.** The finalists are re-run at four points 20 m away. The score is the mean after dropping the highest and lowest. (`final.py`)
8. **Page.** One JSON file and a set of relief pictures per area. (`export.py`, `sheets.py`, `relief_circle.py`)

### Scoring

- Dipole at 30 ft, 14.2 MHz, broadside to each target. Score = dB compared with the same antenna over flat ground, weighted by arrival angle.
- **Eastern US:** 28 metro areas weighted by population, with one-hop F2 arrival angles.
- **Long-haul DX:** mean of Europe, Japan, South America, southern Africa, Oceania and South Asia, with arrival angles from a VOACAP-based table.
- Headings are rounded to 10°. Each direction is floored at −12 dB.

## Where the time goes

Three parks timed one by one, on roughly 3,000 to 4,000 engine runs each:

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
- Compared with HFTA Terrain Lab using a different elevation dataset, single headings differ by 0.4 to 2.8 dB in Texas and 0.2 to 1.8 dB at three Washington spots.
- The engine itself matched the original HFTA within 0.1 dB (0.2 dB in deep nulls) over 1,508 cases.
- **Not checked yet:** any comparison with on-air reports, and any park by someone who knows it.

## Ideas to go faster

None of these has been built or timed yet.

1. **More computers.** Parks are independent, so the work splits cleanly. 80 cores would do the country in about 3 hours plus setup.
2. **Fewer headings per spot.** A candidate for the eastern US doesn't need its DX headings until it is a finalist, and the reverse.
3. **Stop early.** Drop a candidate once two or three main headings show it can't win.
4. **Fewer finalists.** Up to 21 per access type get four extra points each. Fewer may give the same answer.
5. **A better screening formula.** Fit it, or a small machine-learning model, to engine results so fewer full runs are needed.
6. **A faster engine.** For example, compute only the angles we use, or rewrite it and test it against the stock core.

## Questions for a reviewer

1. Which of the ideas above gives the most speed for the least risk of picking the wrong spot? Is there a better one?
2. Looking at `run.py`, where are engine runs being wasted? How would you prove that a shortcut keeps the same best and worst spots?
3. Is it sound to use one-hop F2 arrival angles for the eastern US from Washington State, where some paths approach or exceed a single hop?
4. "Eastern US" suits parks in the West and Texas. What target should parks in the East be ranked against?
5. Is −12 dB a sensible floor for a blocked direction?
6. How would you check the ranking against RBN, WSPR or POTA spot data without distance, power and antennas swamping the terrain effect?
7. What did we miss?

## Notes on the scripts

They are the working scripts, not a polished package. Paths are fixed to our machine, and they need the private repository's engine wrapper and arrival-angle table, so they won't run as they are. `reach.py` reads a list of mapped gates (`gates.pkl`) that was pulled from Overture's infrastructure layer by hand.

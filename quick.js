// The score at one exact spot, worked out in the browser with the terrain engine itself (scoring/fast) and elevations
// from USGS, as in the park scores (usgs.js). The public AWS terrain tiles stand in outside the US or when USGS doesn't answer.
import {elevations} from './usgs.js?v=3';

const TILES = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium';
const STEP = 30, N = 148, FT = 3.28084, BLOCK = 12, R = 6371008.8, RAD = Math.PI / 180;
const tiles = new Map(); let table = null;

/** Position in a sorted list as [index, fraction], held at the ends. */
function between(v, x) {
  if (v <= x[0]) return [0, 0];
  for (let i = 1; i < x.length; i++) if (v <= x[i]) return [i - 1, (v - x[i - 1]) / (x[i] - x[i - 1])];
  return [x.length - 2, 1];
}
const lerp = (v, x, y) => { const [i, f] = between(v, x); return y[i] * (1 - f) + y[i + 1] * f; };

const bearing = (a, b, c, d) => {
  const p = a * RAD, q = c * RAD, l = (d - b) * RAD;
  return (Math.atan2(Math.sin(l) * Math.cos(q), Math.cos(p) * Math.sin(q) - Math.sin(p) * Math.cos(q) * Math.cos(l)) / RAD + 360) % 360;
};
const km = (a, b, c, d) => {
  const x = Math.sin((c - a) * RAD / 2) ** 2 + Math.cos(a * RAD) * Math.cos(c * RAD) * Math.sin((d - b) * RAD / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(x));
};
const heading = b => Math.round(b / 10) * 10 % 360;
const sum = a => a.reduce((x, y) => x + y, 0);

/** Arrival angles for one overseas region: the four 10 degree squares around the spot, or the nearest one with data. */
function overseas(lat, lon, r) {                // r: a column of table.dx, or -1 for the US seen from far south of it
  const {cells, dx} = lat >= 60 && lon > -141 ? table.north : table;      // Canada's three territories, as in scoring/score.py
  const of = i => r < 0 ? table.far[i] : dx[i][r];
  const a0 = Math.floor(lat / 10) * 10, o0 = Math.floor(lon / 10) * 10, t = new Array(40).fill(0); let w = 0;
  cells.forEach(([a, o], i) => {
    const q = (1 - Math.abs(lat - a) / 10) * (1 - Math.abs(lon - o) / 10), v = of(i);
    if ((a === a0 || a === a0 + 10) && (o === o0 || o === o0 + 10) && q > 0 && sum(v) > 0) { v.forEach((x, k) => t[k] += q * x); w += q; }
  });
  if (!w) {
    const near = cells.map(([a, o], i) => [km(lat, lon, a, o), i]).filter(([, i]) => sum(of(i)) > 0).sort((x, y) => x[0] - y[0])[0][1];
    of(near).forEach((x, k) => t[k] = x);
  }
  const all = sum(t); return t.map(x => x / all * 100);
}

/** Where the signal should go from here: {heading: [[target 'e' or 'd', arrival angles, weight]]}. */
function targets(lat, lon) {
  const out = {}, cities = {}, far = lat < table.south && overseas(lat, lon, -1); let total = 0;
  for (const [la, lo, people] of table.metros) {
    const d = km(lat, lon, la, lo); if (d < table.km[0]) continue;
    const [i, f] = between(d, table.km), a = far || table.us[i].map((v, k) => v * (1 - f) + table.us[i + 1][k] * f), low = sum(a.slice(0, 34)) / 100;
    const w = people * lerp(d, table.km, table.open) * low; if (!(w > 0) || low < .5) continue;
    (cities[heading(bearing(lat, lon, la, lo))] ??= []).push(['e', a, w]); total += w;
  }
  for (const [h, l] of Object.entries(cities)) if (sum(l.map(c => c[2])) >= .02 * total) out[h] = l;
  table.centers.forEach(([la, lo], r) => (out[heading(bearing(lat, lon, la, lo))] ??= []).push(['d', overseas(lat, lon, r), 1, table.names[r]]));
  return out;
}

const tile = (z, x, y) => {
  const key = `${z}/${x}/${y}`;
  if (!tiles.has(key)) {
    if (tiles.size > 150) tiles.clear();
    tiles.set(key, new Promise((ok, no) => {
      const i = new Image(); i.crossOrigin = 'anonymous'; i.onerror = () => { tiles.delete(key); no(new Error(key)); };
      i.onload = () => {
        const c = document.createElement('canvas'); c.width = c.height = 256; const g = c.getContext('2d', {willReadFrequently: true}); g.drawImage(i, 0, 0);
        const d = g.getImageData(0, 0, 256, 256).data, h = new Float32Array(65536); for (let k = 0; k < 65536; k++) h[k] = d[4 * k] * 256 + d[4 * k + 1] + d[4 * k + 2] / 256 - 32768; ok(h);
      };
      i.src = `${TILES}/${key}.png`;
    }));
  }
  return tiles.get(key);
};

/** Elevation in meters at [lat, lon] points, all within a few miles of each other. */
async function heights(points, z) {
  const n = 2 ** z, below = points[0][0] > 32 && points[0][0] < 38 && points[0][1] > -119 && points[0][1] < -114;      // as in view3d.js
  const at = points.map(([la, lo]) => [(lo + 180) / 360 * n * 256 - .5, (1 - Math.asinh(Math.tan(la * RAD)) / Math.PI) / 2 * n * 256 - .5]);
  const need = new Map();
  for (const [x, y] of at) for (const [i, j] of [[0, 0], [1, 0], [0, 1], [1, 1]]) { const a = Math.floor((Math.floor(x) + i) / 256), b = Math.floor((Math.floor(y) + j) / 256); need.set(a + ',' + b, [a, b]); }
  const got = new Map(await Promise.all([...need].map(async ([k, [a, b]]) => [k, await tile(z, (a % n + n) % n, b)])));
  const px = (x, y) => got.get(Math.floor(x / 256) + ',' + Math.floor(y / 256))[(y - Math.floor(y / 256) * 256) * 256 + x - Math.floor(x / 256) * 256];
  return at.map(([x, y]) => {
    const a = Math.floor(x), b = Math.floor(y), u = x - a, v = y - b;
    const h = (px(a, b) * (1 - u) + px(a + 1, b) * u) * (1 - v) + (px(a, b + 1) * (1 - u) + px(a + 1, b + 1) * u) * v;
    return below ? h : Math.max(0, h);
  });
}

/** The terrain engine (scoring/fast/hfta.c): power at 1 to 34 degrees over a profile of N heights in meters, STEP apart. */
let engine = null;
const load = () => engine ??= fetch('lib/hfta.wasm?v=2').then(r => { if (!r.ok) throw new Error('engine'); return r.arrayBuffer(); }).then(b => WebAssembly.instantiate(b)).then(({instance: {exports: e}}) => {
  const put = new Float64Array(e.memory.buffer, e.input(), N), got = new Float64Array(e.memory.buffer, e.output(), 140);
  return z => { for (let i = 0; i < N; i++) put[i] = z[i] * FT; e.run(N, STEP * FT, 30, 14.2, 13, .005); return Array.from({length: 34}, (_, k) => got[4 * k + 3]); };
}).catch(e => { engine = null; throw e; });

/** Mean of five values without the highest and lowest, as in scoring/search.py. */
const steady = v => (sum(v) - Math.min(...v) - Math.max(...v)) / (v.length - 2);

/** What sharp-worker.js scores many points with: the engine, and where the signal should go from a spot. */
export async function kit() {
  const [run] = await Promise.all([load(), table ??= await fetch('lib/quick.json').then(r => r.json())]); return {run, targets, N, STEP, BLOCK};
}

/** [[target 'e' or a region, heading, arrival angles, weight]] for a spot, as targets() has them (for salt.js). */
export async function aimed(lat, lon) {
  table ??= await fetch('lib/quick.json').then(r => r.json());
  return Object.entries(targets(lat, lon)).flatMap(([h, l]) => l.map(([q, a, w, name]) => [name ?? q, +h, a, w]));
}

/** {e, d, r: {EU, JA, ...}}: US and DX scores in dB over flat ground at this spot, and each DX region alone. Like the
 * labeled spots, it averages the point and four others 20 m away. */
export async function quick(lat, lon) {
  const [run] = await Promise.all([load(), table ??= await fetch('lib/quick.json').then(r => r.json())]);
  const T = targets(lat, lon), H = Object.keys(T), dy = 20 / 111320, dx = dy / Math.cos(lat * RAD), pts = [];
  const five = [[0, 0], [1, 0], [-1, 0], [0, 1], [0, -1]].map(([a, b]) => [lat + a * dy, lon + b * dx]);
  for (const h of H) for (const [y, x] of five) for (let i = 0; i < N; i++) {
    const la = y * RAD, d = i * STEP / R, b = h * RAD, p = Math.asin(Math.sin(la) * Math.cos(d) + Math.cos(la) * Math.sin(d) * Math.cos(b));
    pts.push([p / RAD, x + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(la), Math.cos(d) - Math.sin(la) * Math.sin(p)) / RAD]);
  }
  let Z = lat > table.south && await elevations(pts).catch(e => (console.error(e), null));
  if (Z && !Number.isNaN(Z[0])) for (let i = 1; i < Z.length; i++) { if (Number.isNaN(Z[i])) Z[i] = i % N ? Z[i - 1] : 0; }      // past the edge of the data the last height carries on
  else Z = await heights(pts, Math.ceil(Math.log2(156543 * Math.cos(lat * RAD) / 31)));
  const flat = run(new Array(N).fill(0));
  const one = {}, got = {e: [0, 0, 0, 0, 0], d: [0, 0, 0, 0, 0]}, all = {e: 0, d: 0}, dB = (g, a) => 10 * Math.log10(g.reduce((s, v, i) => s + v * a[i], 0));
  for (const [k, h] of H.entries()) {
    const G = five.map((_, i) => run(Z.slice((5 * k + i) * N, (5 * k + i + 1) * N)));
    for (const [q, a, w, name] of T[h]) {
      const f = dB(flat, a), v = G.map(g => Math.max(-BLOCK, dB(g, a) - f)); v.forEach((x, i) => got[q][i] += w * x); all[q] += w;
      if (name) one[name] = steady(v);
    }
    await new Promise(r => setTimeout(r));       // let the page breathe
  }
  return {e: steady(got.e) / all.e, d: steady(got.d) / all.d, r: one};
}

// The quick score at one exact spot, worked out in the browser: the same formula that colors the parks (proxy in
// scoring/score.py, corrected by CAL in scoring/search.py), with elevations from the public AWS terrain tiles.
const TILES = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium';
const STEP = 30, N = 148, HIGH = 30 / 3.28084, BLOCK = 12, R = 6371008.8, RAD = Math.PI / 180;
const WAVE = 2 * Math.PI * 14.2 / 299.792458;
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
function overseas(lat, lon, r) {
  const a0 = Math.floor(lat / 10) * 10, o0 = Math.floor(lon / 10) * 10, t = new Array(40).fill(0); let w = 0;
  table.cells.forEach(([a, o], i) => {
    const q = (1 - Math.abs(lat - a) / 10) * (1 - Math.abs(lon - o) / 10), v = table.dx[i][r];
    if ((a === a0 || a === a0 + 10) && (o === o0 || o === o0 + 10) && q > 0 && sum(v) > 0) { v.forEach((x, k) => t[k] += q * x); w += q; }
  });
  if (!w) {
    const near = table.cells.map(([a, o], i) => [km(lat, lon, a, o), i]).filter(([, i]) => sum(table.dx[i][r]) > 0).sort((x, y) => x[0] - y[0])[0][1];
    table.dx[near][r].forEach((x, k) => t[k] = x);
  }
  const all = sum(t); return t.map(x => x / all * 100);
}

/** Where the signal should go from here: {heading: [[target 'e' or 'd', arrival angles, weight]]}. */
function targets(lat, lon) {
  const out = {}, cities = {}; let total = 0;
  for (const [la, lo, people] of table.metros) {
    const d = km(lat, lon, la, lo); if (d < table.km[0]) continue;
    const [i, f] = between(d, table.km), a = table.us[i].map((v, k) => v * (1 - f) + table.us[i + 1][k] * f), low = sum(a.slice(0, 34)) / 100;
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

/** Power at 1 to 34 degrees over a profile of N heights, STEP meters apart. */
function pattern(z) {
  const h0 = z[0] + HIGH, total = [0], out = []; let hor = -Infinity;
  for (let i = 1; i < N; i++) { total.push(total[i - 1] + z[i]); hor = Math.max(hor, Math.atan2(z[i] - h0, i * STEP)); }
  for (let deg = 1; deg <= 34; deg++) {
    const th = deg * RAD; let he = HIGH;
    for (let k = 0; k < 3; k++) {                // ground averaged around the reflection point
      const c = Math.min(4000, Math.max(STEP, he / Math.tan(th))), lo = Math.max(1, Math.ceil(c * .3 / STEP - 1e-9)), hi = Math.min(N - 1, Math.floor(Math.max(c * 3, c * .3 + 2 * STEP) / STEP + 1e-9));
      he = Math.min(400, Math.max(1, h0 - (total[hi] - total[lo - 1]) / (hi - lo + 1)));
    }
    const ph = WAVE * he * Math.sin(th); let e = 4 * Math.sin(ph) ** 2; e = .7 * e + .3 * (ph > Math.PI / 2 ? 2 : e);
    out.push((th < hor ? e * Math.exp(-(hor - th) / RAD) : e) + 1e-3);
  }
  return out;
}

/** {e, d, r: {EU, JA, ...}}: quick US and DX scores in dB over flat ground at this spot, and each DX region alone. */
export async function quick(lat, lon) {
  table ??= await fetch('lib/quick.json').then(r => r.json());
  const T = targets(lat, lon), H = Object.keys(T), la = lat * RAD, pts = [];
  for (const h of H) for (let i = 0; i < N; i++) {
    const d = i * STEP / R, b = h * RAD, p = Math.asin(Math.sin(la) * Math.cos(d) + Math.cos(la) * Math.sin(d) * Math.cos(b));
    pts.push([p / RAD, lon + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(la), Math.cos(d) - Math.sin(la) * Math.sin(p)) / RAD]);
  }
  const Z = await heights(pts, Math.ceil(Math.log2(156543 * Math.cos(la) / 31))), flat = pattern(new Array(N).fill(0));
  const one = {}, got = {e: 0, d: 0}, all = {e: 0, d: 0}, dB = (g, a) => 10 * Math.log10(g.reduce((s, v, i) => s + v * a[i], 0));
  H.forEach((h, k) => {
    const g = pattern(Z.slice(k * N, (k + 1) * N));
    for (const [q, a, w, name] of T[h]) { const v = Math.max(-BLOCK, dB(g, a) - dB(flat, a)); got[q] += w * v; all[q] += w; if (name) one[name] = lerp(v, ...table.cal.one); }
  });
  return {e: lerp(got.e / all.e, ...table.cal.us), d: lerp(got.d / all.d, ...table.cal.dx), r: one};
}

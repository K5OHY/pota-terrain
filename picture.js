// A park's picture, drawn here instead of stored: shaded relief from the public AWS elevation tiles, with the park's
// outline, roads and trails from l/<area>-<park>.gz (made by scoring/lines.py). The look follows scoring/export.py.
import {elevations, inCanada, setCanada} from './usgs.js?v=2';
export {setCanada};

const TILES = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium';
const GX = 2880, GY = 1840;                    // the grid the lines are stored on
const RAMP = [[0, 34, 58, 62], [.35, 62, 80, 68], [.7, 112, 104, 78], [1, 178, 158, 124]];

const kept = new Map();
/** The value for a key, made once and kept while it is among the last `most` used. A failure is not kept. */
function once(key, make, most = 60) {
  const v = kept.get(key) ?? make(); kept.delete(key); kept.set(key, v); v.catch(() => kept.delete(key));
  if (kept.size > most) kept.delete(kept.keys().next().value);
  return v;
}

const image = src => new Promise((ok, no) => {
  const i = new Image(); i.crossOrigin = 'anonymous'; i.onload = () => ok(i); i.onerror = () => no(new Error(src)); i.src = src;
});

/** Heights in meters on an nx x ny grid over [W, S, E, N], edge to edge, north-west corner first. */
export const heights = (bb, nx, ny) => once(`h${bb}|${nx}`, async () => {
  const canada = inCanada();
  const [W, S, E, N] = bb, z = Math.max(5, Math.min(14, Math.round(Math.log2(360 / (E - W) * nx * (nx > 400 ? .75 : 1.4) / 256))));
  const n = 2 ** z, px = lo => (lo + 180) / 360 * n * 256;
  const py = la => (1 - Math.asinh(Math.tan(la * Math.PI / 180)) / Math.PI) / 2 * n * 256;
  const x0 = Math.floor(px(W) / 256), x1 = Math.floor(px(E) / 256), y0 = Math.floor(py(N) / 256), y1 = Math.floor(py(S) / 256);
  const c = document.createElement('canvas'); c.width = (x1 - x0 + 1) * 256; c.height = (y1 - y0 + 1) * 256;
  const g = c.getContext('2d', {willReadFrequently: true}), jobs = [];
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++)
    jobs.push(image(`${TILES}/${z}/${(x % n + n) % n}/${y}.png`).then(i => g.drawImage(i, (x - x0) * 256, (y - y0) * 256)));
  await Promise.all(jobs);
  const d = g.getImageData(0, 0, c.width, c.height).data;
  const at = (x, y) => { const i = 4 * (Math.min(c.height - 1, Math.max(0, y)) * c.width + Math.min(c.width - 1, Math.max(0, x))); return d[i] * 256 + d[i + 1] + d[i + 2] / 256 - 32768; };
  const H = new Float32Array(nx * ny), below = N < 38 && S > 32 && W > -119 && E < -114;     // the tiles include the sea floor; only the California deserts really lie below sea level
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    const x = px(W + (E - W) * i / (nx - 1)) - x0 * 256 - .5, y = py(N - (N - S) * j / (ny - 1)) - y0 * 256 - .5;
    const a = Math.floor(x), b = Math.floor(y), u = x - a, v = y - b;
    const h = (at(a, b) * (1 - u) + at(a + 1, b) * u) * (1 - v) + (at(a, b + 1) * (1 - u) + at(a + 1, b + 1) * u) * v;
    H[j * nx + i] = below ? h : Math.max(0, h);
  }
  // Around Alaska those tiles have cliffs in the sea that aren't there, so take the USGS heights: for a big park's sharp view from the next
  // smaller copy, a quarter of the download. The Aleutians in one picture would need over a thousand files, so they stay as they are.
  // In Canada those tiles come from the same old data as the USGS files, so take the map the scores were made from.
  // Zoomed out this far (up to 10), those tiles come from the space shuttle's radar, which put spikes up to hundreds of meters tall on
  // lakes and counted the treetops as ground. Closer in they are USGS data already. South of 13 degrees the USGS has nothing.
  if ((S > 50 || canada || (z <= 10 && N > 13)) && (E - W) * (N - S) < 150) {
    const P = []; for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) P.push([N - (N - S) * j / (ny - 1), W + (E - W) * i / (nx - 1)]);
    (await elevations(P, (N - S) * 111320 / ny * (nx > 400 ? 2 : 1), canada).catch(e => (console.error(e), []))).forEach((z, i) => { if (!Number.isNaN(z)) H[i] = below ? z : Math.max(0, z); });
  }
  return H;
});

// Outside the US the photo comes from Esri, whose key may be public: it only opens their base maps.
export const ESRI = 'https://ibasemaps-api.arcgis.com/arcgis/rest/services/World_Imagery/MapServer/tile', KEY = 'AAPTaGxvVENSTzlKxxS10Taqk6g..M81atCgGb_fmEESAeCoOd-Znzia8QrFwFRJgf_zJhy9GM0Ghj0iFZQPH-vizZj7bdIpaJ7WLTmBepblUSy59MjYhvR4vS8l10IImbmTZmPMiGXHFkvVvO48hmB-SR-5--JtIikJsM73ZRWFWzZene75c61j5EmywVoMr4D2LKtw919IkLY_zdO2MBQetOesbbmWLVib_fl_cB0pNP05QiS6_5FbGgOIHvSFk0cKJNENVh3IGMrNcTCrI0w..AT1_O74aEdEc';
const USGS = 'https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile';
const slow = (p, s) => Promise.race([p, new Promise((_, no) => setTimeout(no, s * 1000, new Error('too slow')))]);
/** One tile, or where there is no photo that close, its part of the tile above. */
const tile = (from, z, x, y, up = 0) => {
  const k = 2 ** up, n = 2 ** (z - up);
  return slow(image(`${from}/${z - up}/${Math.floor(y / k)}/${(Math.floor(x / k) % n + n) % n}${from === ESRI ? `?blankTile=false&token=${KEY}` : ''}`), 12)
    .then(i => ({i, s: 256 / k, x: (x / k - Math.floor(x / k)) * 256, y: (y / k - Math.floor(y / k)) * 256}), e => { if (up > 3) throw e; return tile(from, z, x, y, up + 1); });
};
/** The satellite and air photo of [W, S, E, N], put together from square map tiles that go down to zoom `most`, and evened out in latitude. */
const stitch = (from, most, bb, width) => once(`${from}${bb}|${width}`, async () => {
  const [W, S, E, N] = bb, z = Math.min(most, Math.round(Math.log2(360 / (E - W) * width / 256) - .2)), n = 2 ** z * 256;
  const px = lo => (lo + 180) / 360 * n, py = la => (1 - Math.asinh(Math.tan(la * Math.PI / 180)) / Math.PI) / 2 * n;
  const x0 = Math.floor(px(W) / 256), x1 = Math.floor(px(E) / 256), y0 = Math.floor(py(N) / 256), y1 = Math.floor(py(S) / 256);
  const c = document.createElement('canvas'); c.width = (x1 - x0 + 1) * 256; c.height = (y1 - y0 + 1) * 256; const g = c.getContext('2d'), jobs = [];
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);      // USGS has no tiles far out at sea: white, like the rest it has no photo of
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++)
    jobs.push(tile(from, z, x, y).then(t => g.drawImage(t.i, t.x, t.y, t.s, t.s, (x - x0) * 256, (y - y0) * 256, 256, 256)));
  const failed = (await Promise.allSettled(jobs)).filter(j => j.reason); if (failed.length > (from === ESRI ? 0 : jobs.length * .8)) throw failed[0].reason;
  const o = document.createElement('canvas'), h = Math.round(width * 460 / 720), q = o.getContext('2d'); o.width = width; o.height = h;
  for (let j = 0; j < h; j += 8) {               // strips this thin are straight enough
    const k = Math.min(8, h - j), a = py(N - (N - S) * j / h) - y0 * 256, b = py(N - (N - S) * (j + k) / h) - y0 * 256;
    q.drawImage(c, px(W) - x0 * 256, a, px(E) - px(W), b - a, 0, j, width, k);
  }
  return o;
}, 8);
/** USGS's photo. Its tiles are ready-made; the service that draws one picture to fit took a minute or failed (December 2026). */
export const photo = (bb, width) => stitch(USGS, 16, bb, width);
/** Esri's photo. */
export const photoAbroad = (bb, width) => stitch(ESRI, 19, bb, width);

/** [{bb, L: [{kind: 0 outline ring, 1 road, 2 trail, xy}]}]: the close-up, then the whole park if that is a wider view. */
const lines = url => once(url, async () => {
  const r = await fetch(url); if (!r.ok) throw new Error(url);
  const b = new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()), out = [];
  let p = 0; const next = () => { let v = 0, s = 0, c; do { c = b[p++]; v |= (c & 127) << s; s += 7; } while (c & 128); return v; };
  while (p < b.length) {
    const n = b[p] | b[p + 1] << 8, head = JSON.parse(new TextDecoder().decode(b.subarray(p + 2, p + 2 + n))), L = []; p += 2 + n;
    for (let i = 0; i < head.n; i++) {
      const t = next(), xy = new Float32Array(t >> 2 << 1); let x = 0, y = 0;
      for (let k = 0; k < xy.length; k += 2) { let v = next(); x += v & 1 ? -(v + 1) / 2 : v / 2; v = next(); y += v & 1 ? -(v + 1) / 2 : v / 2; xy[k] = x; xy[k + 1] = y; }
      L.push({kind: t & 3, xy});
    }
    out.push({bb: head.bb, L});
  }
  return out;
});

/** The roads and trails of a view as {road: true, or false for a trail, line: [[latitude, longitude], ...]}. wide: as in picture. */
export async function ways(url, wide) {
  const all = await lines(url), read = ({bb: [W, S, E, N], L}) => L.filter(l => l.kind).map(l => ({road: l.kind === 1, line: Array.from({length: l.xy.length / 2}, (_, i) => [N - l.xy[2 * i + 1] / GY * (N - S), W + l.xy[2 * i] / GX * (E - W)])}));
  const near = read(all[0]); if (!wide || all.length < 2) return near;
  const far = read(all[all.length - 1]), long = l => l.reduce((s, {line}) => { for (let i = 1; i < line.length; i++) s += Math.hypot(line[i][0] - line[i - 1][0], (line[i][1] - line[i - 1][1]) * Math.cos(line[i][0] * Math.PI / 180)); return s; }, 0);
  if (long(far) > .7 * long(near)) return far;
  const [W, S, E, N] = all[0].bb, out = [];      // some very wide parks came without their small roads: the close-up has them, so it fills in its part
  for (const {road, line} of far) { let run = []; for (const p of line) if (p[0] > S && p[0] < N && p[1] > W && p[1] < E) { if (run.length > 1) out.push({road, line: run}); run = []; } else run.push(p); if (run.length > 1) out.push({road, line: run}); }
  return [...near, ...out];
}

const middle = (s, q) => s[Math.min(s.length - 1, Math.floor(q * s.length))];

/** The land, shaded and colored by height. */
function relief(H, nx, ny, [W, S, E, N]) {
  const c = document.createElement('canvas'); c.width = nx; c.height = ny;
  const g = c.getContext('2d'), im = g.createImageData(nx, ny), d = im.data, s = H.filter((_, i) => i % 7 === 0).sort();
  const low = middle(s, .02), rise = Math.max(12, middle(s, .98) - low), tall = (N - S) * 111320, m = tall / (ny - 1);
  const steep = Math.min(6, Math.max(1.2, .16 * tall / 2 / rise / 1.6)) / m;                       // flat country gets stronger shading
  for (let y = 0; y < ny; y++) for (let x = 0; x < nx; x++) {
    const k = y * nx + x, l = x ? k - 1 : k, r = x < nx - 1 ? k + 1 : k, u = y ? k - nx : k, v = y < ny - 1 ? k + nx : k;
    const a = (H[r] - H[l]) / (r - l) * steep, b = (H[v] - H[u]) / ((v - u) / nx) * steep;
    const lit = .4 + .9 * Math.max(0, Math.min(1, (a * .5 + b * .5 + .707) / Math.sqrt(a * a + b * b + 1)));
    const t = Math.max(0, Math.min(1, (H[k] - low) / rise)); let i = 0; while (i < 2 && t > RAMP[i + 1][0]) i++;
    const p = RAMP[i], q = RAMP[i + 1], f = (t - p[0]) / (q[0] - p[0]);
    for (let j = 0; j < 3; j++) d[4 * k + j] = (p[j + 1] + (q[j + 1] - p[j + 1]) * f) * lit;
    d[4 * k + 3] = 255;
  }
  g.putImageData(im, 0, 0); return c;
}

/** Draw a park on a canvas of `width`. wide: the whole park instead of the close-up, where it has such a view. strict: fail when the lines are missing, instead of drawing bare land. */
export async function picture(url, bb, width, wide, strict) {
  const nx = width / 2, ny = Math.round(nx * 460 / 720);
  const [all, H0] = await Promise.all([lines(url).catch(e => { if (strict) throw e; console.error(e); return []; }), wide ? null : heights(bb, nx, ny)]);
  const V = all[wide ? all.length - 1 : 0], box = V?.bb ?? bb, H = H0 ?? await heights(box, nx, ny);
  const k = width / GX, sheet = () => {
    const c = document.createElement('canvas'), g = c.getContext('2d'); c.width = width; c.height = Math.round(width * 460 / 720);
    g.imageSmoothingQuality = 'high'; g.lineJoin = g.lineCap = 'round'; g.drawImage(relief(H, nx, ny, box), 0, 0, c.width, c.height); return [c, g];
  }, [c, g] = sheet(); if (!V) return c;
  const path = kind => {
    const P = new Path2D(); for (const l of V.L) if (l.kind === kind) for (let i = 0; i < l.xy.length; i += 2) P[i ? 'lineTo' : 'moveTo'](l.xy[i] * k, l.xy[i + 1] * k); return P;
  };
  const one = width / 720, far = box[2] - box[0] > .8, edge = path(0), out = path(0); out.rect(0, 0, c.width, c.height);
  const dim = g => { g.fillStyle = 'rgba(14,21,28,.5)'; g.fill(out, 'evenodd'); }; dim(g);              // the land outside is dimmer
  const roads = path(1), trails = path(2);
  let ink = 0; for (const l of V.L) if (l.kind === 1) for (let i = 2; i < l.xy.length; i += 2) ink += Math.hypot(l.xy[i] - l.xy[i - 2], l.xy[i + 1] - l.xy[i - 1]);
  const thin = Math.min(1, Math.max(far ? .2 : .28, (far ? .06 : .1) / (ink * GX / 720 * 1.6 / GX / GY || .01)));                // a city's streets would run together into a white sheet: finer and fainter there
  c.plain = () => { const [c, g] = sheet(); dim(g); return c; };      // the land without its lines
  c.lines = (g, only) => {                       // on their own as well, to go over the score colors. only: just the boundary
    g.lineJoin = g.lineCap = 'round';
    if (!only) {
      g.strokeStyle = 'rgb(150,165,150)'; g.lineWidth = one; g.stroke(trails);
      g.strokeStyle = `rgba(225,230,232,${.35 + .65 * thin})`; g.lineWidth = one * (far ? 1 : 1.6) * thin; g.stroke(roads);
    }
    g.strokeStyle = 'rgb(94,200,216)'; g.lineWidth = 2 * one; g.stroke(edge);
  };
  c.lines(g);
  if (V.L.some(l => l.kind === 0)) c.outline = (w, h) => {      // the boundary alone, for a picture w x h
    const P = new Path2D(); for (const l of V.L) if (l.kind === 0) { for (let i = 0; i < l.xy.length; i += 2) P[i ? 'lineTo' : 'moveTo'](l.xy[i] / GX * w, l.xy[i + 1] / GY * h); P.closePath(); } return P;
  };
  return c;
}

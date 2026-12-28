// What salt water near one exact spot does for a vertical, worked out in the browser. The same sums as scoring/salt.py, which
// explains them, on the map of salt water it saves for each park.
import {aimed} from './quick.js?v=4';

const LAM = 299.792458 / 14.2, SOIL = [13, .005], SALT = [81, 5], CELL = 10, FAR = 3000, STEP = LAM / 4, NEAR = 400, HIGH = 30;
const VERT = [-30, -13.1, -8.1, -5.5, -3.9, -2.8, -2.0, -1.4, -1.0, -0.7, -0.5, -0.4, -0.3, -0.3, -0.4, -0.5, -0.6, -0.8, -1.0];
const DIPOLE = [-30, -12.5, -6.6, -3.3, -1.0, 0.8, 2.1, 3.2, 4.0, 4.7, 5.3, 5.7, 6.0, 6.3, 6.5, 6.6, 6.6, 6.6, 6.5];
const ELEV = [1, 2, 3, 4, 6, 8, 10, 13, 16, 20, 25, 30, 34], N = Math.floor(FAR / STEP), RAD = Math.PI / 180;

const mul = ([a, b], [c, d]) => [a * c - b * d, a * d + b * c], add = ([a, b], [c, d]) => [a + c, b + d], times = ([a, b], k) => [a * k, b * k];
const div = ([a, b], [c, d]) => { const q = c * c + d * d; return [(a * c + b * d) / q, (b * c - a * d) / q]; };
const root = ([a, b]) => { const r = Math.hypot(a, b), x = Math.sqrt((r + a) / 2), y = Math.sqrt((r - a) / 2); return [x, b < 0 ? -y : y]; };
const turn = a => [Math.cos(a), Math.sin(a)];
const impedance = ([e, s], th) => { const c = [e, 60 * LAM * s]; return div(root([c[0] - Math.cos(th) ** 2, c[1]]), c); };
const linear = (x, xs, ys) => { let i = 1; while (i < xs.length - 1 && x > xs[i]) i++; const f = Math.max(0, Math.min(1, (x - xs[i - 1]) / (xs[i] - xs[i - 1]))); return ys[i - 1] * (1 - f) + ys[i] * f; };

/** Everything about one angle that doesn't depend on where the water is. */
const setup = ELEV.map(deg => {
  const th = deg * RAD, k = 2 * Math.PI / LAM, q = 1 - Math.cos(th), zl = impedance(SOIL, th), zs = impedance(SALT, th);
  const c = times(turn(-Math.PI / 4), k / 2 * Math.sqrt(2 / (Math.PI * k))), full = times(turn(Math.PI / 4), Math.sqrt(Math.PI / (k * q)));
  const wr = new Float64Array(N), wi = new Float64Array(N), tail = []; let left = full;
  for (let i = 0; i < N; i++) {
    const w = times(turn(k * q * (i + .5) * STEP), 2 * (Math.sqrt(i + 1) - Math.sqrt(i)) * Math.sqrt(STEP));
    wr[i] = w[0]; wi[i] = w[1]; tail.push(left = add(left, times(w, -1)));
  }
  return {zl, zs, c, full, wr, wi, tail, w0: [wr[0], wi[0]]};
});

/** dB gained at each angle of ELEV over all-soil ground, from the share of salt water at each step out from the antenna. */
function gain(share) {
  const last = Math.floor(500 / STEP); let far = 0; for (let i = N - last; i < N; i++) far += share[i]; far = far / last > .5;
  const zr = new Float64Array(N), zi = new Float64Array(N);
  return setup.map(({zl, zs, c, full, wr, wi, tail, w0}) => {
    const z0 = far ? zs : zl, u0 = div([2, 0], add([1, 0], mul(mul(c, z0), full))), edge = mul(mul(c, z0), u0); let u;
    for (let i = 0; i < N; i++) {
      const z = add(zl, times(add(zs, times(zl, -1)), share[N - 1 - i])); let a = 0, b = 0;
      for (let j = 0; j < i; j++) { const x = wr[i - j], y = wi[i - j]; a += zr[j] * x - zi[j] * y; b += zr[j] * y + zi[j] * x; }
      u = div(add(add([2, 0], times(mul(edge, tail[i]), -1)), times(mul(c, [a, b]), -1)), add([1, 0], mul(mul(c, z), w0)));
      [zr[i], zi[i]] = mul(z, u);
    }
    return 20 * Math.log10(Math.hypot(...u) / Math.hypot(...div([2, 0], add([1, 0], mul(mul(c, zl), full)))));
  });
}

const maps = new Map();
/** The map of salt water around a park, or null if there is none. */
function map(area, park) {
  const key = `salt/${area}-${park}.gz`;
  if (!maps.has(key)) {
    const job = fetch(key).then(async r => {
      if (r.status === 404) return null;
      if (!r.ok) throw new Error(key);
      const b = new Uint8Array(await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()), n = b[0] | b[1] << 8;
      const {bb: [W, S, E, U], nx, ny} = JSON.parse(new TextDecoder().decode(b.subarray(2, 2 + n))), rows = []; let p = 2 + n;
      const next = () => { let v = 0, s = 0, x; do { x = b[p++]; v += (x & 127) * 2 ** s; s += 7; } while (x > 127); return v; };
      for (let y = 0; y < ny; y++) { const row = new Int32Array(next()); let x = 0; for (let i = 0; i < row.length; i++) row[i] = x += next(); rows.push(row); }
      const kx = 111320 * Math.cos((S + U) / 2 * RAD);
      const wet = (x, y) => { const row = rows[Math.max(0, Math.min(ny - 1, Math.trunc(y)))]; x = Math.max(0, Math.min(nx - 1, Math.trunc(x))); let a = 0, z = row.length; while (a < z) { const m = a + z >> 1; if (row[m] <= x) a = m + 1; else z = m; } return a & 1; };
      return {wet, at: (la, lo) => [(lo - W) * kx / CELL, (U - la) * 111320 / CELL], inside: (x, y) => x >= 0 && y >= 0 && x < nx && y < ny};
    });
    job.catch(() => maps.delete(key)); maps.set(key, job);
    if (maps.size > 8) maps.delete(maps.keys().next().value);
  }
  return maps.get(key);
}

/** For a spot `high` meters above the sea: null if no salt water is near, {high: true} if the spot is too far above it to say, or
 * {ft, g, v}: feet to the water, dB it adds to a vertical at 5 degrees on headings 0, 10 ... 350, and for each target
 * [dB it adds, dB the vertical is then ahead of a 30 ft dipole]. */
export async function salt(area, park, lat, lon, high) {
  const m = await map(area, park); if (!m) return null;
  const [x, y] = m.at(lat, lon); if (!m.inside(x, y) || m.wet(x, y)) return null;
  let d2 = Infinity; const R = NEAR / CELL, X = Math.trunc(x), Y = Math.trunc(y);
  for (let j = -R; j <= R; j++) for (let i = -R; i <= R; i++) { const d = i * i + j * j; if (d < d2 && d <= R * R && m.inside(X + i, Y + j) && m.wet(X + i, Y + j)) d2 = d; }
  if (d2 === Infinity) return null;
  if (high * 3.281 > HIGH) return {high: true};
  const T = await aimed(lat, lon), G = [];
  for (let h = 0; h < 36; h++) {
    const s = Math.sin(h * 10 * RAD), c = Math.cos(h * 10 * RAD), share = new Float64Array(N);
    for (let i = 0; i < N; i++) {
      const d = (i + .5) * STEP, half = Math.min(.5 * Math.sqrt(LAM * d), 120); let n = 0;
      for (const q of [-1, -.5, 0, .5, 1]) n += m.wet(x + (d * s + q * half * c) / CELL, y - (d * c - q * half * s) / CELL);
      share[i] = n / 5;
    }
    G.push(gain(share)); if (h % 6 === 5) await new Promise(r => setTimeout(r));      // let the page breathe
  }
  const even = VERT.map((_, i) => 2 * i), fom = (db, a) => { let t = 0; for (let k = 0; k < 34; k++) t += 10 ** (db(k + 1) / 10) * a[k] / 100; return 10 * Math.log10(t); };
  const v = {}, us = [0, 0, 0];
  for (const [k, h, a, w] of T) {
    const base = e => linear(e, even, VERT), wet = fom(e => base(e) + linear(e, ELEV, G[h / 10 % 36]), a), up = wet - fom(base, a), lead = wet - fom(e => linear(e, even, DIPOLE), a);
    if (k === 'e') { us[0] += w * up; us[1] += w * lead; us[2] += w; } else v[k] = [up, lead];
  }
  const far = Object.values(v); v.d = [0, 1].map(i => far.reduce((s, x) => s + x[i], 0) / far.length); v.e = [us[0] / us[2], us[1] / us[2]]; v.b = [0, 1].map(i => (v.e[i] + v.d[i]) / 2);
  return {ft: Math.round(Math.sqrt(d2) * CELL * .3281) * 10, g: G.map(q => linear(5, ELEV, q)), v};
}

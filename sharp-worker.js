// Works for sharp.js: builds pieces of the elevation map, and scores points on them with the terrain engine.
import {elevations} from './usgs.js?v=3';
import {kit} from './quick.js?v=5';

const PER = 20, CELLS = 180, W = CELLS + 1, RAD = Math.PI / 180, M = 111195;      // pieces a degree, cells across a piece (1 arc-second), meters a degree
const land = new Map(), aims = new Map(); let tools = null, flat = null;

/** Height in meters, NaN where there is no data. */
let last = -1, piece = null;
const height = (la, lo) => {
  const y = (la + 90) * PER, x = (lo + 180) * PER, j = Math.floor(y), i = Math.floor(x), key = j * 7200 + i;
  if (key !== last) { last = key; piece = land.get(key); } if (!piece) return NaN;
  const v = (y - j) * CELLS, u = (x - i) * CELLS, b = Math.floor(v), a = Math.floor(u), q = b * W + a, f = u - a, g = v - b;
  return (piece[q] * (1 - f) + piece[q + 1] * f) * (1 - g) + (piece[q + W] * (1 - f) + piece[q + W + 1] * f) * g;
};

/** {heading: [[share of the target, arrival angles, dB over flat ground]]} for the target, the same over about a mile. */
const toward = (la, lo, target) => {
  const y = Math.round(la * 50) / 50, x = Math.round(lo * 50) / 50, key = `${target},${y},${x}`; if (aims.has(key)) return aims.get(key);
  const sum = {e: 0, d: 0}, out = [], T = Object.entries(tools.targets(y, x)); for (const [, l] of T) for (const [q, , w] of l) sum[q] += w;
  for (const [h, l] of T) {
    const use = l.flatMap(([q, a, w, name]) => { const s = target === 'b' ? w / sum[q] / 2 : target === q ? w / sum[q] : target === name ? 1 : 0; return s ? [[s, a, dB(flat, a)]] : []; });
    if (use.length) out.push([h * RAD, use]);
  }
  aims.set(key, out); return out;
};
const dB = (g, a) => { let s = 0; for (let i = 0; i < 34; i++) s += g[i] * a[i]; return 10 * Math.log10(s); };

/** The score in tenths of a dB, or -32768 on water, which is perfectly level in the elevation data. */
const score = (la, lo, target) => {
  const {N, STEP, BLOCK, run} = tools, cos = Math.cos(la * RAD), d = 30 / M, around = [height(la, lo), height(la + d, lo), height(la - d, lo), height(la, lo + d / cos), height(la, lo - d / cos)];
  if (!(Math.max(...around) - Math.min(...around) >= .01)) return -32768;
  const z = new Float64Array(N); let all = 0;
  for (const [h, use] of toward(la, lo, target)) {
    const dy = Math.cos(h) * STEP / M, dx = Math.sin(h) * STEP / M / cos;
    for (let i = 0; i < N; i++) { const v = height(la + dy * i, lo + dx * i); z[i] = v === v ? v : i ? z[i - 1] : 0; }
    const g = run(z); for (const [s, a, f] of use) all += s * Math.max(-BLOCK, dB(g, a) - f);
  }
  return Math.round(all * 10);
};

onmessage = async ({data: m}) => {
  try {
    if (m.land) for (const [k, z] of m.land) { land.set(k, z); last = -1; }
    if (m.drop) for (const k of m.drop) { land.delete(k); last = -1; }
    if (m.build !== undefined) {
      const j = Math.floor(m.build / 7200), i = m.build % 7200, P = [];
      for (let b = 0; b < W; b++) for (let a = 0; a < W; a++) P.push([(j + b / CELLS) / PER - 90, (i + a / CELLS) / PER - 180]);
      const z = Float32Array.from(await elevations(P, 30, m.canada)); postMessage({built: m.build, z}, [z.buffer]);
    }
    if (m.points) {
      if (!tools) { tools = await kit(); flat = tools.run(new Float64Array(tools.N)); }
      const P = m.points, S = new Int16Array(P.length / 2); for (let i = 0; i < S.length; i++) S[i] = score(P[2 * i], P[2 * i + 1], m.target);
      postMessage({id: m.id, S});
    }
  } catch (e) { postMessage({failed: String(e), build: m.build, id: m.id}); }
};

// Finer colors for the part of a big park that the 3D view is looking at. The stored colors of a big park come from points far
// apart (ground.js); this scores points down to about 200 feet apart, in the visitor's own browser, in the background (sharp-worker.js).
const FINEST = 60, M = 111320, PER = 20, REACH = 4500, NONE = -32768;     // meters between the closest points; pieces of land a degree; meters of land the engine looks at
const HEADINGS = {e: 7, d: 6, b: 13}, RUN = .004, WAIT = 60;               // engine runs a point, seconds a run, and about how long a view may take, in seconds

/**
 * o: {box: [W, S, E, N], outline(w, h) -> Path2D or undefined, canada, coarse(la, lo) -> tenths of a dB or null: the stored colors, apart: meters between them,
 *  color(dB) -> css, show(patch), say({step: meters, share: 0 to 1})}.
 * patch: {data, nx, ny: one RGBA pixel a point, from the north west, at: [x0, y0, x1, y1] of its first and last points as fractions of the box, done}.
 * Returns {look([x0, y0, x1, y1], [x, y], target), at(la, lo), free()}.
 */
export function sharpen(o) {
  const [W, S, E, N] = o.box, cos = Math.cos((S + N) / 2 * Math.PI / 180), dy = FINEST / M, dx = dy / cos, AX = (E - W) / dx, AY = (N - S) / dy, NX = Math.floor(AX) + 1, NY = Math.floor(AY) + 1;      // AX, AY: the box in points
  const count = Math.max(1, Math.min(navigator.deviceMemory < 4 || Math.min(screen.width, screen.height) < 600 ? 3 : 8, (navigator.hardwareConcurrency || 4) - 1)), land = new Set(), asked = new Set(), known = new Map();      // known: target -> point -> score
  let crew = [], jobs = [], waiting = [], view = null, turn = 0, timer = 0, trouble = 0;
  const put = (w, m, move) => { w.busy = true; w.postMessage(m, move); };
  const hire = () => {
    crew = Array.from({length: count}, () => {
      const w = new Worker(new URL('./sharp-worker.js?v=1', import.meta.url), {type: 'module'}); w.busy = false;
      w.onerror = e => { console.error(e.message); trouble = 99; };
      w.onmessage = ({data: m}) => {
        w.busy = false;
        if (m.failed) { console.error(m.failed); trouble++; if (m.build !== undefined) asked.delete(m.build); if (trouble < 6 && m.build !== undefined) { asked.add(m.build); waiting.push(m.build); } }
        else if (m.z) { land.add(m.built); for (const q of crew) q.postMessage({land: [[m.built, m.z]]}); }
        else if (w.job) { const K = known.get(w.job.target); w.job.keys.forEach((k, i) => K.set(k, m.S[i])); if (w.job.turn === turn) { view.left -= m.S.length; draw(); } }
        w.job = null; next();
      };
      return w;
    });
  };
  const pieces = (la, lo) => { const a = REACH / M, b = a / cos, out = []; for (let j = Math.floor((la - a + 90) * PER); j <= Math.floor((la + a + 90) * PER); j++) for (let i = Math.floor((lo - b + 180) * PER); i <= Math.floor((lo + b + 180) * PER); i++) out.push(j * 7200 + i); return out; };
  const next = () => {
    if (trouble >= 6) return;
    for (const w of crew) {
      if (w.busy) continue;
      const k = jobs.findIndex(j => j.need.every(p => land.has(p)));      // the nearest points whose land is here; until then, more land
      if (k >= 0 && (k === 0 || !waiting.length)) { const j = w.job = jobs.splice(k, 1)[0]; put(w, {points: j.points, target: j.target}); }
      else if (waiting.length) put(w, {build: waiting.shift(), canada: o.canada});
      else if (k >= 0) { const j = w.job = jobs.splice(k, 1)[0]; put(w, {points: j.points, target: j.target}); }
    }
  };

  /** Which points of the view are in the park. */
  const inside = (i0, j0, nx, ny, sx, sy = sx) => {
    if (!o.outline) return null;
    const c = document.createElement('canvas'); c.width = nx; c.height = ny; const g = c.getContext('2d', {willReadFrequently: true}), w = AX / sx, h = AY / sy;
    g.translate(.5 - i0 / sx, .5 - j0 / sy); g.fill(o.outline(w, h), 'evenodd'); const d = g.getImageData(0, 0, nx, ny).data; return Uint8Array.from({length: nx * ny}, (_, q) => d[4 * q + 3] > 100);
  };
  const place = (i, j) => [N - j * dy, W + i * dx];

  const look = ([x0, y0, x1, y1], [cx, cy], target) => {
    const heads = HEADINGS[target] || 1, most = Math.min(20000, Math.max(1500, WAIT * count / heads / RUN)), wide = (x1 - x0) * AX, high = (y1 - y0) * AY;
    const n = 64, some = inside(x0 * AX, y0 * AY, n, n, wide / n, high / n), share = some ? Math.max(.01, some.reduce((a, b) => a + b, 0) / n / n) : 1;      // how much of it is the park
    let step = 1; while (wide * high * share / step / step > most || wide * high / step / step > 250000) step *= 2;
    if (step * FINEST * 1.5 > o.apart) return false;                       // too much in view to do better than the stored colors
    const i0 = Math.max(0, Math.floor(x0 * AX / step)) * step, j0 = Math.max(0, Math.floor(y0 * AY / step)) * step;
    const nx = Math.min(Math.floor((NX - 1 - i0) / step), Math.ceil((x1 * AX - i0) / step)) + 1, ny = Math.min(Math.floor((NY - 1 - j0) / step), Math.ceil((y1 * AY - j0) / step)) + 1; if (nx < 3 || ny < 3) return false;
    turn++; if (!known.has(target)) known.set(target, new Map());
    const K = known.get(target), mask = inside(i0, j0, nx, ny, step); if (K.size > 400000) K.clear();
    const X = cx * AX, Y = cy * AY, todo = [];
    for (let b = 0; b < ny; b++) for (let a = 0; a < nx; a++) {
      const i = i0 + a * step, j = j0 + b * step, k = j * NX + i; if (K.has(k) || (mask ? !mask[b * nx + a] : o.coarse(...place(i, j)) === null)) continue;
      const u = i / step, v = j / step; let rank = 0; for (let f = 4; f > 1 && !rank; f /= 2) if (u % f === 0 && v % f === 0 && f * step * FINEST < o.apart) rank = f;
      // the wide mesh first, then the points between; small squares of points together, nearest to the middle of the view first
      const e = 8 * step * (rank || 1), I = Math.floor(i / e), J = Math.floor(j / e); todo.push([-rank, Math.hypot((I + .5) * e - X, (J + .5) * e - Y), I, J, i, j]);
    }
    const groups = new Map(); for (const t of todo) { const g = `${t[0]},${t[2]},${t[3]}`; (groups.get(g) || groups.set(g, []).get(g)).push(t); }
    jobs = []; const need = new Map();
    for (const g of [...groups.values()].sort((a, b) => a[0][0] - b[0][0] || a[0][1] - b[0][1])) for (let q = 0; q < g.length; q += Math.max(4, Math.ceil(32 / heads))) {
      const t = g.slice(q, q + Math.max(4, Math.ceil(32 / heads))), P = t.map(p => place(p[4], p[5])), l = new Set(P.flatMap(p => pieces(...p)));
      l.forEach(p => need.set(p, 1)); jobs.push({keys: t.map(p => p[5] * NX + p[4]), points: P.flat(), need: [...l], target, turn});
    }
    waiting.forEach(p => asked.delete(p)); waiting = [...need.keys()].filter(p => !land.has(p) && !asked.has(p)); waiting.forEach(p => asked.add(p)); if (trouble < 99) trouble = 0;
    if (land.size > 300) { const drop = [...land].filter(p => !need.has(p)); for (const p of drop) { land.delete(p); asked.delete(p); } for (const w of crew) w.postMessage({drop}); }
    view = {i0, j0, nx, ny, step, mask, target, K, all: todo.length, left: todo.length};
    if (todo.length && !crew.length) hire(); draw(true); next(); return true;
  };

  /** Score of a point: its own, else between the points of a wider mesh that are done, else the stored colors. */
  const value = (i, j) => {
    const {K} = view; let v = K.get(j * NX + i); if (v !== undefined) return v === NONE ? null : v;
    for (let f = 2 * view.step; f * FINEST < o.apart && f <= 8 * view.step; f *= 2) {
      const a = Math.floor(i / f) * f, b = Math.floor(j / f) * f, u = (i - a) / f, t = (j - b) / f; let s = 0, n = 0, ok = true;
      for (const [p, q, w] of [[a, b, (1 - u) * (1 - t)], [a + f, b, u * (1 - t)], [a, b + f, (1 - u) * t], [a + f, b + f, u * t]]) if (w) { const x = K.get(q * NX + p); if (x === undefined) { ok = false; break; } if (x !== NONE) { s += w * x; n += w; } }
      if (ok && n > .3) return s / n;
    }
    return o.coarse(...place(i, j));
  };
  const seen = new Map();
  const draw = now => {
    if (!now && view.left && timer) return; clearTimeout(timer); timer = 0;
    const paint = () => {
      timer = 0; const {i0, j0, nx, ny, step, mask} = view; const data = new Uint8Array(4 * nx * ny); view.V = new Float32Array(nx * ny).fill(NaN);
      for (let q = 0; q < nx * ny; q++) {
        if (mask && !mask[q]) continue; const v = value(i0 + q % nx * step, j0 + Math.floor(q / nx) * step); if (v === null) continue;
        view.V[q] = v; const r = Math.round(v); if (!seen.has(r)) seen.set(r, [...o.color(r / 10).match(/\d+/g).map(Number), 255]); data.set(seen.get(r), 4 * q);
      }
      o.show({data, nx, ny, at: [i0 / AX, j0 / AY, (i0 + (nx - 1) * step) / AX, (j0 + (ny - 1) * step) / AY], done: !view.left}); o.say?.({step: step * FINEST, share: view.all ? 1 - view.left / view.all : 1});
    };
    if (now || !view.left) paint(); else timer = setTimeout(paint, 700);
  };
  /** The finer score at a place, in tenths of a dB, or null outside the part that has them. */
  const at = (la, lo) => {
    if (!view?.V) return null; const {i0, j0, nx, ny, step, V} = view, x = ((lo - W) / dx - i0) / step, y = ((N - la) / dy - j0) / step, a = Math.floor(x), b = Math.floor(y); if (a < 0 || b < 0 || a > nx - 2 || b > ny - 2) return null;
    const u = x - a, t = y - b; let s = 0, n = 0; for (const [q, w] of [[b * nx + a, (1 - u) * (1 - t)], [b * nx + a + 1, u * (1 - t)], [(b + 1) * nx + a, (1 - u) * t], [(b + 1) * nx + a + 1, u * t]]) if (V[q] === V[q]) { s += w * V[q]; n += w; }
    return n ? s / n : null;
  };
  return {look, at, rest() { jobs = []; waiting.forEach(p => asked.delete(p)); waiting = []; turn++; }, clear() { this.rest(); clearTimeout(timer); timer = 0; view = null; }, free() { clearTimeout(timer); for (const w of crew) w.terminate(); crew = []; jobs = []; } };
}

// Elevation from the USGS 3DEP 1 arc-second files, the same ones the park scores are made from (scoring/dem.py). Each file covers
// one degree as a tiled GeoTIFF, so a spot needs only a block or two of it.
const URL1 = t => `https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/${t}/USGS_1_${t}.tif`;
const files = new Map(), blocks = new Map();
let canadian = false;
/** Canadian parks are scored on Canada's own elevation map (canada.js), because the USGS files are off by a lot there. The page says which it shows. */
export const setCanada = on => { canadian = !!on; };
export const inCanada = () => canadian;

export async function part(url, from, size) {
  const r = await fetch(url, {headers: {Range: `bytes=${from}-${from + size - 1}`}});
  if (r.status === 403 || r.status === 404) return null;      // no such file: open sea, or another country
  if (r.status !== 206) throw new Error(`${r.status} ${url}`);
  return r.arrayBuffer();
}
/** A piece that has to be there. A cut-off or missing answer would read as level ground at sea level, so it is asked for again, and then fails. */
export async function piece(url, from, size) {
  for (let i = 0; ; i++) {
    const b = await part(url, from, size).catch(e => { if (i > 1) throw e; return null; }); if (b?.byteLength === size) return b;
    if (i > 1) throw new Error(`incomplete: ${url}`);
    await new Promise(r => setTimeout(r, 400 * 2 ** i));
  }
}
export const keep = (map, key, most, make) => {
  if (!map.has(key)) { if (map.size >= most) map.delete(map.keys().next().value); const p = make(); map.set(key, p); p.catch(() => map.delete(key)); }
  return map.get(key);
};

/** What the file holds, full size first and then the smaller copies: {left, top, step (degrees), w, h, size (block edge), at, bytes}. */
const open = t => keep(files, t, 60, async () => {
  const b = await part(URL1(t), 0, 32768); if (!b) return null;
  const v = new DataView(b), le = v.getUint16(0) === 0x4949, u16 = p => v.getUint16(p, le), u32 = p => v.getUint32(p, le), levels = [];
  if (u16(2) !== 42) throw new Error('not a plain TIFF: ' + t);
  for (let p = u32(4); p; ) {
    const n = u16(p), tag = {};
    for (let i = 0; i < n; i++) {
      const e = p + 2 + 12 * i, type = u16(e + 2), k = u32(e + 4), size = {3: 2, 4: 4, 12: 8}[type]; if (!size) continue;
      const q = k * size > 4 ? u32(e + 8) : e + 8;
      tag[u16(e)] = Array.from({length: k}, (_, j) => size === 2 ? u16(q + 2 * j) : size === 4 ? u32(q + 4 * j) : v.getFloat64(q + 8 * j, le));
    }
    if (tag[259][0] !== 5 || tag[317]?.[0] !== 3 || tag[258][0] !== 32) throw new Error('unexpected format: ' + t);
    levels.push({w: tag[256][0], h: tag[257][0], size: tag[322][0], at: tag[324], bytes: tag[325], tie: tag[33922], scale: tag[33550]});
    p = u32(p + 2 + 12 * n);
  }
  const f = levels[0];
  return levels.map(l => ({...l, left: f.tie[3], top: f.tie[4], step: f.scale[0] * f.w / l.w}));
});

/** Undo TIFF's LZW packing. */
export function unpack(src, size) {
  const out = new Uint8Array(size), from = new Int32Array(4097), len = new Int32Array(4097); let n = 0, bits = 0, have = 0, wide = 9, next = 258, last = -1;
  for (let i = 0; n < size;) {
    while (have < wide && i < src.length) { bits = (bits << 8 | src[i++]) & 0xffffff; have += 8; }
    if (have < wide) break;
    const code = bits >> (have -= wide) & (1 << wide) - 1;
    if (code === 257) break;
    if (code === 256) { wide = 9; next = 258; last = -1; continue; }
    const start = n;
    if (last >= 0) { from[next] = last; len[next] = start - last + 1; next++; }      // the string before plus this one's first byte, which lands right after it
    if (code < 256) out[n++] = code; else { const f = from[code], l = len[code]; for (let k = 0; k < l; k++) out[n++] = out[f + k]; }
    last = start;
    if (next + 1 >= 1 << wide && wide < 12) wide++;
  }
  return out;
}

const block = (t, k, l, i) => keep(blocks, `${t}/${k}/${i}`, 24, async () => {
  const s = l.size, z = new Float32Array(s * s).fill(NaN); if (!l.bytes[i]) return z;
  const raw = unpack(new Uint8Array(await piece(URL1(t), l.at[i], l.bytes[i])), s * s * 4), four = new DataView(new ArrayBuffer(4));
  for (let y = 0; y < s; y++) {                 // every row was stored as differences between bytes, high bytes first
    const o = y * s * 4; for (let x = 1; x < 4 * s; x++) raw[o + x] += raw[o + x - 1];
    for (let x = 0; x < s; x++) { for (let b = 0; b < 4; b++) four.setUint8(b, raw[o + b * s + x]); const h = four.getFloat32(0); if (h > -500 && h < 9000) z[y * s + x] = h; }
  }
  return z;
});

/** Heights in meters at [latitude, longitude] points about `apart` meters from each other. NaN where there are none. */
export async function elevations(points, apart = 30, canada = canadian) {
  if (!canada) return usgs(points, apart);
  const Z = await (await import('./canada.js?v=2')).elevations(points, apart), gaps = Z.map((z, i) => i).filter(i => Number.isNaN(Z[i]) && points[i][0] < 50);
  if (gaps.length) (await usgs(gaps.map(i => points[i]), apart)).forEach((z, k) => { Z[gaps[k]] = z; });      // over the border
  return Z;
}

async function usgs(points, apart) {
  const name = (la, lo) => `n${String(Math.floor(la) + 1).padStart(2, '0')}w${String(-Math.floor(lo)).padStart(3, '0')}`;
  const T = new Map(await Promise.all([...new Set(points.map(([a, o]) => name(a, o)))].map(async t => [t, await open(t)]))), need = new Map(), at = [];
  for (const [la, lo] of points) {
    const t = name(la, lo), L = T.get(t); if (!L) { at.push(null); continue; }
    let k = 0; while (k < L.length - 1 && L[k + 1].step * 111320 <= apart) k++;
    const l = L[k], x = Math.max(0, (lo - l.left) / l.step - .5), y = Math.max(0, (l.top - la) / l.step - .5), i = Math.min(l.w - 2, Math.floor(x)), j = Math.min(l.h - 2, Math.floor(y));
    const four = [[i, j], [i + 1, j], [i, j + 1], [i + 1, j + 1]].map(([a, b]) => {
      const q = Math.floor(b / l.size) * Math.ceil(l.w / l.size) + Math.floor(a / l.size), key = `${t}/${k}/${q}`; if (!need.has(key)) need.set(key, [t, k, l, q]);
      return [key, b % l.size * l.size + a % l.size];
    });
    at.push([four, Math.min(1, x - i), Math.min(1, y - j)]);
  }
  const got = new Map(await Promise.all([...need].map(async ([key, a]) => [key, await block(...a)])));
  return at.map(p => {
    if (!p) return NaN; const [[a, b, c, d], u, v] = p, z = ([key, i]) => got.get(key)[i];
    return (z(a) * (1 - u) + z(b) * u) * (1 - v) + (z(c) * (1 - u) + z(d) * u) * v;
  });
}

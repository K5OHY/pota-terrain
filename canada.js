// Elevation from Canada's MRDEM-30, the bare-ground map the Canadian park scores are made from (scoring/dem.py). It is one 84 GB
// GeoTIFF, but it is tiled and has smaller copies inside, so a spot needs only a few pieces of it.
import {part, piece, keep, unpack} from './usgs.js?v=3';

const FILE = 'https://canelevation-dem.s3.ca-central-1.amazonaws.com/mrdem-30/mrdem-30-dtm.tif';
const SIZE = 512, LEFT = -2500020, TOP = 4000020, CELL = 30, PAGE = 512;      // block edge, corner and step in meters, index entries fetched at a time
const pages = new Map(), blocks = new Map(); let levels = null;

/** Canada Atlas Lambert (EPSG:3979): longitude and latitude to meters. */
const project = (() => {
  const RAD = Math.PI / 180, a = 6378137, f = 1 / 298.257222101, e = Math.sqrt(f * (2 - f));
  const m = p => Math.cos(p) / Math.sqrt(1 - (e * Math.sin(p)) ** 2);
  const t = p => Math.tan(Math.PI / 4 - p / 2) / ((1 - e * Math.sin(p)) / (1 + e * Math.sin(p))) ** (e / 2);
  const p1 = 49 * RAD, p2 = 77 * RAD, n = Math.log(m(p1) / m(p2)) / Math.log(t(p1) / t(p2)), F = a * m(p1) / (n * t(p1) ** n), r0 = F * t(p1) ** n;
  return (la, lo) => { const r = F * t(la * RAD) ** n, q = n * (lo + 95) * RAD; return [r * Math.sin(q), r0 - r * Math.cos(q)]; };
})();

/** The full map and its smaller copies: {w, h, step (meters), at, bytes: where their lists of blocks start}. */
const open = () => levels ??= (async () => {
  const v = new DataView(await part(FILE, 0, 16384)), long = p => Number(v.getBigUint64(p, true)), L = [];
  if (v.getUint16(0) !== 0x4949 || v.getUint16(2, true) !== 43) throw new Error('unexpected format: MRDEM');
  for (let p = long(8); p; ) {
    const n = long(p), tag = {};
    for (let i = 0; i < n; i++) {
      const e = p + 8 + 20 * i, type = v.getUint16(e + 2, true);
      tag[v.getUint16(e, true)] = long(e + 4) > 1 || type > 4 ? long(e + 12) : type === 3 ? v.getUint16(e + 12, true) : v.getUint32(e + 12, true);
    }
    if (tag[259] !== 5 || tag[317] !== 1 || tag[258] !== 32 || tag[322] !== SIZE) throw new Error('unexpected format: MRDEM');
    if (tag[256] > 2 * SIZE) L.push({w: tag[256], h: tag[257], at: tag[324], bytes: tag[325]});      // the smallest copies keep their lists inside the tag
    p = long(p + 8 + 20 * n);
  }
  return L.map(l => ({...l, sx: CELL * L[0].w / l.w, sy: CELL * L[0].h / l.h}));
})().catch(e => { levels = null; throw e; });

/** Entry i of a list of whole numbers in the file. */
const entry = async (start, i, wide) => {
  const k = Math.floor(i / PAGE), v = new DataView(await keep(pages, `${start}/${k}`, 200, () => piece(FILE, start + k * PAGE * wide, PAGE * wide)));
  return wide === 8 ? Number(v.getBigUint64(i % PAGE * 8, true)) : v.getUint32(i % PAGE * 4, true);
};

const block = (k, l, i) => keep(blocks, `${k}/${i}`, 24, async () => {
  const z = new Float32Array(SIZE * SIZE).fill(NaN), [at, bytes] = await Promise.all([entry(l.at, i, 8), entry(l.bytes, i, 4)]); if (!bytes) return z;
  const v = new DataView(unpack(new Uint8Array(await piece(FILE, at, bytes)), SIZE * SIZE * 4).buffer);
  for (let j = 0; j < z.length; j++) { const h = v.getFloat32(j * 4, true); if (h > -500 && h < 9000) z[j] = h; }
  return z;
});

/** Heights in meters at [latitude, longitude] points about `apart` meters from each other. NaN where the map has none. */
export async function elevations(points, apart = 30) {
  const L = await open(); let k = 0; while (k < L.length - 1 && L[k + 1].sx <= apart) k++;
  const l = L[k], across = Math.ceil(l.w / SIZE), need = new Map(), at = points.map(([la, lo]) => {
    const [x, y] = project(la, lo), c = (x - LEFT) / l.sx - .5, r = (TOP - y) / l.sy - .5, i = Math.floor(c), j = Math.floor(r);
    if (!(i >= 0 && j >= 0 && i < l.w - 1 && j < l.h - 1)) return null;
    return [[[i, j], [i + 1, j], [i, j + 1], [i + 1, j + 1]].map(([a, b]) => {
      const q = Math.floor(b / SIZE) * across + Math.floor(a / SIZE); need.set(q, 0); return [q, b % SIZE * SIZE + a % SIZE];
    }), c - i, r - j];
  });
  const got = new Map(await Promise.all([...need.keys()].map(async q => [q, await block(k, l, q)])));
  return at.map(p => {
    if (!p) return NaN; const [[a, b, c, d], u, v] = p, z = ([q, i]) => got.get(q)[i];
    return (z(a) * (1 - u) + z(b) * u) * (1 - v) + (z(c) * (1 - u) + z(d) * u) * v;
  });
}

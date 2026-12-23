// Whole-park scores (made by scoring/ground.py), shared by the map and the 3D view.

/** {nx, ny, bb: [W, S, E, N], own, n, e, d, b, E, D}, or null for a park that has none yet.
 * region: {url, i} adds X, the scores toward one DX region in half dB (from scoring/region.py). */
export async function ground(url, region) {
  if (region) {
    const [G, r] = await Promise.all([ground(url), fetch(region.url).catch(() => null)]); if (!G) return G;
    if (!r?.ok) return {...G, X: new Int8Array(G.nx * G.ny).fill(-128)};
    const b = await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer(), k = G.nx * G.ny;
    return {...G, X: new Int8Array(b, 6 + new Uint16Array(b, 0, 3)[2] + region.i * k, k)};
  }
  try {
    const r = await fetch(url); if (!r.ok) return null;
    const b = await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
    const [nx, ny, n] = new Uint16Array(b, 0, 3), k = nx * ny;
    return {nx, ny, ...JSON.parse(new TextDecoder().decode(new Uint8Array(b, 6, n))), E: new Int8Array(b, 6 + n, k), D: new Int8Array(b, 6 + n + k, k)};
  } catch { return null; }
}

/** The scores as a small picture, clear where nothing was scored. color(dB) gives 'rgb(r,g,b)'. */
export function shade(G, target, color) {
  const c = document.createElement('canvas'); c.width = G.nx; c.height = G.ny;
  const g = c.getContext('2d'), im = g.createImageData(G.nx, G.ny), seen = {};
  for (let i = 0; i < G.E.length; i++) {
    if ((G.X || G.E)[i] === -128) continue;
    const v = G.X ? 5 * G.X[i] : target === 'e' ? G.E[i] : target === 'd' ? G.D[i] : (G.E[i] + G.D[i]) / 2;
    im.data.set(seen[v] ??= [...color(v / 10).match(/\d+/g).map(Number), 255], 4 * i);
  }
  g.putImageData(im, 0, 0); return c;
}

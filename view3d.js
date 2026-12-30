// 3D view of one park: elevation from the public AWS terrain tiles, draped with the park's own picture,
// with its best spots, the spots to avoid, and its roads and trails colored by score.
import * as T from './lib/three.module.min.js';
import {OrbitControls} from './lib/OrbitControls.js';
import {LineSegments2} from './lib/LineSegments2.js';
import {LineSegmentsGeometry} from './lib/LineSegmentsGeometry.js';
import {LineMaterial} from './lib/LineMaterial.js';
import {ground, shade} from './ground.js';
import {quick} from './quick.js?v=5';
import {sharpen} from './sharp.js?v=3';
import {heights, picture, photo, photoAbroad, setCanada, ways} from './picture.js?v=10';

// Height points across and down, and the picture's width: the plain view, then the sharp one for phones and for bigger screens.
const PLAIN = [360, 230, 1440], PHONE = [721, 461, 2048], SHARP = [1081, 691, 2880];
const COARSE = {721: 2, 1081: 3};               // while the view moves, draw only every 2nd or 3rd height point, which has to land on the last one too
let light = false;                               // draw fewer triangles while moving: a phone always, a computer once it can't keep up
let less = 1;                                   // goes down, once and for all, on a computer that can't keep up: the share of the screen's pixels to draw, each way
let low = false;                                 // fast mode: the phones' lighter view on any screen
const phone = () => low || Math.min(screen.width, screen.height) < 600 || navigator.deviceMemory < 4;

/** Edges [W, S, E, N] of the park's picture. Older data has no `bb`, so work them out from the spots drawn on it. */
export function edges(p) {
  if (p.bb) return p.bb;
  const s = Object.values(p.m).flatMap(m => ['e', 'd', 'b', 'we', 'wd', 'wb'].map(k => m[k]));
  const fit = (u, v) => {                       // v = a + b u, least squares; null when the spots sit too close together
    const n = u.length, mu = u.reduce((a, b) => a + b) / n, mv = v.reduce((a, b) => a + b) / n;
    const d = u.reduce((a, x) => a + (x - mu) ** 2, 0);
    return d < 100 ? null : (b => [mv - b * mu, b])(u.reduce((a, x, i) => a + (x - mu) * (v[i] - mv), 0) / d);
  };
  const k = Math.cos(s[0].a * Math.PI / 180), h = p.mi / .621371 / 111.32;
  const X = fit(s.map(q => q.x), s.map(q => q.o)) || [s[0].o - s[0].x / 100 * h / k, h / k / 100];
  const Y = fit(s.map(q => q.y), s.map(q => q.a)) || [s[0].a + s[0].y / 100 * h * 460 / 720, -h * 460 / 720 / 100];
  return [X[0], Y[0] + 100 * Y[1], X[0] + 100 * X[1], Y[0]];
}

/** Colored dots, or null for an area scored before they were kept. */
async function dots(url) {
  if (!url) return null;
  try {
    const r = await fetch(url); if (!r.ok) return null;
    const b = await r.arrayBuffer(), n = b.byteLength / 7;
    return {n, x: new Uint16Array(b, 0, n), y: new Uint16Array(b, 2 * n, n), e: new Int8Array(b, 4 * n, n), d: new Int8Array(b, 5 * n, n), walk: new Uint8Array(b, 6 * n, n)};
  } catch { return null; }
}

/**
 * Draw the park into `box`. o: {park, dots, target ('e' US, 'd' DX, 'b' both, or a DX region such as 'EU'), color(dB) -> css, pins: [{a, o (latitude, longitude), text, kind}],
 * esri: take the satellite photo from Esri, not USGS. canada: take the heights from Canada's map. lines: their address (for picture.js). If the sharp view fails to load, it is a plainer one.
 * ground: where the whole-park scores are, names: the words for the best and worst ground}
 * aims: [{deg, text, line: true to draw it across the park}], the headings to mark. keep, foot: elements their labels stay clear of and above.
 * click(s): called with {a, o, m: elevation in meters, label: the pin's text if one was clicked, wait: true until e and d, the quick scores, are ready, out: true outside the park}.
 * sharp: called with {step: meters, share: 0 to 1} while finer colors are worked out for the ground in view (sharp.js); without it they stay as stored. sharper: start with them on. low: a lighter view, for slow computers.
 * Returns {height(k), clear(), free(), target({target, region, dots, any, aims, pins}): the same view scored toward somewhere else, land(): the land itself, for stl.js}.
 */
export async function open(box, o) {
  low = !!o.low; light ||= phone(); setCanada(o.canada);
  let G = o.ground && await ground(o.ground, o.region), B0 = edges(o.park), B = G ? G.bb : B0, k = Math.cos((B[1] + B[3]) / 2 * Math.PI / 180);
  const load = ([nx, ny, width], draw) => Promise.all([heights(B, nx, ny), draw(width)]), size0 = o.lines && (phone() ? PHONE : SHARP), D0 = dots(o.dots);
  const sharp = size0 && await load(size0, n => picture(o.lines, B0, n, !!G?.own, true)).catch(e => (console.error(e), null));
  const [H, sheet] = sharp || await load(PLAIN, n => picture(o.lines, B, n, !!G?.own)), [NX, NY, PW] = sharp ? size0 : PLAIN;
  const wide = (B[2] - B[0]) * 111320 * k, w = 100, dep = w * (B[3] - B[1]) / ((B[2] - B[0]) * k), unit = w / wide;
  let lo = Infinity, hi = -Infinity; for (const h of H) { lo = Math.min(lo, h); hi = Math.max(hi, h); }
  const close = o.sharp ? Math.min(1, 900 * unit) : 1;      // under 1 in a very wide park with finer colors: how much closer the camera may come
  let D = await D0;
  const auto = Math.min(4, Math.max(1, 10 / Math.max((hi - lo) * unit, .01)));
  const at = (x, y) => {                        // height in scene units at a fraction of the picture
    const u = Math.min(1, Math.max(0, x)) * (NX - 1), v = Math.min(1, Math.max(0, y)) * (NY - 1), i = Math.min(NX - 2, Math.floor(u)), j = Math.min(NY - 2, Math.floor(v)), a = u - i, b = v - j, q = j * NX + i;
    return (((H[q] * (1 - a) + H[q + 1] * a) * (1 - b) + (H[q + NX] * (1 - a) + H[q + NX + 1] * a) * b) - lo) * unit;
  };

  // How high the camera has to stay: a smooth sheet over the hills, sloping off outside the block, so that it never goes through the ground.
  const FX = 64, FY = Math.max(8, Math.round(FX * dep / w)), top = new Float32Array(FX * FY), over = new Float32Array(FX * FY);
  const around = (src, i, j, n, f) => { for (let b = Math.max(0, j - n); b <= Math.min(FY - 1, j + n); b++) for (let a = Math.max(0, i - n); a <= Math.min(FX - 1, i + n); a++) f(src[b * FX + a]); };
  for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) { const q = Math.round(j / (NY - 1) * (FY - 1)) * FX + Math.round(i / (NX - 1) * (FX - 1)); top[q] = Math.max(top[q], (H[j * NX + i] - lo) * unit); }
  const most = top.map((_, q) => { let m = 0; around(top, q % FX, Math.floor(q / FX), 2, h => { m = Math.max(m, h); }); return m; });
  for (let q = 0; q < over.length; q++) { let sum = 0, n = 0; around(most, q % FX, Math.floor(q / FX), 1, h => { sum += h; n++; }); over[q] = sum / n; }
  const floor = (X, Z) => {
    const u = Math.min(1, Math.max(0, X / w + .5)) * (FX - 1), v = Math.min(1, Math.max(0, Z / dep + .5)) * (FY - 1), i = Math.min(FX - 2, Math.floor(u)), j = Math.min(FY - 2, Math.floor(v)), a = u - i, b = v - j, q = j * FX + i;
    const out = Math.hypot(Math.max(0, Math.abs(X) - w / 2), Math.max(0, Math.abs(Z) - dep / 2));
    return ((over[q] * (1 - a) + over[q + 1] * a) * (1 - b) + (over[q + FX] * (1 - a) + over[q + FX + 1] * a) * b) * ex + 1.5 * close - 1.5 * out;
  };

  const R = new T.WebGLRenderer({antialias: true, powerPreference: 'high-performance'}); box.append(R.domElement);
  const scene = new T.Scene(), cam = new T.PerspectiveCamera(42, 1, .5 * close, 1000), ctl = new OrbitControls(cam, R.domElement);
  scene.background = new T.Color('#0e151c'); 
  const dome = new T.HemisphereLight('#dfeaf2', '#39424a', 2.1); scene.add(dome); const sun = new T.DirectionalLight('#fff1d8', 2.2); sun.position.set(60, 70, -50); scene.add(sun);
  ctl.maxPolarAngle = 1.5; ctl.minDistance = 8 * close; ctl.enableDamping = true;
  // As in most 3D programs, holding the wheel down slides the view, like the right button. Arrow keys slide it too once the map was clicked, with Shift they turn it, and + and - zoom.
  ctl.mouseButtons.MIDDLE = T.MOUSE.PAN; R.domElement.addEventListener('mousedown', e => { if (e.button === 1) e.preventDefault(); });
  R.domElement.tabIndex = 0; R.domElement.style.outline = 'none'; R.domElement.setAttribute('aria-label', 'The park in 3D. Arrow keys slide it, Shift with arrow keys turns it, plus and minus zoom.'); ctl.keyPanSpeed = ctl.keyRotateSpeed = 25; ctl.listenToKeyEvents(R.domElement);

  const c = document.createElement('canvas'); let tint = G && shade(G, o.target, o.color); c.width = PW; c.height = Math.round(PW * 460 / 720);
  let sky = null, colored = true;                // sky: the satellite photo, while that is the look
  let trails = null, board = null;               // trails, camps and peaks (trails.js), while they are shown
  let scored = !G, roads = null, bare = null;    // scored: roads and trails are colored by score; roads: their lines; bare: the land without them
  const near = {fineMap: {value: null}, roughMap: {value: null}, fineAt: {value: new T.Vector4()}, fineSize: {value: new T.Vector2(1, 1)}, fineOn: {value: 0}};
  let sharper = !!(o.sharp && o.sharper);        // the finer colors are switched on
  const blend = () => { near.fineOn.value = colored && sharper && near.fineMap.value ? sky ? .5 : .75 : 0; };
  const paint = (on = colored) => {             // the park's picture, with the ground scores over it. Roads and trails are lines on the land instead (colorRoads), unless they didn't load
    colored = on; const only = !!roads, page = only && sheet.plain ? bare ??= sheet.plain() : sheet;
    blend(); const g = c.getContext('2d'); g.imageSmoothingQuality = 'high'; g.globalAlpha = 1;
    if (sky) { g.drawImage(sky, 0, 0, c.width, c.height); if (on && tint) { g.globalAlpha = .5; g.drawImage(tint, 0, 0, c.width, c.height); } g.globalAlpha = .8; sheet.lines?.(g, only); g.globalAlpha = 1; return; }
    g.drawImage(page, 0, 0, c.width, c.height); if (only) sheet.lines?.(g, true);
    if (on && tint) { g.globalAlpha = .75; g.drawImage(tint, 0, 0, c.width, c.height); g.globalAlpha = .7; sheet.lines?.(g, only); g.globalAlpha = 1; }
  };
  const put = (lon, lat) => [(lon - B[0]) / (B[2] - B[0]), (B[3] - lat) / (B[3] - B[1])];
  paint(true);
  const tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = Math.min(sharp ? 4 : 16, R.capabilities.getMaxAnisotropy());
  // The finer colors of the ground in view take the place of the stored ones when the land is drawn: the picture, less the stored color on it, with the finer color on top.
  const small = src => { const t = new T.CanvasTexture(src); t.flipY = false; t.generateMipmaps = false; t.minFilter = T.LinearFilter; t.premultiplyAlpha = true; return t; };
  const skin = new T.MeshLambertMaterial({map: tex, polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2});
  if (o.sharp && G) skin.onBeforeCompile = s => {
    Object.assign(s.uniforms, near);
    s.fragmentShader = `uniform sampler2D fineMap, roughMap; uniform vec4 fineAt; uniform vec2 fineSize; uniform float fineOn;\n` + s.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>
      vec2 place = vec2(vMapUv.x, 1. - vMapUv.y), part = (place - fineAt.xy) / (fineAt.zw - fineAt.xy);
      if (fineOn > 0. && part.x >= 0. && part.y >= 0. && part.x <= 1. && part.y <= 1.) {
        vec4 fine = texture2D(fineMap, (part * (fineSize - 1.) + .5) / fineSize) * fineOn, rough = texture2D(roughMap, place) * fineOn;
        vec3 c = mix(diffuseColor.rgb * 12.92, 1.055 * pow(diffuseColor.rgb, vec3(1. / 2.4)) - .055, step(.0031308, diffuseColor.rgb));
        c = clamp((c - rough.rgb) / (1. - rough.a), 0., 1.) * (1. - fine.a) + fine.rgb;
        diffuseColor.rgb = mix(c / 12.92, pow((c + .055) / 1.055, vec3(2.4)), step(.04045, c));
      }`);
  };
  const land = new T.Group(); scene.add(land);  // scaled in y for the height slider
  const geo = new T.PlaneGeometry(w, dep, NX - 1, NY - 1); geo.rotateX(-Math.PI / 2); const P = geo.attributes.position;
  for (let i = 0; i < P.count; i++) P.setY(i, (H[i] - lo) * unit); geo.computeVertexNormals();
  land.add(new T.Mesh(geo, skin));
  const full = geo.index, step = COARSE[NX], few = []; let fewer = full;
  if (step) {                                   // the same points and shading, fewer triangles
    for (let j = 0; j < NY - 1; j += step) for (let i = 0; i < NX - 1; i += step) { const a = j * NX + i, b = a + step * NX; few.push(a, b, a + step, b, b + step, a + step); }
    fewer = new T.BufferAttribute(new Uint32Array(few), 1);
  }
  const rim = [], wall = (i, j) => { const q = j * NX + i, x = P.getX(q), z = P.getZ(q); rim.push([x, P.getY(q), z]); };      // the cut edge of the block
  for (let i = 0; i < NX; i++) wall(i, NY - 1); for (let j = NY - 1; j >= 0; j--) wall(NX - 1, j); for (let i = NX - 1; i >= 0; i--) wall(i, 0); for (let j = 0; j < NY; j++) wall(0, j);
  const side = [], ix = []; rim.forEach(([x, y, z], i) => { side.push(x, y, z, x, -1.5 / auto, z); if (i) ix.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i, 2 * i - 1, 2 * i + 1); });
  const sg = new T.BufferGeometry(); sg.setAttribute('position', new T.Float32BufferAttribute(side, 3)); sg.setIndex(ix);
  land.add(new T.Mesh(sg, new T.MeshBasicMaterial({color: '#1d2a35', side: T.DoubleSide})));

  let ex = 1;
  let laid = [], tints = [];                     // the trails, and the colored roads and trails, on the land
  const cell = Math.max(w / (NX - 1), dep / (NY - 1));
  const lay = (to, line) => {                    // a line on the land, added to `to` as pairs of points
    let last = null, x0, y0;
    const step = (x, y) => { const p = x >= 0 && x <= 1 && y >= 0 && y <= 1 ? [(x - .5) * w, at(x, y), (y - .5) * dep] : null; if (p && last) to.push(...last, ...p); last = p; };
    line.forEach(([la, lo], i) => {
      const [x, y] = put(lo, la), n = i ? Math.min(400, Math.max(1, Math.ceil(Math.hypot((x - x0) * w, (y - y0) * dep) / cell))) : 1;
      for (let j = i ? 1 : n; j <= n; j++) step(i ? x0 + (x - x0) * j / n : x, i ? y0 + (y - y0) * j / n : y);
      x0 = x; y0 = y;
    });
    return to;
  };
  let fineness = 1;                              // under 1 where the roads are so dense that they would run together
  const wire = (into, pts, width, color, order, opacity = 1) => {      // as thin close up as far away
    if (!pts.length) return; if (into === tints) { width *= .5 + .5 * fineness; if (opacity < 1) opacity *= fineness; } if (box.clientWidth < 600) width *= .65;
    const l = new LineSegments2(new LineSegmentsGeometry().setPositions(pts), new LineMaterial({color, linewidth: width, opacity, transparent: true, depthWrite: false, fog: true}));
    l.renderOrder = order; l.frustumCulled = false; l.position.y = .06 / ex; land.add(l); into.push(l);
  };
  const unwire = list => { for (const l of list.splice(0)) { land.remove(l); l.geometry.dispose(); l.material.dispose(); } };
  const trailed = () => {                        // trails in their own colors; while roads and trails are scored, those colors stand in for them
    unwire(laid); if (!trails || scored) return;
    const P = {true: [], false: []}; for (const t of trails.data.trails) lay(P[t.track], t.line);
    [[true, 2.4, '#0a1218'], [false, 3.2, '#0a1218'], [true, 1.1, '#e3c08f'], [false, 1.6, '#ffe45c']].forEach(([track, width, color], i) => wire(laid, P[track], width, color, i + 1));
  };
  /** The score at a place in tenths of a dB, or null: of the ground there, blended between its points like the colors on the land, so that a road
   * matches the ground it crosses. Where the ground has no score, of a scored place on the road close by. Those come from the quick formula, which is further off. */
  const scorer = () => {
    const far = Math.max(60, G ? (B[2] - B[0]) * 111320 * k / G.nx / 2 : 250), X = (B0[2] - B0[0]) * 111320 * k, Y = (B0[3] - B0[1]) * 111320, near = new Map();
    if (D?.n && o.dots) for (let i = 0; i < D.n; i++) { const x = D.x[i] / 65535 * X, y = D.y[i] / 65535 * Y, key = Math.floor(x / far) + ',' + Math.floor(y / far); (near.get(key) || near.set(key, []).get(key)).push([x, y, o.target === 'e' ? D.e[i] : o.target === 'd' ? D.d[i] : (D.e[i] + D.d[i]) / 2]); }
    const point = (i, j) => {
      const q = i < 0 || j < 0 || i >= G.nx || j >= G.ny ? -1 : j * G.nx + i;
      return q < 0 || (G.X || G.E)[q] === -128 ? null : G.X ? 5 * G.X[q] : o.target === 'e' ? G.E[q] : o.target === 'd' ? G.D[q] : (G.E[q] + G.D[q]) / 2;
    };
    const ground = (la, lo) => {
      const [u, t] = put(lo, la); if (u < 0 || u > 1 || t < 0 || t > 1) return null;
      const x = u * G.nx - .5, y = t * G.ny - .5, i = Math.floor(x), j = Math.floor(y); let all = 0, v = 0;
      for (const [a, b] of [[0, 0], [1, 0], [0, 1], [1, 1]]) { const s = point(i + a, j + b), q = Math.abs(1 - a - x + i) * Math.abs(1 - b - y + j); if (s !== null) { v += q * s; all += q; } }
      return all ? v / all : null;
    };
    return Object.assign((la, lo) => {
      const g = (sharper ? fine?.at(la, lo) : null) ?? (G ? ground(la, lo) : null); if (g !== null) return g;
      const x = (lo - B0[0]) / (B0[2] - B0[0]) * X, y = (B0[3] - la) / (B0[3] - B0[1]) * Y, a = Math.floor(x / far), b = Math.floor(y / far); let best = far, v = null;
      if (near.size) for (let i = a - 1; i <= a + 1; i++) for (let j = b - 1; j <= b + 1; j++) for (const q of near.get(i + ',' + j) || []) { const m = Math.hypot(q[0] - x, q[1] - y); if (m < best) { best = m; v = q[2]; } }
      return v;
    }, {ground});
  };
  const colorRoads = () => {
    unwire(tints); if (!roads) return;
    if (!scored) {                               // plain: roads white, trails gray unless the trail map is shown
      const P = {true: [], false: []}; for (const q of roads) if (q.road || !trails) lay(P[q.road], q.line);
      wire(tints, P.false, 1.2, '#96a596', 0, .9); wire(tints, P.true, 1.5, '#e1e6e8', 0, .8); return;
    }
    const v = scorer(), step = Math.max(30, wide / 1500), bands = new Map(), ky = 111320, kx = ky * k;
    for (const {line} of roads) {
      let now, run = null;
      const add = (la, lo) => {
        const s = v(la, lo), b = s === null ? null : Math.round(s / 10); run?.push([la, lo]);      // the last piece reaches to here
        if (b !== now) { now = b; run = [[la, lo]]; (bands.get(b) || bands.set(b, []).get(b)).push(run); }
      };
      line.forEach(([la, lo], i) => {
        if (!i) return add(la, lo);
        const [a, c] = line[i - 1], n = Math.min(400, Math.max(1, Math.ceil(Math.hypot((la - a) * ky, (lo - c) * kx) / step)));
        for (let j = 1; j <= n; j++) add(a + (la - a) * j / n, c + (lo - c) * j / n);
      });
    }
    const P = [...bands].map(([b, list]) => [b, list.reduce(lay, [])]);
    for (const [b, pts] of P) if (b === null) wire(tints, pts, 1.2, '#cfd8dd', 10, .55); else wire(tints, pts, 5, '#0a1218', 11);
    for (const [b, pts] of P) if (b !== null) wire(tints, pts, 3, o.color(b), 12);
  };

  let fine = null, coarse = null;                // the finer colors of the ground in view (sharp.js), and the stored score of a place
  const finer = () => {                          // once the view stands still
    if (!fine || !colored || !sharper) return;
    const eye = cam.position, tops = [], dir = new T.Vector3(), hit = (x, y) => {      // where a line of sight meets the land, as fractions of the picture
      dir.set(x, y, .5).unproject(cam).sub(eye).normalize(); let t = 0, was = 0;
      for (let i = 0; i < 400 && t < far * 5; i++) {
        const X = eye.x + dir.x * t, Z = eye.z + dir.z * t, u = X / w + .5, v = Z / dep + .5, up = eye.y + dir.y * t - (u >= 0 && u <= 1 && v >= 0 && v <= 1 ? at(u, v) * ex : -1.5);
        if (up <= 0) { const m = (t + was) / 2; return [(eye.x + dir.x * m) / w + .5, (eye.z + dir.z * m) / dep + .5, m]; } was = t; t += Math.max(.05, t * .004, up * .4);
      }
      return null;
    };
    const mid = hit(0, -.1) || hit(0, -.5); if (!mid) return; for (let i = -1; i <= 1; i += .25) for (let j = -1; j <= 1; j += .25) { const p = hit(i, j); if (p && p[2] < mid[2] * 2) tops.push(p); }
    const edge = (f, k) => Math.min(1, Math.max(0, f(...tops.map(p => p[k])))), all = [edge(Math.min, 0), edge(Math.min, 1), edge(Math.max, 0), edge(Math.max, 1)];
    if (tops.length && all[2] > all[0] && all[3] > all[1] && !fine.look(all, mid, o.target)) { fine.rest(); o.sharp({step: 0, share: 1}); }
  };
  const rough = () => {                          // the stored colors changed: the finer ones of before go
    if (!o.sharp || !G) return; fine?.clear(); near.fineMap.value?.dispose(); near.fineMap.value = null; near.roughMap.value?.dispose(); near.roughMap.value = small(tint); blend(); coarse = scorer().ground;
    fine ??= sharpen({box: B, outline: sheet.outline, canada: o.canada, apart: (B[3] - B[1]) / G.ny * 111320, color: o.color, coarse: (la, lo) => coarse(la, lo), say: o.sharp, show({data, nx, ny, at, done}) {
      const old = near.fineMap.value, t = near.fineMap.value = new T.DataTexture(data, nx, ny); t.minFilter = t.magFilter = T.LinearFilter; t.needsUpdate = true; old?.dispose();      // clear is all zeros, as the shader wants it
      near.fineSize.value.set(nx, ny); near.fineAt.value.set(...at); blend(); redraw(); if (done && scored) colorRoads();
    }});
  }; rough();

  const pinned = () => {
    const pins = o.pins.filter(p => p.o > B[0] && p.o < B[2] && p.a > B[1] && p.a < B[3]).map(p => ({...p}));      // a salt water spot can lie off the edge of a park's close-up
    if (G) (G[o.target] || (o.any ? [o.any] : [])).forEach(([a, l, v], i) => {      // best and worst ground; where a road spot is there too, or close by and as good (as in index.html), say so on its label
      const same = pins.find(p => p.kind !== 'sea' && (i ? p.kind === 'avoid' : p.kind !== 'avoid') && Math.hypot((p.a - a) * 111320, (p.o - l) * 111320 * k) < 40 && Math.abs(p.v - v) <= 1);
      if (same) same.text = same.text.replace(/ (?=\S+ dB$)/, i ? ', worst anywhere ' : ', best anywhere ');
      else pins.push({a, o: l, kind: i ? 'low' : 'top', text: `${i ? 'Worst' : 'Best'} anywhere ${o.db(v)} dB`});
    });
    return pins;
  };
  let pins = pinned();
  const COL = {car: '#f0a63a', foot: '#5ec8d8', avoid: '#e0385c', top: '#ffffff', low: '#ffffff', sea: '#4f9fee', here: '#7dff9b', a: '#d38cff', b: '#5ec8d8'}, mark = p => {
    const [x, y] = put(p.o, p.a), g = new T.Group(), color = COL[p.kind], y0 = at(x, y);
    const ring = new T.Mesh(new T.RingGeometry(1.1, 1.7, 40), new T.MeshBasicMaterial({color, side: T.DoubleSide, transparent: true, opacity: .9, depthTest: false})); ring.rotation.x = -Math.PI / 2;
    const pole = new T.Mesh(new T.CylinderGeometry(.13, .13, 9, 8), new T.MeshBasicMaterial({color})); pole.position.y = 4.5;
    g.add(ring, pole); g.position.set((x - .5) * w, 0, (y - .5) * dep); scene.add(g);
    const el = document.createElement('b'); el.className = 'tag ' + p.kind; el.textContent = p.text; box.append(el);
    return {g, el, y0, p};
  }, marks = pins.map(mark);
  let due = 3; const redraw = () => { due = 3; };      // frames still to draw though the view stands still
  let high = []; const height = v => { redraw(); ex = v; land.scale.y = v; for (const m of marks) m.g.position.y = m.y0 * v + .15; for (const l of [...laid, ...tints]) l.position.y = .06 / v; for (const a of high) a.rise(v); };
  height(auto);
  const tall = (hi - lo) * unit * auto, fov = box.clientWidth < box.clientHeight ? 60 : 42;      // start with the whole block in view
  const far = (w / 2) / (Math.tan(fov * Math.PI / 360) * Math.max(.4, box.clientWidth / box.clientHeight)) * 1.02 + dep * .2 + tall * .5;
  ctl.target.set(0, tall * .4, 0); cam.position.set(0, tall * .4 + far * .57, far * .82); scene.fog = new T.Fog('#0e151c', far * 1.7, far * 4); ctl.maxDistance = far * 2.2;

  let BW = 1, BH = 1;                             // the view's size, kept because asking the page for it in every frame is slow
  // A new size empties the canvas, so it is drawn again at once: left for the next frame, the land would blink out.
  const size = () => { redraw(); const a = box.clientWidth, b = box.clientHeight; R.setPixelRatio(Math.min(low ? 1 : 2, devicePixelRatio, Math.sqrt(4e6 / Math.max(1, a * b))) * less); R.setSize(a, b); BW = a; BH = b; cam.aspect = a / b; cam.fov = a < b ? 60 : 42; cam.updateProjectionMatrix(); R.render(scene, cam); }, ro = new ResizeObserver(size); ro.observe(box); size();
  const v = new T.Vector3(); let live = true;
  
  const sides = [['N', 0, -1], ['E', 1, 0], ['S', 0, 1], ['W', -1, 0]].map(([t, x, z]) => {      // letters on the ground at the block's edges
    const el = document.createElement('b'); el.className = 'side' + (t === 'N' ? ' n' : ''); el.textContent = t; box.append(el);
    return {el, at: new T.Vector3(x * (w / 2 + 4), 0, z * (dep / 2 + 4))};
  });
  // Which way the targets lie. A single target gets a solid, level arrow on the best spot's pole, clear of the land under it;
  // several get a short one each at the edge of the block.
  const arrows = () => { const from = pins.find(p => p.kind === 'car' || p.kind === 'foot') || pins[0]; return (o.aims || []).map(({deg, text, line}) => {
    const s = Math.sin(deg * Math.PI / 180), c = -Math.cos(deg * Math.PI / 180), one = line && from, start = one ? put(from.o, from.a) : [.5, .5], long = one ? 24 : 8;
    let x0 = (start[0] - .5) * w, z0 = (start[1] - .5) * dep;
    if (!one) { const t = 1.5 + Math.min(w / 2 / Math.abs(s || 1e-9), dep / 2 / Math.abs(c || 1e-9)); x0 = s * t; z0 = c * t; }
    const g = new T.Group(), part = (geo, y) => {
      for (const edge of [0, .16]) {            // a dark copy, a little larger and inside out, makes the outline
        const m = new T.Mesh(geo(edge), edge ? new T.MeshBasicMaterial({color: '#0b1219', side: T.BackSide}) : new T.MeshLambertMaterial({color: '#f0a63a', emissive: '#7a4a08'}));
        m.position.y = y; g.add(m);
      }
    };
    part(e => new T.CylinderGeometry(.4 + e, .4 + e, long - 4 + 2 * e, 20), (long - 4) / 2); part(e => new T.ConeGeometry(1.4 + 2 * e, 4 + 3 * e, 28), long - 2);
    g.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), new T.Vector3(s, 0, c)); scene.add(g);
    const stem = one && new T.Mesh(new T.CylinderGeometry(.13, .13, 1, 8), new T.MeshBasicMaterial({color: '#f0a63a'})); if (stem) scene.add(stem);
    const el = document.createElement('b'); el.className = 'tag aim'; el.textContent = text; if (one || box.clientWidth > 600) box.append(el);     // on a phone the world map names them
    const a = {g, el, stem, at: new T.Vector3(), tail: new T.Vector3(), rise(v) {
      let y = 1.2;
      if (one) { const base = at(...start) * v; y = base + 5; for (let d = 0; d <= long + 2; d++) { const X = (x0 + s * d) / w + .5, Z = (z0 + c * d) / dep + .5; if (X >= 0 && X <= 1 && Z >= 0 && Z <= 1) y = Math.max(y, at(X, Z) * v + 2); }
        stem.scale.y = y - base; stem.position.set(x0, (y + base) / 2, z0); }
      g.position.set(x0, y, z0); a.at.set(x0 + s * (long + .8), y, z0 + c * (long + .8)); a.tail.set(x0, y, z0);
    }};
    a.rise(ex); return a;
  }); }; let aims = high = arrows();
  // The mouse wheel moves in notches, so the view glides to where they add up to. Pinching and the rest are left to the controls.
  let zoom = 0, held = 0; const off = new T.Vector3();
  R.domElement.addEventListener('wheel', e => {
    e.preventDefault(); e.stopImmediatePropagation(); if (held) return;
    const d = e.deltaY * (e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? 500 : 1); zoom = Math.max(-1.5, Math.min(1.5, zoom + Math.max(-240, Math.min(240, d)) * (e.ctrlKey ? .01 : .0007)));
  }, {passive: false, capture: true});
  R.domElement.addEventListener('keydown', e => { const d = {'+': -1, '=': -1, '-': 1, '_': 1}[e.key]; if (d && !e.ctrlKey && !e.metaKey) { e.preventDefault(); zoom = Math.max(-1.5, Math.min(1.5, zoom + d * .17)); redraw(); } });
  const press = () => { held++; }, lift = () => { held = Math.max(0, held - 1); };
  R.domElement.addEventListener('pointerdown', press); for (const t of ['pointerup', 'pointercancel']) addEventListener(t, lift);
  // Full detail when the view stands still, fewer triangles from the first move until it is let go and has settled, and nothing drawn when nothing changed.
  // A graphics chip that is nearly busy skips pictures on the screen though the page still counts 60 a second, so its own time is measured too, now and then.
  const gl = R.getContext(), timer = gl.getExtension('EXT_disjoint_timer_query_webgl2'); let query = null, asked = false, turnN = 0; const chip = [];
  const lighten = () => { if (!light) { light = true; if (moving) geo.setIndex(fewer); } else if (less > .6) { less *= .75; size(); } else return; chip.length = 0; };
  const drawn = () => {
    const ask = timer && moving && !asked && turnN++ % 6 === 0; if (ask) gl.beginQuery(timer.TIME_ELAPSED_EXT, query ??= gl.createQuery());
    R.render(scene, cam);
    if (ask) { gl.endQuery(timer.TIME_ELAPSED_EXT); asked = true; }
    else if (asked && gl.getQueryParameter(query, gl.QUERY_RESULT_AVAILABLE)) {
      asked = false; if (gl.getParameter(timer.GPU_DISJOINT_EXT)) return;
      chip.push(gl.getQueryParameter(query, gl.QUERY_RESULT) / 1e6); if (chip.length > 9) chip.shift();
      if (chip.length > 8 && [...chip].sort((a, b) => a - b)[4] > 7) lighten();
    }
  };
  const seen = new T.Matrix4(); let moving = false, last = 0, moved = 0, n = 0, late = 0, map, foot; const gaps = [];
  const differs = most => cam.matrixWorld.elements.some((e, i) => Math.abs(e - seen.elements[i]) > (i > 11 ? 60 : 1) * most);
  const frame = now => {
    if (!live) return; requestAnimationFrame(frame);
    const gap = Math.max(1, now - last), part = r => 1 - r ** Math.min(12, gap / 16.7); last = now; ctl.dampingFactor = part(.88);      // glide for the same time at any speed
    if (zoom) { const z = Math.abs(zoom) < .0005 ? zoom : zoom * part(.82); zoom -= z; off.copy(cam.position).sub(ctl.target); off.setLength(Math.min(ctl.maxDistance, Math.max(ctl.minDistance, off.length() * Math.exp(z)))).add(ctl.target);
      if (z < 0 && off.y < floor(off.x, off.z)) zoom = 0; else cam.position.copy(off); }      // close enough: the ground is in the way
    ctl.update(); const least = floor(cam.position.x, cam.position.z); if (cam.position.y < least) { cam.position.y = least; cam.lookAt(ctl.target); } cam.updateMatrixWorld();
    const still = !differs(1e-7), going = differs(3e-6 * Math.min(100, gap)); seen.copy(cam.matrixWorld);
    if (going) {
      moved = now;
      if (!moving) { moving = true; n = late = 0; if (light) geo.setIndex(fewer); }
      else if (gap < 500 && document.hasFocus()) {      // frames under about 40 a second, most of the time: fewer pixels from here on
        n++; if (gap > 25) late++; if (gaps.push(gap) > 240) gaps.shift();
        if (n >= 30) { if (late > 15) lighten(); n = late = 0; }
      }
    } else if (moving && !held && now - moved > 350) { moving = false; geo.setIndex(full); redraw(); finer(); }
    if (still && --due < 0) return;
    if (still && due === 2 || !foot) { map = o.keep?.getBoundingClientRect(); foot = o.foot?.getBoundingClientRect().top || BH; for (const m of marks) m.wide = m.el.offsetWidth; for (const s of aims) s.half = s.el.offsetWidth / 2 + 8; }
    for (const {g} of marks) { const t = Math.min(1, cam.position.distanceTo(g.position) / 45); g.scale.set(t, 1, t); }      // up close, poles and arrows get thinner instead of filling the screen
    for (const {g} of aims) { const t = Math.min(1, cam.position.distanceTo(g.position) / 45); g.scale.set(t, 1, t); }
    drawn();
    o.turn?.((Math.atan2(ctl.target.x - cam.position.x, cam.position.z - ctl.target.z) * 180 / Math.PI + 360) % 360);
    for (const s of sides) { v.copy(s.at).project(cam); s.el.hidden = v.z > 1; s.el.style.transform = `translate(-50%,-50%) translate(${(v.x + 1) / 2 * BW}px,${(1 - v.y) / 2 * BH}px)`; }
    const put_ = [], ease = (s, x, y, X, Y) => {     // a label that has to make room slides there instead of jumping; X, Y is the point it belongs to
      const f = s.off && !s.el.hidden ? part(.82) : 1, [a, b] = s.off || [0, 0]; s.off = [a + (x - X - a) * f, b + (y - Y - b) * f];
      if (Math.abs(x - X - s.off[0]) + Math.abs(y - Y - s.off[1]) > .5) due = Math.max(due, 1); else s.off = [x - X, y - Y]; return [X + s.off[0], Y + s.off[1]];
    };
    for (const m of marks.map(m => { v.copy(m.g.position); v.y += 9; v.project(cam); return {m, x: (v.x + 1) / 2 * BW, y: (1 - v.y) / 2 * BH, z: v.z}; })) {
      const Y = m.y; for (const q of put_) if (Math.abs(q.x - m.x) < 118 && Math.abs(q.y - m.y) < 28) m.y = q.y - 30;       // keep labels off each other
      m.y = Math.max(m.y, BW < 600 || BH < 520 ? 64 : 104); m.x = Math.min(BW - 74, Math.max(74, m.x)); put_.push(m); const [px, py] = ease(m.m, m.x, m.y, m.x, Y); m.m.el.hidden = m.z > 1; m.m.el.style.transform = `translate(-50%,-100%) translate(${px}px,${py}px)`;
    }
    const put2 = board ? put_.map(m => [m.x, m.y, (m.m.wide || 120) / 2, 28]) : null;
    board?.place(({p}) => {                      // signs of trails and camps give way to the scores' labels
      const [x, y] = put(p.lon, p.lat); if (x < 0 || x > 1 || y < 0 || y > 1) return null; v.set((x - .5) * w, at(x, y) * ex, (y - .5) * dep).project(cam);
      const X = (v.x + 1) / 2 * BW, Y = (1 - v.y) / 2 * BH; return v.z > 1 || X < 0 || X > BW || Y < 70 || Y > foot || map && X > map.left - 40 && Y > map.top - 10 && Y < map.bottom + 30 ? null : {x: X, y: Y - 3};
    }, put2);
    for (const s of aims) {                      // these labels stay on the screen, above the controls, and off the world map and the other labels
      v.copy(s.tail).project(cam); const tx = (v.x + 1) / 2 * BW, ty = (1 - v.y) / 2 * BH, tz = v.z;
      v.copy(s.at).project(cam); s.el.hidden = v.z > 1 || Math.abs(v.x) > 1.4 || Math.abs(v.y) > 1.15; const half = s.half > 8 ? s.half : s.half = s.el.offsetWidth / 2 + 8;
      let x = (v.x + 1) / 2 * BW, y = (1 - v.y) / 2 * BH, a = x - tx, b = y - ty; const l = Math.hypot(a, b), X = x, Y = y;
      if (tz > 1 || l < 8) { a = 0; b = 1; } else { a /= l; b /= l; }      // just past the point, on the arrow's own line
      const past = Math.min(half / Math.max(Math.abs(a), .01), 20 / Math.max(Math.abs(b), .01)); x += a * past; y = Math.max(96, Math.min(foot - 20, y + b * past));
      const fit = () => { x = Math.max(half, Math.min((map && y > map.top - 20 && y < map.bottom + 20 ? map.left - 8 : BW) - half, x)); }; fit();
      for (const q of [...put_].sort((a, b) => a.y - b.y)) if (Math.abs(q.x - x) < half + (q.m.wide ||= q.m.el.offsetWidth) / 2 && Math.abs(q.y - 13 - y) < 28) y = q.y + 16;
      fit();
      [x, y] = ease(s, x, y, X, Y); x = Math.max(half, Math.min(BW - half, x)); s.el.style.transform = `translate(-50%,-50%) translate(${x}px,${y}px)`;
    }
  };
  requestAnimationFrame(frame);

  // A click, not a drag: on a label it picks that spot, on the ground the place under the pointer.
  let down = null, here = null, turnNo = 0, spot = null; const ray = new T.Raycaster(), ground3 = land.children[0];      // spot: the place clicked last, with its scores
  const gone = m => { for (const g of [m.g, m.stem]) if (g) { scene.remove(g); g.traverse(q => { q.geometry?.dispose(); q.material?.dispose(); }); } m.el.remove(); };
  const say = q => q == null ? 'Not scored' : `About ${o.db(o.target === 'e' ? q.e : o.target === 'd' ? q.d : o.target === 'b' ? (q.e + q.d) / 2 : q.r[o.target])} dB`;
  const drop = p => {
    if (here) { marks.splice(marks.indexOf(here), 1); gone(here); here = null; }
    if (p) { marks.push(here = mark(p)); height(ex); } redraw();
  };
  // The two spots being compared, q: {a, b: 'lat,lon'}: A is purple, B blue. A clicked place that is B turns its own mark blue.
  let two = []; const compare = q => {
    for (const m of two) { marks.splice(marks.indexOf(m), 1); gone(m); } two = [];
    if (here) { const b = !!q?.b && q.b === `${here.p.a.toFixed(5)},${here.p.o.toFixed(5)}`; here.el.classList.toggle('b', b); here.wide = 0; here.g.children.forEach(c => c.material.color.set(b ? COL.b : COL.here)); if (b) q = {a: q.a}; }
    for (const k of ['a', 'b']) if (q?.[k]) { const [a, l] = q[k].split(',').map(Number); if (l > B[0] && l < B[2] && a > B[1] && a < B[3]) two.push(mark({a, o: l, kind: k, text: k.toUpperCase()})); }
    marks.push(...two); height(ex);
  };
  R.domElement.addEventListener('pointerdown', e => { down = !e.isPrimary ? {far: true, n: (down?.n || 1) + 1} : {x: e.clientX, y: e.clientY, t: e.timeStamp, n: 1}; });
  const up = e => { const d = down; if (d && --d.n < 1) down = null; return d && !d.far && Math.hypot(e.clientX - d.x, e.clientY - d.y) < 7 && e.timeStamp - d.t < 1000; };
  R.domElement.addEventListener('pointercancel', up);
  R.domElement.addEventListener('pointerup', e => {
    if (!up(e) || e.button) return;
    const tag = marks.find(m => { if (two.includes(m)) return false; const b = m.el.getBoundingClientRect(); return m !== here && !m.el.hidden && e.clientX >= b.left && e.clientX <= b.right && e.clientY >= b.top && e.clientY <= b.bottom; });
    const c = R.domElement.getBoundingClientRect();
    ray.setFromCamera(new T.Vector2((e.clientX - c.left) / c.width * 2 - 1, 1 - (e.clientY - c.top) / c.height * 2), cam);
    const hit = !tag && ray.intersectObject(ground3)[0]; if (!tag && !hit) return;
    const off = m => Math.hypot(m.g.position.x - hit.point.x, m.g.position.z - hit.point.z);        // inside a pin's ring means that pin
    const pin = tag || marks.filter(m => m !== here && !two.includes(m) && off(m) < 1.7).sort((a, b) => off(a) - off(b))[0];
    const [x, y] = pin ? put(pin.p.o, pin.p.a) : [hit.point.x / w + .5, hit.point.z / dep + .5];
    const s = {a: pin ? pin.p.a : B[3] - y * (B[3] - B[1]), o: pin ? pin.p.o : B[0] + x * (B[2] - B[0]), m: at(x, y) / unit + lo, label: pin?.p.text, kind: pin?.p.kind}, n = ++turnNo;
    spot = pin ? null : s;
    const score = then => quick(s.a, s.o).catch(e => (console.error(e), null)).then(q => { if (live && n === turnNo) then({...s, ...q, wait: false}, q); });
    if (pin) { s.wait = true; drop(null); o.click?.(s); return void score(t => o.click?.(t)); }      // its label has the score toward the target; this adds every direction
    const near = [];                            // the colors around here: their squares can be very wide, so they only say whether this is in the park
    if (G) for (const a of [-1, 0, 1]) for (const b of [-1, 0, 1]) near.push(G.E[(Math.floor(y * G.ny) + a) * G.nx + Math.floor(x * G.nx) + b]);
    s.out = near.every(e => e === undefined || e === -128) && !!G; s.wait = true;
    drop({a: s.a, o: s.o, kind: 'here', text: 'Working it out…'}); o.click?.(s);
    score((t, q) => {
      spot = t; here.el.textContent = say(q); here.wide = 0; redraw(); o.click?.(spot);
    });
  });
  const face = (deg = 0) => {                  // look that way from the same distance and tilt
    const a = cam.position.clone().sub(ctl.target), r = Math.hypot(a.x, a.z); deg *= Math.PI / 180; cam.position.set(ctl.target.x - r * Math.sin(deg), cam.position.y, ctl.target.z + r * Math.cos(deg)); ctl.update();
  };
  let aimed = 0; const target = async more => {     // score toward somewhere else, with the camera and the clicked spot left as they are
    if (!spot) turnNo++; const n = ++aimed, next = {...o, ...more}, [g, d] = await Promise.all([next.ground && ground(next.ground, next.region), D || dots(next.dots)]); if (!live || n !== aimed) return false;
    if (G && !g) throw new Error(next.ground);
    o = next; G = g; D = d; tint = G && shade(G, o.target, o.color); paint(); tex.needsUpdate = true; rough(); colorRoads();
    for (const m of marks.splice(0)) if (m !== here && !two.includes(m)) gone(m);
    pins = pinned(); marks.push(...pins.map(mark), ...two); if (here) { marks.push(here); if (!spot?.wait) here.el.textContent = say(spot?.r ? spot : null); here.wide = 0; }
    for (const a of aims) gone(a); aims = high = arrows(); height(ex); finer(); if (spot) o.click?.(spot); return true;
  };
  roads = o.lines && await ways(o.lines, !!G?.own).catch(e => (console.error(e), null)); if (roads) {
    let far = 0; for (const {line} of roads) line.forEach(([a, l], i) => { if (i) far += Math.hypot((l - line[i - 1][1]) / (B[2] - B[0]) * w, (a - line[i - 1][0]) / (B[3] - B[1]) * dep); });
    fineness = Math.min(1, Math.max(.3, .35 * w * dep / far)); paint(); tex.needsUpdate = true; colorRoads(); redraw(); }
  let picks = 0; const night = scene.background, fogs = [scene.fog.near, scene.fog.far];
  // USGS has no photo of the open sea, only white or black there: fill that with the color of the water around it.
  // Some small islands have none either, and those keep the drawn land. (Not in Alaska, where white is snow.)
  const sea = p => {
    const s = document.createElement('canvas'); s.width = p.width; s.height = p.height; const q = s.getContext('2d', {willReadFrequently: true}); q.drawImage(p, 0, 0);
    if (!H.some(h => h < .5)) return s;
    const m = q.getImageData(0, 0, s.width, s.height), d = m.data, own = B[1] < 50 && sheet.getContext?.('2d').getImageData(0, 0, s.width, s.height).data, gone = [], sum = [0, 0, 0]; let n = 0;
    for (let y = 0, i = 0; y < s.height; y++) { const r = Math.round(y / (s.height - 1) * (NY - 1)) * NX; for (let x = 0; x < s.width; x++, i += 4) {
      if (H[r + Math.round(x / (s.width - 1) * (NX - 1))] >= .5) { if (own && Math.min(d[i], d[i + 1], d[i + 2]) > 243) { d[i] = own[i]; d[i + 1] = own[i + 1]; d[i + 2] = own[i + 2]; } continue; }
      const a = d[i], b = d[i + 1], c = d[i + 2]; if (Math.min(a, b, c) > 243 || Math.max(a, b, c) < 5) gone.push(i); else { sum[0] += a; sum[1] += b; sum[2] += c; n++; }
    } }
    const w = n > 5000 ? sum.map(v => v / n) : [38, 66, 82]; for (const i of gone) { d[i] = w[0]; d[i + 1] = w[1]; d[i + 2] = w[2]; }
    q.putImageData(m, 0, 0); return s;
  };
  const satellite = async on => {               // the real photo under a blue sky, or back to the drawn land
    const n = ++picks, got = on ? await (o.esri ? photoAbroad : photo)(B, PW) : null; if (!live || n !== picks) return false;
    sky = got && (o.esri ? got : sea(got)); paint(); tex.needsUpdate = true;
    if (on) {
      const s = document.createElement('canvas'); s.width = 2; s.height = 256; const q = s.getContext('2d'), f = q.createLinearGradient(0, 0, 0, 256); f.addColorStop(0, '#2f6db3'); f.addColorStop(.55, '#a9c9e4'); f.addColorStop(1, '#c9dbe8'); q.fillStyle = f; q.fillRect(0, 0, 2, 256);
      scene.background = new T.CanvasTexture(s); scene.background.colorSpace = T.SRGBColorSpace; scene.fog.color.set('#a9c9e4'); scene.fog.near = far * 2.2; scene.fog.far = far * 6;
    } else { if (scene.background !== night) scene.background.dispose(); scene.background = night; scene.fog.color.set('#0e151c'); [scene.fog.near, scene.fog.far] = fogs; }
    dome.intensity = on ? 2.5 : 2.1; redraw(); return true;
  };
  const land3 = () => ({wide, deep: dep / unit, outline: sheet.outline, stretch: () => ex, heights: ([x0, y0, x1, y1], n) => heights([B[0] + x0 * (B[2] - B[0]), B[3] - y1 * (B[3] - B[1]), B[0] + x1 * (B[2] - B[0]), B[3] - y0 * (B[3] - B[1])], n, n)});
  return {auto, pair: compare, land: land3, face, bare: !sheet.lines, satellite: sharp && satellite, clear: () => { turnNo++; spot = null; drop(null); }, target, get roads() { return !!roads?.length; }, ground: G && G.n, tint: on => { redraw(); paint(on); tex.needsUpdate = true; if (on) finer(); else fine?.rest(); }, height, box: B,
    trails(m, data) { board?.free(); board = null; trails = data && {m, data}; if (data) board = m.board(box, m.signs(data, box.clientWidth < 600 ? 30 : 60)); trailed(); colorRoads(); redraw(); },
    sharper: on => { sharper = on; blend(); if (on) finer(); else { fine?.rest(); o.sharp({step: 0, share: 1}); } if (scored) colorRoads(); redraw(); },
    show: on => { scored = on; paint(); tex.needsUpdate = true; trailed(); colorRoads(); redraw(); }, speed: () => gaps, gpu: () => { const g = R.getContext(), e = g.getExtension('WEBGL_debug_renderer_info'); return `${e ? g.getParameter(e.UNMASKED_RENDERER_WEBGL) : 'unknown'}, ${R.domElement.width} x ${R.domElement.height}, ${chip.length ? [...chip].sort((a, b) => a - b)[chip.length >> 1].toFixed(1) + ' ms to draw' : 'drawing time unknown'}${light ? ', lighter' : ''}`; }, free() { live = false; fine?.free(); near.fineMap.value?.dispose(); near.roughMap.value?.dispose(); for (const t of ['pointerup', 'pointercancel']) removeEventListener(t, lift); ro.disconnect(); ctl.dispose(); scene.traverse(q => { q.geometry?.dispose(); q.material?.map?.dispose(); q.material?.dispose(); }); R.dispose(); R.forceContextLoss(); box.replaceChildren(); }};
}

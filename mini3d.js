// The small turning 3D map of the picked park on its card. A click on it opens the full 3D view (view3d.js).
import * as T from './lib/three.module.min.js';
import {ground, shade} from './ground.js';
import {heights, setCanada} from './picture.js?v=10';

const NX = 260, NY = 166, W = 100, WIDTH = 1440, TURN = 40;      // height points, width of the land in the scene, the picture's width, seconds for one turn

/** Put the map into `box`. still: don't turn it. slow(): called once if this computer can't keep the map turning smoothly. Returns {show({bb, canada, sheet: the park's picture, ground, region, target, color, pins: [{a, o, kind, text}]}), pause(on), dragged(): whether the last press turned the map}. */
export function mini(box, still, slow) {
  const R = new T.WebGLRenderer({antialias: true, alpha: true}); R.setPixelRatio(Math.min(1.5, devicePixelRatio)); box.prepend(R.domElement);
  const scene = new T.Scene(), cam = new T.PerspectiveCamera(30, 1, 1, 1000), sun = new T.DirectionalLight('#fff1d8', 2.9);
  scene.add(new T.HemisphereLight('#dfeaf2', '#39424a', 2.6), sun); sun.position.set(60, 70, 50);
  let land = null, asked = 0, held = false, seen = true, last = 0, queued = 0, pins = [], over = false, grab = null, moved = false, bad = 0; const gaps = [];
  const at = new T.Vector3();
  // Draw the map, then move the labels over it. A label that would cover another one glides up; its line stays on the spot.
  const view = ease => {
    R.render(scene, cam); const a = box.clientWidth, b = box.clientHeight, put = [];
    for (const p of pins) { at.copy(p.at).applyMatrix4(land.matrixWorld).project(cam); p.x = (at.x + 1) / 2 * a; p.y = (1 - at.y) / 2 * b; p.l = Math.min(a - p.w - 4, Math.max(4, p.x - p.w / 2)); }
    for (const p of [...pins].sort((x, y) => y.y - x.y)) {
      let top = p.y - 52; for (let again = true; again;) { again = false; for (const q of put) if (p.l < q.l + q.w + 4 && q.l < p.l + p.w + 4 && Math.abs(top - q.goal) < 27) { top = q.goal - 27.5; again = true; } }
      p.goal = Math.max(4, top); put.push(p); const d = p.goal - p.y; p.d = p.d === undefined ? d : p.d + (d - p.d) * ease;
      p.tag.style.transform = `translate(${p.l.toFixed(1)}px,${(p.y + p.d).toFixed(1)}px)`; p.dot.style.transform = `translate(${p.x.toFixed(1)}px,${p.y.toFixed(1)}px)`;
      p.stem.style.transform = `translate(${p.x.toFixed(1)}px,${(p.y + p.d + 20).toFixed(1)}px) scaleY(${Math.max(0, (-p.d - 20) / 100).toFixed(3)})`;
    }
  };
  const size = () => { const a = box.clientWidth, b = box.clientHeight; if (!a || !b) return; R.setSize(a, b); cam.aspect = a / b; cam.position.set(0, 74, 158).multiplyScalar(Math.max(1, 1.5 / cam.aspect)); cam.lookAt(0, 4, 0); cam.updateProjectionMatrix(); if (land) view(1); };
  new ResizeObserver(size).observe(box);
  // Under about 18 pictures a second in two stretches of 40 in a row, so one busy moment doesn't count.
  const pace = gap => {
    if (gap > 1000 || bad > 1) return; if (gaps.push(gap) < 40) return;
    bad = gaps.sort((a, b) => a - b)[20] > 55 ? bad + 1 : 0; gaps.length = 0; if (bad > 1) slow?.();
  };
  const frame = now => {                         // about 30 pictures a second is plenty here
    queued = 0; if (!land || held || !seen || document.hidden) return;
    if (!still) { queued = requestAnimationFrame(frame); const gap = now - last; if (gap < 30) return; if (!over && !grab) land.rotation.y += Math.min(100, gap) / 1000 * 2 * Math.PI / TURN; last = now; pace(gap); }
    view(.15);
  };
  const go = () => { queued ||= requestAnimationFrame(frame); };
  new IntersectionObserver(([e]) => { seen = e.isIntersecting; go(); }).observe(box); document.addEventListener('visibilitychange', go);
  const drop = g => g?.traverse(q => { q.geometry?.dispose(); q.material?.map?.dispose(); q.material?.dispose(); });

  box.addEventListener('pointerenter', e => { over = e.pointerType === 'mouse'; }); box.addEventListener('pointerleave', () => { over = false; });      // it waits while the mouse is on it
  box.addEventListener('pointerdown', e => { moved = false; if (e.button === 0) { grab = {x: e.clientX, from: e.clientX}; box.setPointerCapture(e.pointerId); } });
  box.addEventListener('pointermove', e => { if (!grab || !land) return; if (Math.abs(e.clientX - grab.from) > 5) moved = true; if (moved) { land.rotation.y += (e.clientX - grab.x) * .01; if (still) go(); } grab.x = e.clientX; });
  for (const k of ['pointerup', 'pointercancel']) box.addEventListener(k, () => { grab = null; });
  box.addEventListener('keydown', () => { moved = false; });

  return {
    dragged: () => moved,
    pause(on) { held = on; go(); },
    async show(o) {
      const n = ++asked; setCanada(o.canada); const [H, G] = await Promise.all([heights(o.bb, NX, NY), o.ground ? ground(o.ground, o.region) : null]); if (n !== asked) return false;
      const [w, s, e, t] = o.bb, wide = (e - w) * 111320 * Math.cos((s + t) / 2 * Math.PI / 180), dep = W * (t - s) * 111320 / wide, c = document.createElement('canvas'), g = c.getContext('2d');
      c.width = WIDTH; c.height = Math.round(WIDTH * NY / NX); g.imageSmoothingQuality = 'high'; g.drawImage(o.sheet, 0, 0, c.width, c.height);
      if (G) { const [a, b, x, y] = G.bb, fx = c.width / (e - w), fy = c.height / (t - s); g.globalAlpha = .88; g.drawImage(shade(G, o.target, o.color), (a - w) * fx, (t - y) * fy, (x - a) * fx, (y - b) * fy); }
      let lo = Infinity, hi = -Infinity; for (const h of H) { lo = Math.min(lo, h); hi = Math.max(hi, h); }
      const up = W / wide * Math.min(6, Math.max(1, 17 / Math.max((hi - lo) * W / wide, .01))), geo = new T.PlaneGeometry(W, dep, NX - 1, NY - 1); geo.rotateX(-Math.PI / 2);
      const P = geo.attributes.position; for (let i = 0; i < P.count; i++) P.setY(i, (H[i] - lo) * up); geo.computeVertexNormals();
      const tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 4;
      const side = [], ix = [], rim = []; for (let i = 0; i < NX; i++) rim.push((NY - 1) * NX + i); for (let j = NY - 1; j >= 0; j--) rim.push(j * NX + NX - 1); for (let i = NX - 1; i >= 0; i--) rim.push(i); for (let j = 0; j < NY; j++) rim.push(j * NX);
      rim.forEach((q, i) => { side.push(P.getX(q), P.getY(q), P.getZ(q), P.getX(q), -3, P.getZ(q)); if (i) ix.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i, 2 * i - 1, 2 * i + 1); });
      const wall = new T.BufferGeometry(); wall.setAttribute('position', new T.Float32BufferAttribute(side, 3)); wall.setIndex(ix);
      const next = new T.Group(); next.add(new T.Mesh(geo, new T.MeshLambertMaterial({map: tex})), new T.Mesh(wall, new T.MeshBasicMaterial({color: '#24323f', side: T.DoubleSide}))); next.rotation.y = land?.rotation.y ?? .5;
      if (land) { scene.remove(land); drop(land); } scene.add(land = next);
      for (const p of pins) { p.tag.remove(); p.dot.remove(); p.stem.remove(); }
      pins = o.pins.filter(p => p.o > w && p.o < e && p.a > s && p.a < t).map(p => {
        const x = (p.o - w) / (e - w), y = (t - p.a) / (t - s), add = k => { const q = document.createElement(k); q.className = p.kind; box.append(q); return q; }, stem = add('i'), dot = add('u'), tag = add('b'); tag.textContent = p.text;
        return {stem, dot, tag, w: tag.offsetWidth, at: new T.Vector3((x - .5) * W, (H[Math.round(y * (NY - 1)) * NX + Math.round(x * (NX - 1))] - lo) * up, (y - .5) * dep)};
      });
      size(); go(); return true;
    },
  };
}

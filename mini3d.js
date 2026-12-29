// The small turning 3D map of the picked park on the front page. A click on it opens the full 3D view (view3d.js).
import * as T from './lib/three.module.min.js';
import {ground, shade} from './ground.js';
import {heights, setCanada} from './picture.js?v=10';

const NX = 200, NY = 128, W = 100, WIDTH = 1024, TURN = 40;      // height points, width of the land in the scene, the picture's width, seconds for one turn

/** Put the map into `box`. still: don't turn it. Returns {show({bb, canada, sheet: the park's picture, ground, region, target, color}), pause(on)}. */
export function mini(box, still) {
  const R = new T.WebGLRenderer({antialias: true, alpha: true}); R.setPixelRatio(Math.min(1.5, devicePixelRatio)); box.prepend(R.domElement);
  const scene = new T.Scene(), cam = new T.PerspectiveCamera(30, 1, 1, 1000), sun = new T.DirectionalLight('#fff1d8', 2.9);
  scene.add(new T.HemisphereLight('#dfeaf2', '#39424a', 2.6), sun); sun.position.set(60, 70, 50);
  let land = null, asked = 0, held = false, seen = true, last = 0, queued = 0;
  const size = () => { const a = box.clientWidth, b = box.clientHeight; if (!a || !b) return; R.setSize(a, b); cam.aspect = a / b; cam.position.set(0, 72, 158).multiplyScalar(Math.max(1, 1.75 / cam.aspect)); cam.lookAt(0, 1, 0); cam.updateProjectionMatrix(); if (land) R.render(scene, cam); };
  new ResizeObserver(size).observe(box);
  const frame = now => {                         // about 30 pictures a second is plenty here
    queued = 0; if (!land || held || !seen || document.hidden) return;
    if (!still) { queued = requestAnimationFrame(frame); const gap = now - last; if (gap < 30) return; land.rotation.y += Math.min(100, gap) / 1000 * 2 * Math.PI / TURN; last = now; }
    R.render(scene, cam);
  };
  const go = () => { queued ||= requestAnimationFrame(frame); };
  new IntersectionObserver(([e]) => { seen = e.isIntersecting; go(); }).observe(box); document.addEventListener('visibilitychange', go);
  const drop = g => g?.traverse(q => { q.geometry?.dispose(); q.material?.map?.dispose(); q.material?.dispose(); });

  return {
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
      if (land) { scene.remove(land); drop(land); } scene.add(land = next); size(); go(); return true;
    },
  };
}

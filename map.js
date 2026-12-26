// The area map: shaded relief drawn from the public AWS elevation tiles (or USGS topo and satellite tiles), a dot for
// each park, and, closer in, each park's own shape colored by score. Uses Leaflet (the global L).
import {ground, shade} from './ground.js';

const TERRAIN = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png';
const USGS = 'https://basemap.nationalmap.gov/arcgis/rest/services/';
const RAMP = [[0, 38, 62, 64], [.35, 66, 84, 70], [.7, 112, 106, 80], [1, 172, 154, 122]];
const merc = la => Math.asinh(Math.tan(la * Math.PI / 180)), lat = y => Math.atan(Math.sinh(y)) * 180 / Math.PI;

/** Shaded relief. `range` is the [low, high] elevation in meters that the colors span. */
const Relief = L.GridLayer.extend({
  options: {maxZoom: 17, maxNativeZoom: 14, attribution: 'Elevation: USGS and others, <a href="https://registry.opendata.aws/terrain-tiles/">Terrain Tiles</a>'},
  createTile(co, done) {
    const c = document.createElement('canvas'), S = 256; c.width = c.height = S;
    const i = new Image(); i.crossOrigin = 'anonymous';
    i.onerror = () => done(new Error('no tile'), c);
    i.onload = () => {
      const g = c.getContext('2d', {willReadFrequently: true}); g.drawImage(i, 0, 0);
      const im = g.getImageData(0, 0, S, S), d = im.data, h = new Float32Array(S * S), [lo, hi] = this.range;
      for (let k = 0; k < h.length; k++) h[k] = d[4 * k] * 256 + d[4 * k + 1] + d[4 * k + 2] / 256 - 32768;
      const n = 2 ** co.z, m = 40075017 * Math.cos(lat(Math.PI * (1 - 2 * (co.y + .5) / n)) * Math.PI / 180) / n / S;
      const steep = Math.min(9, Math.max(1.4, 380 / Math.max(60, hi - lo) * m / 45)) / m;      // flat country gets stronger shading
      for (let y = 0; y < S; y++) for (let x = 0; x < S; x++) {
        const k = y * S + x, z = h[k];
        if (z <= 0 && lo > -60) { d.set([16, 28, 38], 4 * k); continue; }                      // the tiles include the sea floor
        const l = x ? k - 1 : k, r = x < S - 1 ? k + 1 : k, u = y ? k - S : k, v = y < S - 1 ? k + S : k;
        const a = (h[r] - h[l]) / (r - l) * steep, b = (h[v] - h[u]) / ((v - u) / S) * steep;
        const lit = .42 + .86 * Math.max(0, Math.min(1, (a * .5 + b * .5 + .707) / Math.sqrt(a * a + b * b + 1)));
        const t = Math.max(0, Math.min(1, (z - lo) / (hi - lo))); let s = 0; while (s < 2 && t > RAMP[s + 1][0]) s++;
        const p = RAMP[s], q = RAMP[s + 1], f = (t - p[0]) / (q[0] - p[0]);
        for (let j = 0; j < 3; j++) d[4 * k + j] = (p[j + 1] + (q[j + 1] - p[j + 1]) * f) * lit;
      }
      g.putImageData(im, 0, 0); done(null, c);
    };
    i.src = L.Util.template(TERRAIN, {x: (co.x % 2 ** co.z + 2 ** co.z) % 2 ** co.z, y: co.y, z: co.z});
    return c;
  }
});

/** A canvas in even latitude steps, redrawn in even map steps so it lines up with the tiles. */
function warp(src, [, s, , n], width) {              // with a thin outline around the scored ground
  const c = document.createElement('canvas'), k = width / src.width; c.width = width; c.height = Math.round(src.height * k);
  const g = c.getContext('2d'), a = merc(n), b = merc(s); g.imageSmoothingQuality = 'high';
  if (n - s < 1) g.drawImage(src, 0, 0, c.width, c.height);
  else for (let y = 0; y < c.height; y++) g.drawImage(src, 0, Math.min(src.height - 1, (n - lat(a + (b - a) * (y + .5) / c.height)) / (n - s) * src.height), src.width, 1, 0, y, c.width, 1);
  const f = document.createElement('canvas'), e = document.createElement('canvas'); f.width = e.width = c.width; f.height = e.height = c.height;
  const q = f.getContext('2d'); q.drawImage(c, 0, 0); q.globalCompositeOperation = 'source-in'; q.fillStyle = '#d6f4fa'; q.fillRect(0, 0, f.width, f.height);
  const h = e.getContext('2d'); for (let i = 0; i < 8; i++) h.drawImage(f, 1.6 * Math.cos(i * Math.PI / 4), 1.6 * Math.sin(i * Math.PI / 4));
  h.globalCompositeOperation = 'destination-out'; h.drawImage(f, 0, 0); h.globalCompositeOperation = 'source-over'; h.drawImage(c, 0, 0);
  return e.toDataURL();
}

/**
 * o: {color(dB) -> css, db(dB) -> text, pick(id), url(park) -> its ground scores or null}
 * Returns {area(A, parks), parks(list), show(list, target), select(id, bring), around(lat, lon, miles)}.
 */
export function create(el, o) {
  const map = L.map(el, {zoomSnap: .25, zoomDelta: 1, wheelPxPerZoomLevel: 130, maxZoom: 17, minZoom: 3, zoomControl: false, attributionControl: false});
  L.control.attribution({prefix: false}).addTo(map); L.control.zoom({zoomInTitle: 'Zoom in', zoomOutTitle: 'Zoom out'}).addTo(map);
  const relief = new Relief(); relief.range = [0, 1000];
  const usgs = {maxZoom: 17, maxNativeZoom: 16, attribution: 'Map: <a href="https://www.usgs.gov/programs/national-geospatial-program/national-map">USGS The National Map</a>'};
  const base = {Relief: relief, Topo: L.tileLayer(USGS + 'USGSTopo/MapServer/tile/{z}/{y}/{x}', usgs), Satellite: L.tileLayer(USGS + 'USGSImageryOnly/MapServer/tile/{z}/{y}/{x}', usgs)};
  for (const [name, z, events] of [['borders', 250, 'none'], ['shapes', 300, 'none'], ['words', 450, 'none'], ['spots', 660, 'none']]) { const p = map.createPane(name); p.style.zIndex = z; p.style.pointerEvents = events; }
  let kind = 'Relief', A = null, all = [], list = [], target = 'e', sel = null, home = null, places = [];
  const marks = new Map(), shapes = new Map(), loaded = new Map(), group = L.layerGroup().addTo(map), spots = L.layerGroup().addTo(map), place = L.layerGroup().addTo(map);

  // --- buttons: whole area, and the three backgrounds
  const bar = L.control({position: 'topright'}); bar.onAdd = () => {
    const d = L.DomUtil.create('div', 'mbar'); L.DomEvent.disableClickPropagation(d);
    d.innerHTML = Object.keys(base).map(k => `<button data-k="${k}">${k}</button>`).join('');
    d.onclick = e => e.target.dataset.k && look(e.target.dataset.k); return d;
  }; bar.addTo(map);
  const back = L.control({position: 'topleft'}); back.onAdd = () => {
    const d = L.DomUtil.create('div', 'mbar'); L.DomEvent.disableClickPropagation(d); d.innerHTML = '<button>Whole area</button>'; d.onclick = () => map.fitBounds(home); d.hidden = true; return d;
  }; back.addTo(map);
  function look(k) {
    for (const b of Object.values(base)) if (b !== base[k]) b.remove();
    kind = k; base[k].addTo(map); el.dataset.base = k; for (const b of bar.getContainer().children) b.setAttribute('aria-pressed', b.dataset.k === k); words();
  }

  fetch('lib/usmap.json').then(r => r.json()).then(u => {
    places = u.places; L.polyline(u.states, {pane: 'borders', color: '#c9d6df', weight: 1.4, opacity: .55, interactive: false, renderer: L.canvas({pane: 'borders', padding: .3})}).addTo(map); words();
  }).catch(() => {});

  // --- names, nearest the top of the ranking first, wherever they fit
  const wordBox = L.DomUtil.create('div', '', map.getPane('words'));
  function words() {
    if (!A) return; wordBox.replaceChildren();
    const size = map.getSize(), z = map.getZoom(), b = map.getBounds(), taken = [[size.x - 95, 24, 105, 26], [30, 60, 34, 60]], frag = document.createDocumentFragment();
    const put = (text, ll, cls, dy, wide) => {
      const p = map.latLngToContainerPoint(ll), w = text.length * wide / 2 + 5, y = p.y + dy;
      if (p.x < w || p.x > size.x - w || y < 8 || y > size.y - 8 || taken.some(t => Math.abs(t[0] - p.x) < t[2] + w && Math.abs(t[1] - y) < t[3] + 8)) return false;
      taken.push([p.x, y, w, 8]); const s = document.createElement('span'), q = map.latLngToLayerPoint(ll); s.className = cls; s.textContent = text;
      s.style.left = q.x + 'px'; s.style.top = q.y + dy + 'px'; frag.append(s); return true;
    };
    const seen = list.filter(p => b.contains([p.la, p.lo]));
    for (const p of seen) { const q = map.latLngToContainerPoint([p.la, p.lo]); taken.push([q.x, q.y, 6, 6]); }
    const near = seen.length <= 45 || z >= 10.5; let n = 0;
    if (near) for (const p of [...seen].sort((x, y) => (y.id === sel) - (x.id === sel))) if (n < 60 && (put(p.n, [p.la, p.lo], 'pn', 15, 6.6) || put(p.n, [p.la, p.lo], 'pn', -15, 6.6))) n++;
    n = 0; const small = z < 6 ? 3e5 : z < 7 ? 9e4 : z < 8 ? 35000 : z < 9 ? 12000 : z < 10 ? 4000 : 1000;
    if (kind !== 'Topo') for (const [name, la, lo, pop] of A.places || places) {
      if (pop < small || n >= 40) break;
      if (b.contains([la, lo]) && put(name, [la, lo], 'tn', 0, 6)) n++;
    }
    wordBox.append(frag);
  }

  // --- each park's own shape, once it is big enough to see
  const edges = p => p.bb || [p.lo - .02, p.la - .02, p.lo + .02, p.la + .02];
  const wide = p => { const [w, , e] = edges(p); return (e - w) / 360 * 256 * 2 ** map.getZoom(); };
  const thin = G => (G.bb[2] - G.bb[0]) / 360 * 256 * 2 ** map.getZoom() > 2200 ? .5 : .78;      // let the ground show through close up
  async function draw() {
    const b = map.getBounds(), want = new Set();
    for (const p of list) {
      const [w, s, e, n] = edges(p), px = wide(p);
      if (px < 110 || !b.intersects([[s, w], [n, e]]) || !o.url(p)) continue;
      want.add(p.id); if (want.size >= 90) break;
    }
    if (sel && all.some(p => p.id === sel && o.url(p) && wide(p) > 8)) want.add(sel);
    const size = id => { const p = all.find(q => q.id === id); return p && wide(p) > 420 ? 1296 : 432; };      // sharper once it fills the map
    for (const [id, s] of shapes) if (!want.has(id) || s.size !== size(id)) { s.remove(); shapes.delete(id); }
    for (const s of shapes.values()) s.setOpacity(thin(s.G));
    const T = target, was = A;
    await Promise.all([...want].map(async id => {
      if (shapes.has(id)) return;
      const p = all.find(q => q.id === id), key = A.id + id + target; if (p && !loaded.has(key)) loaded.set(key, ground(o.url(p), o.region?.(p)));
      const G = p && await loaded.get(key); if (!G || shapes.has(id) || T !== target || was !== A || !want.has(id)) return;
      const [w, s, e, n] = G.bb, im = L.imageOverlay(warp(shade(G, target, o.color), G.bb, size(id)), [[s, w], [n, e]], {pane: 'shapes', opacity: thin(G), interactive: false});
      im.G = G; im.size = size(id); shapes.set(id, im); im.addTo(map); if (id === sel) pins();
    }));
  }
  const inside = ll => {                        // the smallest drawn park under this point
    let best = null;
    for (const [id, {G}] of shapes) {
      const [w, s, e, n] = G.bb, x = Math.floor((ll.lng - w) / (e - w) * G.nx), y = Math.floor((n - ll.lat) / (n - s) * G.ny);
      if (x >= 0 && y >= 0 && x < G.nx && y < G.ny && G.E[y * G.nx + x] !== -128 && (!best || G.n * (e - w) < best.a)) best = {id, a: G.n * (e - w)};
    }
    return best && best.id;
  };

  async function whole(p) {                     // zoom to all of a park
    const key = A.id + p.id + target, url = o.url(p); if (url && !loaded.has(key)) loaded.set(key, ground(url, o.region?.(p)));
    const G = url && await loaded.get(key); let [w, s, e, n] = edges(p);
    if (G) {
      let x0 = G.nx, x1 = 0, y0 = G.ny, y1 = 0;
      G.E.forEach((v, i) => { if (v !== -128) { const x = i % G.nx, y = (i - x) / G.nx; x0 = Math.min(x0, x); x1 = Math.max(x1, x + 1); y0 = Math.min(y0, y); y1 = Math.max(y1, y + 1); } });
      const [a, b, c, d] = G.bb; [w, e, n, s] = [a + x0 / G.nx * (c - a), a + x1 / G.nx * (c - a), d - y0 / G.ny * (d - b), d - y1 / G.ny * (d - b)];
    }
    if (sel === p.id) map.fitBounds([[s, w], [n, e]], {maxZoom: 15, padding: [36, 36]});
  }

  // --- dots
  const esc = s => String(s).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const icon = p => L.divIcon({className: 'dot' + (p.rk <= 10 ? ' top' : '') + (p.id === sel ? ' on' : ''), iconSize: [24, 24], html: `<i style="--c:${p.css}"></i>${p.rk <= 5 ? `<b>${p.rk}</b>` : ''}`});
  function choose(p, at) {                      // several dots on top of each other: ask which one
    const c = map.latLngToContainerPoint([p.la, p.lo]), near = list.filter(q => q === p || map.latLngToContainerPoint([q.la, q.lo]).distanceTo(c) < 13);
    if (near.length < 2) return o.pick(p.id);
    const d = document.createElement('div'); d.className = 'many';
    d.innerHTML = `<p>${near.length} parks here</p>` + near.slice(0, 12).map(q => `<button data-id="${q.id}"><i style="--c:${q.css}"></i>${esc(q.n)}<em>${o.db(q.v)}</em></button>`).join('') + (near.length > 12 ? `<p>and ${near.length - 12} more</p>` : '') + '<button class="z">Zoom in here</button>';
    d.onclick = e => { const t = e.target.closest('button'); if (!t) return; map.closePopup(); if (t.dataset.id) o.pick(t.dataset.id); else map.fitBounds(L.latLngBounds(near.map(q => [q.la, q.lo])).pad(.6), {maxZoom: Math.max(14, map.getZoom() + 2)}); };
    L.popup({maxWidth: 290, autoPanPadding: [16, 16]}).setLatLng(at).setContent(d).openOn(map);
  }
  function pins() {                             // the chosen park's own spots, once they are far enough apart to tell
    spots.clearLayers(); const p = all.find(q => q.id === sel); const b = shapes.get(sel)?.getBounds?.();     // the colored shape can reach well past the road spots
    if (!p || Math.max(wide(p), b ? (b.getEast() - b.getWest()) / 360 * 256 * 2 ** map.getZoom() : 0) < 170) return;
    const put = [];                               // spots a few yards apart: stack their labels
    for (const s of o.spots(p)) {
      const c = map.latLngToContainerPoint([s.a, s.o]); let up = 0; while (put.some(q => Math.abs(q.x - c.x) < 130 && Math.abs(q.y - (c.y - up)) < 22)) up += 23;
      put.push({x: c.x, y: c.y - up}); L.marker([s.a, s.o], {pane: 'spots', interactive: false, keyboard: false, icon: L.divIcon({className: 'mpin ' + s.kind, iconSize: [0, 0], html: `<b style="margin-top:-${up}px">${esc(s.text)}</b>`})}).addTo(spots);
    }
  }
  const settle = () => { back.getContainer().hidden = !home || map.getZoom() < map.getBoundsZoom(home) + .3; words(); draw(); pins(); };
  map.on('moveend', settle); map.on('zoomstart', () => wordBox.replaceChildren());
  map.on('popupopen popupclose', e => el.classList.toggle('pop', e.type === 'popupopen'));
  map.on('click', e => { const id = inside(e.latlng); if (id && id !== sel) o.pick(id); });
  new ResizeObserver(() => map.invalidateSize({pan: false})).observe(el);

  return {
    area(a, parks) {
      A = a; all = parks; if (a.abroad) kind = 'Relief'; bar.getContainer().hidden = !!a.abroad;      // USGS maps cover only the US
       list = []; sel = null; group.clearLayers(); spots.clearLayers(); place.clearLayers(); const [w, e, s, n] = a.edges; home = L.latLngBounds([[s, w], [n, e]]); map.closePopup();
      const el = parks.flatMap(p => Object.values(p.m).map(m => m.b.z / 3.28084)).sort((x, y) => x - y), at = q => el[Math.floor(q * (el.length - 1))] ?? 0;
      relief.range = [at(.02), Math.max(at(.02) + 120, at(.98) * 1.08)];
      for (const s of shapes.values()) s.remove(); shapes.clear(); loaded.clear(); map.invalidateSize({pan: false}); map.fitBounds(home, {animate: false});
      relief.remove(); look(kind);        // not redraw(), which asks for quarter-zoom tiles
    },
    show(parks, t) {
      if (t !== target) { for (const s of shapes.values()) s.remove(); shapes.clear(); } target = t; list = parks; group.clearLayers(); marks.clear();
      [...parks].reverse().forEach((p, i) => {
        const m = L.marker([p.la, p.lo], {icon: icon(p), title: `${p.n} ${o.db(p.v)} dB`, alt: `${p.n} ${o.db(p.v)} dB`, zIndexOffset: i, riseOnHover: true});
        m.on('click', e => choose(p, e.latlng)); marks.set(p.id, m); m.addTo(group);
      });
      settle();
    },
    select(id, bring) {
      const old = sel; sel = id; for (const q of [old, id]) { const p = list.find(x => x.id === q), m = marks.get(q); if (m) { m.setIcon(icon(p)); m.setZIndexOffset(q === id ? 5000 : 0); } }
      const p = all.find(x => x.id === id); if (p && bring === 'zoom') whole(p);
      else if (p && bring && !map.getBounds().contains([p.la, p.lo])) map.panTo([p.la, p.lo]);
      words(); draw(); pins();
    },
    parks(l) { all = l; },                      // the area's own, plus any from next door
    around(la, lo, miles) {
      place.clearLayers(); if (la === undefined) return void map.fitBounds(home);
      const r = miles * 1609.34; map.fitBounds(L.latLng(la, lo).toBounds(r * 2));
      L.circle([la, lo], {radius: r, pane: 'borders', color: '#3b9dff', weight: 2, opacity: .8, fill: false, interactive: false}).addTo(place);
      L.marker([la, lo], {pane: 'spots', interactive: false, keyboard: false, icon: L.divIcon({className: 'me', iconSize: [0, 0], html: '<i></i>'})}).addTo(place);
    }
  };
}

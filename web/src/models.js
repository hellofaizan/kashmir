// Hand-modelled landmarks, built from reference photos:
//   Dargah Hazratbal       - white marble shrine: two-storey halls on the real OSM footprint (square windows
//                            below, pointed arches above), corner chhatris, domed central block with a ribbed
//                            drum, the great white dome with a golden finial, and the single tall minaret.
//   Kashmir University     - Sir Syed Gate: grey stone pier with red cap, "SIR SYED GATE" board, emblem,
//                            arched "UNIVERSITY OF KASHMIR" plaque, blue iron gates with white crosses.
//   NIT Srinagar           - main gate: two stone-clad pillars, tilted blue name board, white bow arch,
//                            steel bar gates with an arched top.
//   SKUAST-K Shalimar      - stepped stone tower on a road island with the "hands holding a seedling"
//                            relief and the university emblem, stone pillars with lamps, black iron gates.
// Placement (position, ground height, rotation, footprint) comes from meta.models (pipeline/build.py).
import * as THREE from 'three';
import { NIGHT } from './night.js';

// ------------------------------------------------------------------ helpers
function canvasTex(w, h, draw, { repeat = true, srgb = true } = {}) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  if (repeat) t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = 8;
  return t;
}
let seed = 11;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);

function boxM(w, h, d) {          // box with UVs in metres
  const g = new THREE.BoxGeometry(w, h, d);
  const uv = g.attributes.uv, dims = [[d, h], [d, h], [w, d], [w, d], [w, h], [w, h]];
  for (let f = 0; f < 6; f++) for (let v = 0; v < 4; v++) {
    const i = f * 4 + v;
    uv.setXY(i, uv.getX(i) * dims[f][0], uv.getY(i) * dims[f][1]);
  }
  return g;
}

function mesh(geo, mat, parent, x = 0, y = 0, z = 0) {
  const m = new THREE.Mesh(geo, mat);
  m.position.set(x, y, z);
  m.castShadow = true; m.receiveShadow = true;
  parent.add(m);
  return m;
}

// sign board texture with centred text lines
function signTex(lines, { w = 1024, h = 160, bg = '#123f8f', fg = '#ffffff', border = '#ffffff', font = 'bold', serif = false } = {}) {
  return canvasTex(w, h, (g) => {
    g.fillStyle = bg; g.fillRect(0, 0, w, h);
    if (border) { g.strokeStyle = border; g.lineWidth = h * 0.05; g.strokeRect(h * 0.06, h * 0.06, w - h * 0.12, h - h * 0.12); }
    g.fillStyle = fg; g.textAlign = 'center'; g.textBaseline = 'middle';
    const lh = (h * 0.8) / lines.length;
    lines.forEach((t, i) => {
      let size = lh * 0.78;
      g.font = `${font} ${size}px ${serif ? 'Georgia, "Times New Roman", serif' : 'Arial, Helvetica, sans-serif'}`;
      while (g.measureText(t).width > w * 0.9 && size > 8) { size -= 2; g.font = `${font} ${size}px ${serif ? 'Georgia, serif' : 'Arial, sans-serif'}`; }
      g.fillText(t, w / 2, h * 0.1 + lh * (i + 0.5));
    });
  }, { repeat: false });
}

// rubble / ashlar stone; 256 px = 2 m
function stoneTex(base = 150, varied = 26, ashlar = false) {
  return canvasTex(256, 256, (g, W) => {
    g.fillStyle = '#4a4744'; g.fillRect(0, 0, W, W);
    const rows = ashlar ? 6 : 9;
    const rh = W / rows;
    for (let r = 0; r < rows; r++) {
      let x = -rnd() * 40;
      while (x < W) {
        const bw = ashlar ? 60 + rnd() * 40 : 22 + rnd() * 34;
        const l = base + (rnd() - 0.5) * varied;
        g.fillStyle = `rgb(${l},${l - 3},${l - 7})`;
        const jit = ashlar ? 0 : (rnd() - 0.5) * 4;
        g.fillRect(x + 2, r * rh + 2 + jit, bw - 4, rh - 4);
        g.fillStyle = 'rgba(255,255,255,0.06)'; g.fillRect(x + 2, r * rh + 2 + jit, bw - 4, 3);
        x += bw;
      }
    }
  });
}

const nightMats = [];   // [material, intensity at full night]
function glow(mat, k) { nightMats.push([mat, k]); return mat; }

// ------------------------------------------------------------------ Dargah Hazratbal
const MARBLE = 0xf4f2ec;

function dargahFacade() {
  // one bay = 4 m wide, 10.5 m tall (texture is 256 x 672 px, 64 px per metre)
  const W = 256, H = 672, m = 64;
  const draw = (g, glowMode) => {
    const wall = glowMode ? '#a3a4a8' : '#f3f1ea', win = glowMode ? '#ffd79c' : '#262b30';   // night: floodlit marble + warm windows
    g.fillStyle = wall; g.fillRect(0, 0, W, H);
    if (!glowMode) { for (let k = 0; k < 220; k++) { g.fillStyle = `rgba(150,150,150,${rnd() * 0.08})`; g.fillRect(rnd() * W, rnd() * H, 2 + rnd() * 30, 1); } }
    const yy = (metres) => H - metres * m;       // v=0 at bottom
    // pilasters at the bay edges
    if (!glowMode) { g.fillStyle = '#e4e1d8'; g.fillRect(0, 0, 10, H); g.fillRect(W - 10, 0, 10, H); }
    // ground floor: square window with mullions
    g.fillStyle = win; g.fillRect(52, yy(3.9), W - 104, 2.6 * m);
    if (!glowMode) {
      g.strokeStyle = '#f7f6f1'; g.lineWidth = 6; g.strokeRect(52, yy(3.9), W - 104, 2.6 * m);
      g.lineWidth = 4;
      for (const f of [1 / 3, 2 / 3]) { g.beginPath(); g.moveTo(52 + (W - 104) * f, yy(3.9)); g.lineTo(52 + (W - 104) * f, yy(1.3)); g.stroke(); }
      g.beginPath(); g.moveTo(52, yy(2.6)); g.lineTo(W - 52, yy(2.6)); g.stroke();
      // cornice between floors
      g.fillStyle = '#dcd8cd'; g.fillRect(0, yy(4.9), W, 0.35 * m);
      g.fillStyle = '#c9c4b8'; g.fillRect(0, yy(4.55), W, 4);
    }
    // upper floor: pointed (cusped) arch window
    const ax0 = 62, ax1 = W - 62, ab = yy(5.6), at = yy(9.0), cx = W / 2;
    g.fillStyle = win;
    g.beginPath();
    g.moveTo(ax0, ab); g.lineTo(ax0, yy(7.6));
    g.quadraticCurveTo(ax0, at + 20, cx, at);
    g.quadraticCurveTo(ax1, at + 20, ax1, yy(7.6));
    g.lineTo(ax1, ab); g.closePath(); g.fill();
    if (!glowMode) {
      g.strokeStyle = '#f7f6f1'; g.lineWidth = 7; g.stroke();
      g.lineWidth = 3; g.beginPath(); g.moveTo(cx, ab); g.lineTo(cx, at + 14); g.stroke();
      // parapet band with small merlons
      g.fillStyle = '#e9e6de'; g.fillRect(0, yy(10.5), W, 0.9 * m);
      g.fillStyle = '#d6d2c6';
      for (let x = 8; x < W; x += 42) g.fillRect(x, yy(10.5), 18, 0.35 * m);
    }
  };
  const map = canvasTex(W, H, (g) => draw(g, false));
  const glowMap = canvasTex(W, H, (g) => draw(g, true));
  map.repeat.set(1 / 4, 1 / 10.5);
  glowMap.repeat.copy(map.repeat);
  return { map, glowMap };
}

function drumTex() {
  return canvasTex(128, 256, (g, W, H) => {
    g.fillStyle = '#f2f0e8'; g.fillRect(0, 0, W, H);
    g.fillStyle = '#2a2f33';
    g.beginPath(); g.moveTo(30, H - 40); g.lineTo(30, 110); g.quadraticCurveTo(30, 50, W / 2, 40); g.quadraticCurveTo(W - 30, 50, W - 30, 110); g.lineTo(W - 30, H - 40); g.fill();
    g.strokeStyle = '#ffffff'; g.lineWidth = 5; g.stroke();
    g.fillStyle = '#e1ddd2'; g.fillRect(0, 0, 8, H); g.fillRect(W - 8, 0, 8, H);
  });
}

function chhatri(parent, x, y, z, r, mat, gold) {
  const g = new THREE.Group();
  g.position.set(x, y, z);
  mesh(boxM(r * 2.2, 0.25, r * 2.2), mat, g, 0, 0.125, 0);
  for (const [sx, sz] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) mesh(new THREE.CylinderGeometry(r * 0.12, r * 0.14, r * 1.7, 8), mat, g, sx * r * 0.8, 0.25 + r * 0.85, sz * r * 0.8);
  mesh(boxM(r * 2.1, 0.22, r * 2.1), mat, g, 0, 0.25 + r * 1.7 + 0.11, 0);
  const dome = mesh(new THREE.SphereGeometry(r * 0.95, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2), mat, g, 0, 0.25 + r * 1.7 + 0.22, 0);
  dome.scale.y = 1.25;
  mesh(new THREE.ConeGeometry(r * 0.12, r * 0.9, 8), gold, g, 0, 0.25 + r * 1.7 + 0.22 + r * 1.2 + r * 0.4, 0);
  parent.add(g);
}

export function buildDargah(info) {
  const root = new THREE.Group();
  const y0 = info.y;
  const H = 10.5;
  const fac = dargahFacade();
  const marble = glow(new THREE.MeshStandardMaterial({ map: fac.map, roughness: 0.55, emissive: 0xffffff, emissiveMap: fac.glowMap, emissiveIntensity: 0 }), 0.75);
  const plainMarble = glow(new THREE.MeshStandardMaterial({ color: MARBLE, roughness: 0.45, emissive: 0xfff8ee, emissiveIntensity: 0 }), 0.45);
  const roofMat = new THREE.MeshStandardMaterial({ color: 0xe6e4de, roughness: 0.8 });
  const gold = glow(new THREE.MeshStandardMaterial({ color: 0xd8a83c, roughness: 0.25, metalness: 0.95, emissive: 0xffc860, emissiveIntensity: 0 }), 0.35);

  // --- halls: walls extruded from the OSM footprint (three.js x/z), UVs in metres
  const fp = info.footprint.map(([x, z]) => new THREE.Vector2(x, z));
  if (THREE.ShapeUtils.isClockWise(fp)) fp.reverse();          // counter-clockwise in (x, z)
  const pos = [], uv = [];
  let along = 0;
  for (let i = 0; i < fp.length; i++) {
    const a = fp[i], b = fp[(i + 1) % fp.length], L = a.distanceTo(b);
    const A0 = [a.x, y0 - 1, a.y], B0 = [b.x, y0 - 1, b.y], B1 = [b.x, y0 + H, b.y], A1 = [a.x, y0 + H, a.y];
    // CCW in (x, z) (z pointing south) -> outward faces need this winding
    pos.push(...A0, ...A1, ...B1, ...A0, ...B1, ...B0);
    uv.push(along, -1, along, H, along + L, H, along, -1, along + L, H, along + L, -1);
    along += L;
  }
  const wg = new THREE.BufferGeometry();
  wg.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  wg.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  wg.computeVertexNormals();
  mesh(wg, marble, root);
  const shape = new THREE.Shape(fp.map((p) => new THREE.Vector2(p.x, -p.y)));
  const rg = new THREE.ShapeGeometry(shape);
  rg.rotateX(-Math.PI / 2);
  mesh(rg, roofMat, root, 0, y0 + H - 0.02, 0);
  // chhatris on the convex corners of the halls
  const corners = [];
  for (let i = 0; i < fp.length; i++) {
    const p = fp[(i + fp.length - 1) % fp.length], c = fp[i], n = fp[(i + 1) % fp.length];
    const cross = (c.x - p.x) * (n.y - c.y) - (c.y - p.y) * (n.x - c.x);
    if (cross > 0 && p.distanceTo(c) > 6 && n.distanceTo(c) > 6) corners.push(c);
  }
  const cen = new THREE.Vector2(info.x, info.z);
  for (const c of corners) {
    const d = c.clone().sub(cen).normalize();
    chhatri(root, c.x - d.x * 1.6, y0 + H, c.y - d.y * 1.6, 1.0, plainMarble, gold);
  }

  // --- domed central block, oriented along the building axis, centred on the dome
  const blk = new THREE.Group();
  blk.position.set(info.dome[0], y0, info.dome[1]);
  blk.rotation.y = info.angle;
  root.add(blk);
  const B = 13;                                                 // half size of the block
  const bg = boxM(2 * B, H + 1.2, 2 * B);
  mesh(bg, marble, blk, 0, (H + 1.2) / 2 - 0.6, 0);
  mesh(boxM(2 * B - 6, 1.4, 2 * B - 6), plainMarble, blk, 0, H + 0.6 + 0.7, 0);       // podium for the drum
  for (const [sx, sz] of [[1, 1], [1, -1], [-1, 1], [-1, -1]]) chhatri(blk, sx * (B - 1.4), H + 0.6, sz * (B - 1.4), 1.2, plainMarble, gold);
  const dY = H + 2.0;                                           // drum base
  const R = 7.4;
  const dt = drumTex(); dt.repeat.set(16, 1);
  const drumMat = glow(new THREE.MeshStandardMaterial({ map: dt, roughness: 0.5, emissive: 0xfff2dc, emissiveIntensity: 0 }), 0.25);
  mesh(new THREE.CylinderGeometry(R, R + 0.15, 4.4, 48, 1, true), drumMat, blk, 0, dY + 2.2, 0);
  mesh(new THREE.TorusGeometry(R + 0.2, 0.28, 8, 64), plainMarble, blk, 0, dY + 4.45, 0).rotation.x = Math.PI / 2;
  for (let k = 0; k < 40; k++) {                                // lotus petals / crenellation at the dome base
    const a = (k / 40) * Math.PI * 2;
    const p = mesh(new THREE.ConeGeometry(0.42, 0.95, 4), plainMarble, blk, Math.cos(a) * (R + 0.15), dY + 5.0, Math.sin(a) * (R + 0.15));
    p.rotation.y = -a;
  }
  // the dome: slightly bulbous, pointed
  const prof = [[0.0, 0], [R - 0.2, 0], [R + 0.5, 2.4], [R + 0.45, 4.6], [R - 0.4, 7.0], [5.2, 8.9], [3.2, 10.4], [1.5, 11.5], [0.45, 12.2], [0, 12.4]]
    .map(([r, h]) => new THREE.Vector2(r, h));
  const domeMat = glow(new THREE.MeshStandardMaterial({ color: 0xfbfaf6, roughness: 0.32, emissive: 0xf6fbff, emissiveIntensity: 0 }), 0.55);
  mesh(new THREE.LatheGeometry(prof, 64), domeMat, blk, 0, dY + 4.5, 0);
  // golden finial with crescent
  const fy = dY + 4.5 + 12.3;
  for (const [h, r] of [[0.25, 0.55], [0.8, 0.42], [1.35, 0.32]]) mesh(new THREE.SphereGeometry(r, 16, 10), gold, blk, 0, fy + h, 0);
  mesh(new THREE.CylinderGeometry(0.06, 0.09, 2.2, 8), gold, blk, 0, fy + 2.4, 0);
  const cres = mesh(new THREE.TorusGeometry(0.45, 0.07, 8, 24, Math.PI * 1.35), gold, blk, 0, fy + 3.55, 0);
  cres.rotation.z = Math.PI * 0.82;

  // --- the minaret, north of the dome (left in the lawn-side photo, right from the lake)
  const mn = new THREE.Group();
  mn.position.set(-(B + 2.6), 0, 6);
  blk.add(mn);
  mesh(boxM(3.6, H + 1.5, 3.6), marble, mn, 0, (H + 1.5) / 2 - 0.6, 0);
  let y = H + 0.9;
  mesh(new THREE.CylinderGeometry(1.45, 1.6, 11, 8), plainMarble, mn, 0, y + 5.5, 0); y += 11;
  const balcony = (r) => {
    mesh(new THREE.CylinderGeometry(r, r - 0.35, 0.45, 16), plainMarble, mn, 0, y + 0.22, 0);
    mesh(new THREE.TorusGeometry(r - 0.05, 0.06, 6, 24), plainMarble, mn, 0, y + 1.05, 0).rotation.x = Math.PI / 2;
    for (let k = 0; k < 16; k++) { const a = (k / 16) * Math.PI * 2; mesh(new THREE.CylinderGeometry(0.04, 0.04, 0.8, 4), plainMarble, mn, Math.cos(a) * (r - 0.05), y + 0.65, Math.sin(a) * (r - 0.05)); }
    y += 0.45;
  };
  balcony(2.3);
  mesh(new THREE.CylinderGeometry(1.2, 1.35, 9, 16), plainMarble, mn, 0, y + 4.5, 0); y += 9;
  balcony(1.95);
  for (let k = 0; k < 8; k++) { const a = (k / 8) * Math.PI * 2; mesh(new THREE.CylinderGeometry(0.09, 0.09, 2.6, 6), plainMarble, mn, Math.cos(a) * 1.0, y + 1.3, Math.sin(a) * 1.0); }
  mesh(new THREE.CylinderGeometry(1.25, 1.25, 0.3, 16), plainMarble, mn, 0, y + 2.75, 0); y += 2.9;
  const md = mesh(new THREE.SphereGeometry(1.15, 20, 12, 0, Math.PI * 2, 0, Math.PI / 2), domeMat, mn, 0, y, 0);
  md.scale.y = 1.4;
  mesh(new THREE.SphereGeometry(0.22, 12, 8), gold, mn, 0, y + 1.75, 0);
  mesh(new THREE.ConeGeometry(0.08, 1.3, 8), gold, mn, 0, y + 2.5, 0);
  return finish(root);
}

// ------------------------------------------------------------------ gates (gate space: x across the road, +z outward, y up)
function gateRoot(info) {
  const g = new THREE.Group();
  g.position.set(info.x, info.y, info.z);
  g.rotation.y = info.angle;
  return g;
}

function finish(root) {
  root.userData.update = () => { const n = NIGHT.night.value; for (const [m, k] of nightMats) m.emissiveIntensity = n * k; };
  root.userData.update();
  return root;
}

function wall(parent, x0, x1, h, d, mat, capMat) {
  const w = x1 - x0;
  mesh(boxM(w, h, d), mat, parent, (x0 + x1) / 2, h / 2, 0);
  if (capMat) mesh(boxM(w + 0.1, 0.12, d + 0.12), capMat, parent, (x0 + x1) / 2, h + 0.06, 0);
}

// gate leaf texture: bars / crosses with an optional wavy or arched top, alpha-tested
function leafTex(style) {
  return canvasTex(256, 192, (g, W, H) => {
    g.clearRect(0, 0, W, H);
    if (style === 'ku') {
      g.fillStyle = '#2f6fd0';
      g.beginPath(); g.moveTo(0, H); g.lineTo(0, 40);
      for (let x = 0; x <= W; x += 8) g.lineTo(x, 34 + Math.sin(x / W * Math.PI * 3) * 14);
      g.lineTo(W, H); g.fill();
      g.strokeStyle = '#ffffff'; g.lineWidth = 12;
      g.beginPath(); g.moveTo(10, 70); g.lineTo(W - 10, H - 18); g.moveTo(W - 10, 70); g.lineTo(10, H - 18); g.stroke();
      g.fillStyle = 'rgba(0,0,0,0)';
      g.globalCompositeOperation = 'destination-out';
      for (let x = 14; x < W; x += 26) g.fillRect(x, 60, 10, 30);
      g.globalCompositeOperation = 'source-over';
    } else if (style === 'nit') {
      g.strokeStyle = '#c9ccd0'; g.lineWidth = 4;
      for (let x = 4; x < W; x += 11) { const top = 40 - Math.sin((x / W) * Math.PI) * 34; g.beginPath(); g.moveTo(x, H); g.lineTo(x, top + 6); g.stroke(); }
      g.lineWidth = 7;
      g.beginPath(); for (let x = 0; x <= W; x += 4) { const top = 40 - Math.sin((x / W) * Math.PI) * 34; if (x === 0) g.moveTo(x, top + 6); else g.lineTo(x, top + 6); } g.stroke();
      for (const yy of [H * 0.55, H - 6]) { g.beginPath(); g.moveTo(0, yy); g.lineTo(W, yy); g.stroke(); }
    } else {
      g.strokeStyle = '#141414'; g.lineWidth = 5;
      for (let x = 4; x < W; x += 13) { g.beginPath(); g.moveTo(x, H); g.lineTo(x, 22); g.stroke(); }
      g.fillStyle = '#141414';
      for (let x = 4; x < W; x += 13) { g.beginPath(); g.moveTo(x - 5, 24); g.lineTo(x, 8); g.lineTo(x + 5, 24); g.fill(); }
      g.lineWidth = 8; for (const yy of [40, H * 0.6, H - 5]) { g.beginPath(); g.moveTo(0, yy); g.lineTo(W, yy); g.stroke(); }
    }
  }, { repeat: false });
}

// a gate leaf hinged at hx, swung open by `open` radians into the campus (-z)
function leaf(parent, tex, hx, w, h, dir, open) {
  const mat = new THREE.MeshStandardMaterial({ map: tex, alphaTest: 0.5, side: THREE.DoubleSide, roughness: 0.5, metalness: 0.4 });
  const pivot = new THREE.Group();
  pivot.position.set(hx, 0, -0.1);
  pivot.rotation.y = dir * open;
  const geo = new THREE.PlaneGeometry(w, h);
  geo.translate((dir * w) / 2, h / 2 + 0.05, 0);
  if (dir < 0) { const uv = geo.attributes.uv; for (let i = 0; i < uv.count; i++) uv.setX(i, 1 - uv.getX(i)); }
  mesh(geo, mat, pivot);
  parent.add(pivot);
}

export function buildGateKU(info) {
  const g = gateRoot(info);
  const stone = new THREE.MeshStandardMaterial({ map: stoneTex(168, 34, true), roughness: 0.9 });
  stone.map.repeat.set(0.5, 0.5);
  const cap = new THREE.MeshStandardMaterial({ color: 0x9a4a36, roughness: 0.7 });
  const tile = new THREE.MeshStandardMaterial({ color: 0x2d5fb0, roughness: 0.4 });
  // main pier block (left)
  mesh(boxM(3.6, 4.4, 1.3), stone, g, -4.6, 2.2, 0);
  mesh(boxM(3.9, 0.3, 1.6), cap, g, -4.6, 4.55, 0);
  const capTop = mesh(new THREE.CylinderGeometry(0.01, 2.6, 0.5, 4), cap, g, -4.6, 4.95, 0);
  capTop.rotation.y = Math.PI / 4; capTop.scale.set(1, 1, 0.45);
  mesh(boxM(3.66, 0.3, 1.36), tile, g, -4.6, 0.45, 0);
  // "SIR SYED GATE" board on two posts
  const board = glow(new THREE.MeshStandardMaterial({ map: signTex(['SIR SYED GATE'], { w: 1024, h: 200 }), roughness: 0.5, emissive: 0xffffff, emissiveIntensity: 0 }), 0.0);
  board.emissiveMap = board.map; glow(board, 0.55);
  mesh(new THREE.BoxGeometry(3.5, 0.75, 0.08), board, g, -4.6, 5.75, 0.05);
  for (const sx of [-1.3, 1.3]) mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.9, 6), new THREE.MeshStandardMaterial({ color: 0x333333 }), g, -4.6 + sx, 5.1, 0);
  // emblem
  const emblem = canvasTex(256, 256, (c, W) => {
    c.fillStyle = '#6b4a22'; c.beginPath(); c.arc(W / 2, W / 2, W / 2, 0, 7); c.fill();
    c.strokeStyle = '#d8b46a'; c.lineWidth = 10; c.beginPath(); c.arc(W / 2, W / 2, W / 2 - 14, 0, 7); c.stroke();
    c.fillStyle = '#d8b46a';
    c.beginPath(); c.moveTo(W / 2, 60); c.bezierCurveTo(200, 90, 190, 170, W / 2, 196); c.bezierCurveTo(66, 170, 56, 90, W / 2, 60); c.fill();  // chinar-leaf shape
    c.fillStyle = '#6b4a22'; c.fillRect(W / 2 - 4, 90, 8, 100);
  }, { repeat: false });
  mesh(new THREE.CircleGeometry(0.42, 32), new THREE.MeshStandardMaterial({ map: emblem, roughness: 0.4, metalness: 0.5 }), g, -4.6, 3.45, 0.66);
  // arched plaque "UNIVERSITY OF KASHMIR"
  const plaqueShape = new THREE.Shape();
  plaqueShape.moveTo(-1.05, 0); plaqueShape.lineTo(1.05, 0); plaqueShape.lineTo(1.05, 1.15); plaqueShape.absarc(0, 1.15, 1.05, 0, Math.PI, false); plaqueShape.lineTo(-1.05, 0);
  const plaqueTex = canvasTex(512, 512, (c, W) => {
    c.fillStyle = '#3a1f12'; c.fillRect(0, 0, W, W);
    c.fillStyle = '#e9c46a'; c.textAlign = 'center'; c.font = 'bold 74px Georgia, serif';
    ['UNIVERSITY', 'OF', 'KASHMIR'].forEach((t, i) => c.fillText(t, W / 2, 250 + i * 86));
  }, { repeat: false });
  const pg = new THREE.ShapeGeometry(plaqueShape, 16);
  const uv = pg.attributes.uv; const p = pg.attributes.position;
  for (let i = 0; i < uv.count; i++) uv.setXY(i, (p.getX(i) + 1.05) / 2.1, p.getY(i) / 2.2);
  const plaque = glow(new THREE.MeshStandardMaterial({ map: plaqueTex, roughness: 0.4, emissive: 0xffffff, emissiveMap: plaqueTex, emissiveIntensity: 0 }), 0.5);
  mesh(pg, plaque, g, -4.6, 0.75, 0.665);
  const frameShape = new THREE.Shape();
  frameShape.moveTo(-1.25, -0.1); frameShape.lineTo(1.25, -0.1); frameShape.lineTo(1.25, 1.15); frameShape.absarc(0, 1.15, 1.25, 0, Math.PI, false); frameShape.lineTo(-1.25, -0.1);
  frameShape.holes.push(plaqueShape);
  mesh(new THREE.ExtrudeGeometry(frameShape, { depth: 0.08, bevelEnabled: false, curveSegments: 16 }), cap, g, -4.6, 0.75, 0.65);
  // right pillar
  mesh(boxM(1.2, 3.9, 1.2), stone, g, 4.2, 1.95, 0);
  mesh(boxM(1.45, 0.3, 1.45), cap, g, 4.2, 4.05, 0);
  // blue gates (swung open into the campus)
  const lt = leafTex('ku');
  leaf(g, lt, -2.8, 3.2, 2.7, 1, 1.25);
  leaf(g, lt, 3.6, 3.2, 2.7, -1, 1.25);
  // stone boundary walls
  wall(g, -16, -6.4, 2.1, 0.5, stone, cap);
  wall(g, 4.8, 16, 2.1, 0.5, stone, cap);
  return finish(g);
}

export function buildGateNIT(info) {
  const g = gateRoot(info);
  const slab = new THREE.MeshStandardMaterial({ map: stoneTex(176, 18, true), roughness: 0.8 });
  slab.map.repeat.set(0.5, 0.5);
  for (const sx of [-1, 1]) mesh(boxM(1.4, 7.6, 1.4), slab, g, sx * 6.7, 3.8, 0);
  // white bow arch rising behind the board
  const curve = new THREE.QuadraticBezierCurve3(new THREE.Vector3(-6.7, 7.4, -0.5), new THREE.Vector3(0, 13.6, -0.5), new THREE.Vector3(6.7, 7.4, -0.5));
  const white = glow(new THREE.MeshStandardMaterial({ color: 0xf2f2ef, roughness: 0.5, emissive: 0xffffff, emissiveIntensity: 0 }), 0.15);
  mesh(new THREE.TubeGeometry(curve, 40, 0.28, 8, false), white, g);
  for (let k = 1; k < 8; k++) {                                // vertical ribs between arch and board
    const t = k / 8, pt = curve.getPoint(t), hgt = pt.y - 9.2;
    if (hgt > 0.2) mesh(new THREE.CylinderGeometry(0.05, 0.05, hgt, 6), white, g, pt.x, 9.2 + hgt / 2, -0.5);
  }
  // tilted blue name board
  const nameTex = signTex(['NATIONAL INSTITUTE OF TECHNOLOGY SRINAGAR'], { w: 2048, h: 256, bg: '#1d4fa8', border: '#d9e4f5' });
  const board = glow(new THREE.MeshStandardMaterial({ map: nameTex, roughness: 0.45, emissive: 0xffffff, emissiveMap: nameTex, emissiveIntensity: 0 }), 0.6);
  const bmesh = mesh(new THREE.BoxGeometry(15.2, 1.9, 0.25), [new THREE.MeshStandardMaterial({ color: 0x1d4fa8 }), new THREE.MeshStandardMaterial({ color: 0x1d4fa8 }), new THREE.MeshStandardMaterial({ color: 0x1d4fa8 }), new THREE.MeshStandardMaterial({ color: 0x1d4fa8 }), board, board], g, 0, 8.4, 0.35);
  bmesh.rotation.x = -0.2;
  // steel gates with an arched top, swung open
  const lt = leafTex('nit');
  leaf(g, lt, -6.0, 6.0, 4.2, 1, 1.35);
  leaf(g, lt, 6.0, 6.0, 4.2, -1, 1.35);
  // boundary: low wall + railing
  const lowWall = new THREE.MeshStandardMaterial({ color: 0xbdbab3, roughness: 0.9 });
  const rail = new THREE.MeshStandardMaterial({ map: leafTex('skuast'), alphaTest: 0.5, side: THREE.DoubleSide, color: 0x9a9da2 });
  for (const [a, b] of [[-18, -7.4], [7.4, 18]]) {
    wall(g, a, b, 1.0, 0.5, lowWall, null);
    const rg = new THREE.PlaneGeometry(b - a, 1.3);
    rg.attributes.uv.array.forEach((v, i, arr) => { if (i % 2 === 0) arr[i] = v * (b - a) / 3; });
    rail.map.wrapS = THREE.RepeatWrapping;
    mesh(rg, rail, g, (a + b) / 2, 1.65, 0);
  }
  return finish(g);
}

export function buildGateSKUAST(info) {
  const g = gateRoot(info);
  const stone = new THREE.MeshStandardMaterial({ map: stoneTex(178, 38, false), roughness: 0.95 });
  stone.map.repeat.set(0.5, 0.5);
  const dressed = new THREE.MeshStandardMaterial({ color: 0xb9b4aa, roughness: 0.85 });
  const relief = new THREE.MeshStandardMaterial({ color: 0xc4c0b6, roughness: 0.8, side: THREE.DoubleSide });   // mirrored hand needs both sides
  // island planter with a little railing
  mesh(boxM(4.2, 0.6, 3.4), dressed, g, 0, 0.3, 0);
  mesh(boxM(3.9, 0.08, 3.1), new THREE.MeshStandardMaterial({ color: 0x3f6b30, roughness: 1 }), g, 0, 0.62, 0);
  // stepped tower
  const tiers = [[3.0, 2.2, 0.6, 6.8], [2.5, 1.9, 6.8, 9.7], [2.1, 1.65, 9.7, 12.5]];
  for (const [w, d, a, b] of tiers) {
    mesh(boxM(w, b - a, d), stone, g, 0, (a + b) / 2, 0);
    mesh(boxM(w + 0.25, 0.18, d + 0.25), dressed, g, 0, b, 0);
  }
  mesh(boxM(2.35, 0.3, 1.9), dressed, g, 0, 12.75, 0);
  // relief on both faces: cupped hands holding a seedling
  for (const side of [1, -1]) {
    const f = new THREE.Group();
    f.position.set(0, 0, side * 1.12);
    f.rotation.y = side > 0 ? 0 : Math.PI;
    g.add(f);
    for (const sx of [-1, 1]) {                                // two cupped hands forming a bowl
      const hand = mesh(new THREE.TorusGeometry(0.85, 0.2, 8, 20, Math.PI * 0.55), relief, f, sx * 0.12, 4.1, 0.05);
      // right hand: arc from the bottom (-0.47π) up the right side; left hand: from the left side down to the bottom
      hand.rotation.z = sx > 0 ? -Math.PI * 0.47 : Math.PI * (0.92);
      hand.scale.set(1, 1, 0.4);
    }
    mesh(new THREE.CylinderGeometry(0.05, 0.07, 1.6, 6), relief, f, 0, 4.4, 0.1);
    for (const [lx, ly, rz] of [[-0.3, 4.9, 0.8], [0.3, 5.1, -0.8], [0, 5.45, 0]]) {
      const lf = mesh(new THREE.SphereGeometry(0.32, 12, 8), relief, f, lx, ly, 0.12);
      lf.scale.set(0.5, 1.0, 0.25); lf.rotation.z = rz;
    }
    // emblem near the top
    const em = canvasTex(256, 256, (c, W) => {
      c.fillStyle = '#f4f1e6'; c.beginPath(); c.arc(W / 2, W / 2, W / 2, 0, 7); c.fill();
      c.fillStyle = '#1f7a3a'; c.beginPath(); c.arc(W / 2, W / 2, W / 2 - 12, 0, 7); c.fill();
      c.fillStyle = '#f4f1e6'; c.beginPath(); c.arc(W / 2, W / 2, W / 2 - 40, 0, 7); c.fill();
      c.fillStyle = '#c8262c'; c.beginPath(); c.moveTo(W / 2, 70); c.lineTo(190, 170); c.lineTo(66, 170); c.closePath(); c.fill();
      c.fillStyle = '#1f7a3a'; c.fillRect(W / 2 - 6, 110, 12, 80);
    }, { repeat: false });
    const emMat = glow(new THREE.MeshStandardMaterial({ map: em, roughness: 0.4, emissive: 0xffffff, emissiveMap: em, emissiveIntensity: 0 }), 0.45);
    mesh(new THREE.CircleGeometry(0.62, 40), emMat, f, 0, 11.2, -0.27);
  }
  // side pillars with lamps, walls with railings, black gates folded open
  const lamp = glow(new THREE.MeshStandardMaterial({ color: 0xf6f0e0, emissive: 0xffe2a8, emissiveIntensity: 0, roughness: 0.3 }), 2.2);
  for (const sx of [-1, 1]) {
    mesh(boxM(1.2, 3.4, 1.2), stone, g, sx * 8.1, 1.7, 0);
    mesh(boxM(1.4, 0.2, 1.4), dressed, g, sx * 8.1, 3.5, 0);
    mesh(new THREE.CylinderGeometry(0.05, 0.08, 0.7, 6), new THREE.MeshStandardMaterial({ color: 0x222222 }), g, sx * 8.1, 3.95, 0);
    mesh(new THREE.SphereGeometry(0.26, 16, 10), lamp, g, sx * 8.1, 4.45, 0);
  }
  for (const [a, b] of [[-18, -8.7], [8.7, 18]]) wall(g, a, b, 2.0, 0.5, stone, dressed);
  const lt = leafTex('skuast');
  leaf(g, lt, -7.5, 5.3, 2.4, 1, 1.5);
  leaf(g, lt, 7.5, 5.3, 2.4, -1, 1.5);
  return finish(g);
}

export function buildModel(info) {
  switch (info.kind) {
    case 'dargah': return buildDargah(info);
    case 'gate_ku': return buildGateKU(info);
    case 'gate_nit': return buildGateNIT(info);
    case 'gate_skuast': return buildGateSKUAST(info);
    default: return null;
  }
}

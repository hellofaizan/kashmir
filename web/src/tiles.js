// Tile streaming with three levels of detail:
//   coarse  - every tile, always: 10 m terrain chunk with the overview photo
//   lod     - within MID: simplified buildings + water (lod.glb), trees
//   full    - within NEAR: 5 m terrain + 0.4 m photo, full buildings, signs, street furniture,
//             collision + walk heights
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { groundMaterial, loadMask } from './materials.js';
import { withNight, lampHalos } from './night.js';
import { makeStreet } from './street.js';
import { TreeLayer } from './trees.js';

const NEAR = 480, NEAR_OUT = 700;     // full detail in / out radius (m, to tile edge)
const MID = 1900, MID_OUT = 2300;     // lod in / out
const TREES = 1400;                   // trees drawn for tiles closer than this
const SHOW_TREES = false;             // trees switched off for now (data is still built)
const MAX_LOADS = 4;

const dec16 = (buf) => {
  const u = new Uint16Array(buf), f = new Float32Array(u.length);
  for (let i = 0; i < u.length; i++) f[i] = u[i] / 50 - 100;
  return f;
};
const fetchBuf = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(url); return r.arrayBuffer(); });
const loadTexture = (url, renderer) => new THREE.TextureLoader().loadAsync(url).then((t) => {
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
  return t;
});

// Grid mesh of (n x n) samples from heightAt(r, c), with a skirt hanging down around the
// edge so neighbouring tiles at different LODs never show cracks.
export function terrainChunk(n, x0, z0, size, height, uv, material, skirt = 3) {
  const cnt = n * n + 4 * (n - 1);
  const pos = new Float32Array(cnt * 3), uvs = new Float32Array(cnt * 2), nrm = new Float32Array(cnt * 3);
  const step = size / (n - 1);
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    const k = r * n + c, x = x0 + c * step, z = z0 + r * step;
    pos.set([x, height(r, c), z], k * 3);
    uvs.set(uv(x, z), k * 2);
  }
  // normals from central differences
  const H = (r, c) => pos[(Math.min(n - 1, Math.max(0, r)) * n + Math.min(n - 1, Math.max(0, c))) * 3 + 1];
  for (let r = 0; r < n; r++) for (let c = 0; c < n; c++) {
    const dx = (H(r, c + 1) - H(r, c - 1)) / (2 * step), dz = (H(r + 1, c) - H(r - 1, c)) / (2 * step);
    const l = Math.hypot(dx, 1, dz);
    nrm.set([-dx / l, 1 / l, -dz / l], (r * n + c) * 3);
  }
  const idx = [];
  for (let r = 0; r < n - 1; r++) for (let c = 0; c < n - 1; c++) {
    const a = r * n + c, b = a + 1, d = a + n, e = d + 1;
    idx.push(a, d, b, b, d, e);
  }
  // skirt: walk the border clockwise, duplicate each vertex `skirt` metres lower
  const border = [];
  for (let c = 0; c < n - 1; c++) border.push(c);                    // top row
  for (let r = 0; r < n - 1; r++) border.push(r * n + n - 1);        // right column
  for (let c = n - 1; c > 0; c--) border.push((n - 1) * n + c);      // bottom row
  for (let r = n - 1; r > 0; r--) border.push(r * n);                // left column
  let k = n * n;
  const first = k;
  for (const b of border) {
    pos.set([pos[b * 3], pos[b * 3 + 1] - skirt, pos[b * 3 + 2]], k * 3);
    uvs.set([uvs[b * 2], uvs[b * 2 + 1]], k * 2);
    nrm.set([nrm[b * 3], nrm[b * 3 + 1], nrm[b * 3 + 2]], k * 3);
    k++;
  }
  for (let s = 0; s < border.length; s++) {
    const a = border[s], b = border[(s + 1) % border.length];
    const a2 = first + s, b2 = first + ((s + 1) % border.length);
    idx.push(a, b, a2, b, b2, a2);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.BufferAttribute(nrm, 3));
  g.setAttribute('uv', new THREE.BufferAttribute(uvs, 2));
  g.setIndex(idx);
  g.computeBoundingSphere();
  const m = new THREE.Mesh(g, material);
  m.receiveShadow = true;
  return m;
}

function disposeTree(obj) {
  obj.traverse((o) => {
    if (o.geometry && !o.geometry.userData.shared) o.geometry.dispose();
    if (o.isInstancedMesh) o.dispose();
  });
}

export class TileManager {
  constructor({ base, meta, scene, renderer, mats, lodGrid }) {
    Object.assign(this, { base, meta, scene, renderer, mats });
    this.key = (i, j) => `${i}_${j}`;
    const [E0, E1, N0, N1] = meta.bounds;
    Object.assign(this, { E0, E1, N0, N1, T: meta.tile, NTX: meta.tiles[0], NTY: meta.tiles[1] });
    this.lod = lodGrid;                   // { data, nx, ny, res }
    this.loader = new GLTFLoader();
    this.tiles = new Map();
    this.loading = 0;
    this.trees = new TreeLayer(scene);
    this.timer = 0;
    this.stats = { full: 0, lod: 0, loading: 0 };
    // which tiles have detailed data (zones) and which only a water surface
    const all = !meta.tiles_full;
    this.fullSet = new Set((meta.tiles_full || []).map(([i, j]) => this.key(i, j)));
    this.liteSet = new Set((meta.tiles_lite || []).map(([i, j]) => this.key(i, j)));
    this.isFull = (i, j) => all || this.fullSet.has(this.key(i, j));
    this.isLite = (i, j) => this.liteSet.has(this.key(i, j));
    for (let j = 0; j < this.NTY; j++) for (let i = 0; i < this.NTX; i++) this.addCoarse(i, j);
  }

  tileAt(x, z) {
    const i = Math.floor((x - this.E0) / this.T), j = Math.floor((this.N1 + z) / this.T);
    if (i < 0 || j < 0 || i >= this.NTX || j >= this.NTY) return null;
    return this.tiles.get(this.key(i, j));
  }

  addCoarse(i, j) {
    const { T, E0, N1, lod } = this;
    const per = Math.round(T / lod.res);          // cells per tile (40)
    const x0 = E0 + i * T, z0 = -(N1 - j * T);
    const mesh = terrainChunk(per + 1, x0, z0, T,
      (r, c) => lod.data[(j * per + r) * lod.nx + i * per + c], this.mats.overviewUV, this.mats.overviewGround, 4);
    this.scene.add(mesh);
    this.tiles.set(this.key(i, j), {
      i, j, x0, z0, coarse: mesh, full: null, lodObj: null, fullState: 0, lodState: 0, trees: null, dist: 1e9,
      full_ok: this.isFull(i, j), lite: this.isLite(i, j),
    });
  }

  // ---------------------------------------------------------------- streaming
  update(px, pz, dt) {
    this.timer -= dt;
    if (this.timer > 0) return;
    this.timer = 0.25;
    const want = [];
    for (const t of this.tiles.values()) {
      const dx = Math.max(t.x0 - px, 0, px - (t.x0 + this.T));
      const dz = Math.max(t.z0 - pz, 0, pz - (t.z0 + this.T));
      t.dist = Math.hypot(dx, dz);
      if (t.dist < NEAR && t.fullState === 0 && t.full_ok) want.push([t, 'full']);
      else if (t.dist < MID && t.lodState === 0 && (t.full_ok || t.lite)) want.push([t, 'lod']);
      if (t.fullState === 2 && t.dist > NEAR_OUT) this.unloadFull(t);
      if (t.lodState === 2 && t.dist > MID_OUT) this.unloadLod(t);
    }
    want.sort((a, b) => a[0].dist - b[0].dist || (a[1] === 'full' ? -1 : 1));
    for (const [t, what] of want) {
      if (this.loading >= MAX_LOADS) break;
      if (what === 'full') this.loadFull(t); else this.loadLod(t);
    }
    let treesChanged = false;
    for (const t of this.tiles.values()) {
      const showTrees = SHOW_TREES && !!t.trees && t.dist < TREES;
      if (showTrees !== !!t.treesShown) { t.treesShown = showTrees; treesChanged = true; }
    }
    if (treesChanged) this.trees.rebuild([...this.tiles.values()].filter((t) => t.treesShown).map((t) => t.trees));
    let full = 0, lodN = 0;
    for (const t of this.tiles.values()) { if (t.fullState === 2) full++; if (t.lodState === 2) lodN++; }
    this.stats = { full, lod: lodN, loading: this.loading };
  }

  applyVisibility(t) {
    const fullReady = t.fullState === 2;
    t.coarse.visible = !fullReady;
    if (t.lodObj) t.lodObj.visible = !fullReady;
  }

  async loadLod(t) {
    t.lodState = 1; this.loading++;
    const dir = `${this.base}/tiles/${t.i}_${t.j}`;
    try {
      const [gltf, trees] = await Promise.all([
        this.loader.loadAsync(`${dir}/lod.glb`),
        t.trees || !t.full_ok ? Promise.resolve(t.trees) : fetch(`${dir}/trees.json`).then((r) => r.json()),
      ]);
      if (t.lodState !== 1) return;            // unloaded while loading
      const m = this.mats;
      gltf.scene.traverse((o) => {
        if (!o.isMesh) return;
        o.material.dispose?.();
        const n = o.name;
        o.material = n.startsWith('walls') ? m.walls : n.startsWith('roofflat') ? m.lodRoof
          : n.startsWith('rooftin') ? m.roofTin : n.startsWith('water') ? m.water : m.plain;
        o.castShadow = false;
        o.receiveShadow = n.startsWith('water');
      });
      t.lodObj = gltf.scene;
      t.trees = trees;
      this.scene.add(t.lodObj);
      t.lodState = 2;
      this.applyVisibility(t);
    } catch (e) {
      console.warn('lod tile failed', t.i, t.j, e);
      t.lodState = 3;
    } finally {
      this.loading--;
    }
  }

  unloadLod(t) {
    if (t.lodObj) { this.scene.remove(t.lodObj); disposeTree(t.lodObj); }
    t.lodObj = null; t.lodState = 0;
    if (t.fullState !== 2) t.trees = null;
  }

  async loadFull(t) {
    t.fullState = 1; this.loading++;
    const dir = `${this.base}/tiles/${t.i}_${t.j}`;
    try {
      const [terr, walk, tex, gltf, mask, trees, street] = await Promise.all([
        fetchBuf(`${dir}/terrain.u16`).then(dec16),
        fetchBuf(`${dir}/walk.u16`).then(dec16),
        loadTexture(`${dir}/ground.jpg`, this.renderer),
        this.loader.loadAsync(`${dir}/full.glb`),
        loadMask(`${dir}/collision.png`),
        t.trees ? Promise.resolve(t.trees) : fetch(`${dir}/trees.json`).then((r) => r.json()),
        fetch(`${dir}/street.json`).then((r) => r.json()),
      ]);
      if (t.fullState !== 1) { tex.dispose(); return; }
      const m = this.mats, T = this.T, n = this.meta.tile_samples, ST = 2, rn = (n - 1) / ST + 1;
      const group = new THREE.Group();
      // terrain at 5 m, the tile's own 0.4 m photo
      const gmat = withNight(groundMaterial(tex, T / 4.2), { kind: 'ground', pool: 1.4 });
      const x0 = t.x0, z0 = t.z0;
      group.add(terrainChunk(rn, x0, z0, T, (r, c) => terr[r * ST * n + c * ST],
        (x, z) => [(x - x0) / T, 1 - (z - z0) / T], gmat, 3));
      const roofMat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.85 });
      gltf.scene.traverse((o) => {
        if (!o.isMesh) return;
        o.material.dispose?.();
        const nm = o.name;
        if (nm.startsWith('walls')) o.material = m.walls;
        else if (nm.startsWith('roofflat')) o.material = roofMat;
        else if (nm.startsWith('rooftin') || nm.startsWith('awnings')) o.material = m.roofTin;
        else if (nm.startsWith('signs')) o.material = m.signs;
        else if (nm.startsWith('water')) { o.material = m.water; o.receiveShadow = true; return; }
        else if (nm.startsWith('zebra')) { o.material = m.zebra; o.receiveShadow = true; return; }
        else o.material = m.plain;
        o.castShadow = true;
        o.receiveShadow = true;
      });
      group.add(gltf.scene);
      group.add(makeStreet(street));
      if (street.lamps?.length) group.add(lampHalos(street.lamps));
      group.userData = { tex, gmat, roofMat };
      t.full = group; t.walk = walk; t.mask = mask; t.trees = trees;
      this.scene.add(group);
      t.fullState = 2;
      this.applyVisibility(t);
    } catch (e) {
      console.warn('tile failed', t.i, t.j, e);
      t.fullState = 3;
    } finally {
      this.loading--;
    }
  }

  unloadFull(t) {
    if (t.full) {
      this.scene.remove(t.full);
      disposeTree(t.full);
      const u = t.full.userData;
      u.tex.dispose(); u.gmat.dispose(); u.roofMat.dispose();
    }
    t.full = null; t.walk = null; t.mask = null; t.fullState = 0;
    if (t.lodState !== 2) t.trees = null;
    this.applyVisibility(t);
  }

  // ---------------------------------------------------------------- queries
  ready(x, z) { const t = this.tileAt(x, z); return !!t && (t.fullState === 2 || t.fullState === 3); }

  waitFor(x, z) {
    return new Promise((res) => {
      const check = () => (this.ready(x, z) ? res() : setTimeout(check, 100));
      check();
    });
  }

  heightAt(x, z) {
    const t = this.tileAt(x, z);
    if (t && t.walk) {
      const n = this.meta.tile_samples, res = this.T / (n - 1);
      return bilinear(t.walk, n, n, (x - t.x0) / res, (z - t.z0) / res);
    }
    const L = this.lod;
    return bilinear(L.data, L.nx, L.ny, (x - this.E0) / L.res, (this.N1 + z) / L.res);
  }

  blockedAt(x, z) {
    if (x < this.E0 || x > this.E1 || -z < this.N0 || -z > this.N1) return true;
    const t = this.tileAt(x, z);
    if (!t || !t.full_ok) return true;           // only the detailed zones are walkable
    if (!t.mask) return false;
    const S = t.mask.size, r = Math.floor(((z - t.z0) / this.T) * S), c = Math.floor(((x - t.x0) / this.T) * S);
    if (r < 0 || c < 0 || r >= S || c >= S) return false;
    return t.mask.data[r * S + c] === 1;
  }
}

function bilinear(data, nx, ny, fx, fz) {
  const x0 = Math.min(nx - 2, Math.max(0, Math.floor(fx))), z0 = Math.min(ny - 2, Math.max(0, Math.floor(fz)));
  const tx = Math.min(1, Math.max(0, fx - x0)), tz = Math.min(1, Math.max(0, fz - z0));
  const a = data[z0 * nx + x0], b = data[z0 * nx + x0 + 1], c = data[(z0 + 1) * nx + x0], d = data[(z0 + 1) * nx + x0 + 1];
  return (a * (1 - tx) + b * tx) * (1 - tz) + (c * (1 - tx) + d * tx) * tz;
}

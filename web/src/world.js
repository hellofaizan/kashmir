// Loads the city-wide assets (coarse terrain, overview photo, night glow map, mountain
// backdrop), the shared materials, and starts the tile streamer.
import * as THREE from 'three';
import { groundMaterial, signMaterial, wallMaterial, waterMaterial } from './materials.js';
import { NIGHT, withNight, stars } from './night.js';
import { TileManager } from './tiles.js';

const tex = (url, renderer, srgb = true) => new THREE.TextureLoader().loadAsync(url).then((t) => {
  t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
  return t;
});
const u16 = (url) => fetch(url).then((r) => r.arrayBuffer()).then((b) => {
  const u = new Uint16Array(b), f = new Float32Array(u.length);
  for (let i = 0; i < u.length; i++) f[i] = u[i] / 50 - 100;
  return f;
});
const f32 = (url) => fetch(url).then((r) => r.arrayBuffer()).then((b) => new Float32Array(b));

export async function loadWorld(base, renderer, scene, onProgress) {
  const meta = await fetch(`${base}/meta.json`).then((r) => r.json());
  const [E0, E1, N0, N1] = meta.bounds;
  let done = 0;
  const step = (p) => p.then((v) => { onProgress(++done / 5, 'city overview'); return v; });
  const [lodData, overview, glow, far, farTex] = await Promise.all([
    step(u16(`${base}/lod_terrain.u16`)),
    step(tex(`${base}/overview.jpg`, renderer)),
    step(tex(`${base}/glow.jpg`, renderer, false)),
    step(f32(`${base}/far.bin`)),
    step(tex(`${base}/far.jpg`, renderer)),
  ]);
  NIGHT.glowMap.value = glow;
  NIGHT.glowB.value.set(E0, E1, N0, N1);

  // --- shared materials
  const plain = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.8 });
  plain.onBeforeCompile = (sh) => {
    // near-white vertex colour = clock faces: they glow at night
    sh.fragmentShader = sh.fragmentShader.replace('#include <color_fragment>', `#include <color_fragment>
      if (min(vColor.r, min(vColor.g, vColor.b)) > 0.9) totalEmissiveRadiance += vec3(1.0, 0.96, 0.82) * night * 1.6;`);
  };
  const mats = {
    walls: withNight(wallMaterial(), { kind: 'walls', pool: 1.5, wallFall: true }),
    signs: withNight(signMaterial(), { kind: 'signs' }),
    plain: withNight(plain, { kind: 'plain', pool: 1.2, yFall: true }),
    roofTin: withNight(new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.45, metalness: 0.35, side: THREE.DoubleSide }), { kind: 'tin', pool: 0.8 }),
    water: waterMaterial(),
    zebra: withNight(new THREE.MeshStandardMaterial({ color: 0xe8e6de, roughness: 0.8, polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 }), { kind: 'zebra', pool: 1.8 }),
    lodRoof: new THREE.MeshStandardMaterial({ map: overview, roughness: 0.85 }),
    overviewGround: withNight(groundMaterial(overview, (E1 - E0) / 4.2), { kind: 'ground', pool: 1.4 }),
    overviewUV: (x, z) => [(x - E0) / (E1 - E0), (-z - N0) / (N1 - N0)],
  };

  // --- mountain backdrop (60 km), sunk under the city area by the pipeline
  if (far) {
    const FN = meta.far.n, FS = meta.far.size;
    const fg = new THREE.PlaneGeometry(FS, FS, FN - 1, FN - 1);
    fg.rotateX(-Math.PI / 2);
    const fp = fg.attributes.position;
    for (let i = 0; i < fp.count; i++) fp.setY(i, far[i]);
    fg.computeVertexNormals();
    scene.add(new THREE.Mesh(fg, new THREE.MeshStandardMaterial({ map: farTex, roughness: 1 })));
  }

  const lt = meta.lod_terrain;
  const tiles = new TileManager({ base, meta, scene, renderer, mats, lodGrid: { data: lodData, nx: lt.nx, ny: lt.ny, res: lt.res } });
  const sky = stars();
  scene.add(sky);

  return {
    meta, tiles, water: mats.water, stars: sky,
    heightAt: (x, z) => tiles.heightAt(x, z),
    blockedAt: (x, z) => tiles.blockedAt(x, z),
  };
}

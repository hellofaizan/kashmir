// All visible trees of all loaded tiles in a few instanced meshes (one draw call per kind),
// rebuilt whenever the set of tiles with trees changes.
import * as THREE from 'three';

const KINDS = [
  // chinar: wide, rounded crown
  { canopy: new THREE.IcosahedronGeometry(1, 1), sy: 0.8, trunkFrac: 0.38, colors: [0x3f6b2a, 0x4d7a30, 0x56802f, 0x6b8a35] },
  // broadleaf (willow / walnut / misc)
  { canopy: new THREE.IcosahedronGeometry(1, 0), sy: 1.0, trunkFrac: 0.35, colors: [0x4a7034, 0x3c6430, 0x5a7d3a] },
  // poplar: tall narrow
  { canopy: new THREE.ConeGeometry(1, 1, 6), sy: 1.0, trunkFrac: 0.12, colors: [0x5d7d34, 0x6f8c3a, 0x4f7330] },
];
const trunkGeo = new THREE.CylinderGeometry(0.12, 0.2, 1, 5);
trunkGeo.translate(0, 0.5, 0);
const trunkMat = new THREE.MeshStandardMaterial({ color: 0x5a4636, roughness: 1 });
const crownMats = KINDS.map(() => new THREE.MeshStandardMaterial({ roughness: 0.9, flatShading: true }));

export class TreeLayer {
  constructor(scene) {
    this.scene = scene;
    this.meshes = [];
    this.count = 0;
  }

  rebuild(lists) {
    for (const m of this.meshes) { this.scene.remove(m); m.dispose(); }
    this.meshes = [];
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3(), col = new THREE.Color();
    const up = new THREE.Vector3(0, 1, 0);
    this.count = 0;
    KINDS.forEach((k, ki) => {
      let n = 0;
      for (const l of lists) for (const t of l) if (t[5] === ki) n++;
      if (!n) return;
      const crowns = new THREE.InstancedMesh(k.canopy, crownMats[ki], n);
      const trunks = new THREE.InstancedMesh(trunkGeo, trunkMat, n);
      let i = 0;
      for (const l of lists) for (const t of l) {
        if (t[5] !== ki) continue;
        const [x, y, z, r, h] = t;
        const rot = Math.abs((x * 12.9898 + z * 78.233) % 6.283);
        q.setFromAxisAngle(up, rot);
        const trunkH = h * k.trunkFrac + (ki === 2 ? 0 : r * 0.3);
        let cy, syy;
        if (ki === 2) { syy = h - trunkH; cy = trunkH + syy / 2; }
        else { syy = Math.min(r * k.sy, (h - trunkH) / 2); cy = h - syy; }
        p.set(x, y + cy, z); s.set(r, syy, r * (0.85 + 0.3 * ((rot * 7) % 1)));
        m4.compose(p, q, s); crowns.setMatrixAt(i, m4);
        col.setHex(k.colors[i % k.colors.length]).multiplyScalar(0.85 + 0.3 * ((rot * 3.7) % 1));
        crowns.setColorAt(i, col);
        p.set(x, y - 0.2, z); s.set(Math.max(0.6, r * 0.35), cy, Math.max(0.6, r * 0.35));
        m4.compose(p, q, s); trunks.setMatrixAt(i, m4);
        i++;
      }
      crowns.castShadow = trunks.castShadow = true;
      crowns.receiveShadow = true;
      crowns.computeBoundingSphere(); trunks.computeBoundingSphere();
      this.meshes.push(crowns, trunks);
      this.scene.add(crowns, trunks);
      this.count += n;
    });
  }
}

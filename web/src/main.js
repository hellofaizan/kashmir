import * as THREE from 'three';
import { Sky } from 'three/examples/jsm/objects/Sky.js';
import { loadWorld } from './world.js';
import { Player } from './player.js';
import { NIGHT, haloMaterial } from './night.js';
import { buildClockTower } from './clocktower.js';
import { buildModel } from './models.js';

const AREA = new URLSearchParams(location.search).get('area') || 'srinagar';
const BASE = `${import.meta.env.BASE_URL}data/${AREA}`;

const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 0.72;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
document.body.appendChild(renderer.domElement);

const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0xbdd0de, 250, 9000);
const camera = new THREE.PerspectiveCamera(70, window.innerWidth / window.innerHeight, 0.1, 30000);

// --- sky + sun (Srinagar, mid afternoon)
const sky = new Sky();
sky.scale.setScalar(50000);
const su = sky.material.uniforms;
su.turbidity.value = 4;
su.rayleigh.value = 1.2;
su.mieCoefficient.value = 0.004;
su.mieDirectionalG.value = 0.85;
scene.add(sky);
const deg = THREE.MathUtils.degToRad;
const sunDir = new THREE.Vector3().setFromSphericalCoords(1, deg(90 - 42), deg(215));
const moonDir = new THREE.Vector3().setFromSphericalCoords(1, deg(90 - 48), deg(130));
su.sunPosition.value.copy(sunDir);

const hemi = new THREE.HemisphereLight(0xcfe3ff, 0x6b5f4a, 1.1);
scene.add(hemi);
const sun = new THREE.DirectionalLight(0xfff1dc, 3.2);
sun.castShadow = true;
sun.shadow.mapSize.set(4096, 4096);
const SH = 110;
Object.assign(sun.shadow.camera, { left: -SH, right: SH, top: SH, bottom: -SH, near: 1, far: 800 });
sun.shadow.bias = -0.0004;
sun.shadow.normalBias = 0.6;
scene.add(sun, sun.target);
const lightDir = sunDir.clone();

const overlay = document.getElementById('overlay');
const go = document.getElementById('go');
const progress = document.getElementById('progress');
const hud = document.getElementById('hud');

const world = await loadWorld(BASE, renderer, scene, (p) => (progress.textContent = `city overview ${Math.round(p * 100)}%`));
document.getElementById('attr').textContent = world.meta.attribution;
// stream the tiles around the spawn point before letting the player in
{
  const { x, z } = world.meta.spawn;
  const pump = setInterval(() => {
    world.tiles.update(x, z, 1);
    progress.textContent = `streaming Lal Chowk… ${world.tiles.stats.full} tiles`;
  }, 100);
  await world.tiles.waitFor(x, z);
  clearInterval(pump);
}
progress.textContent = '';
go.textContent = 'Click to start walking';

const clockTower = world.meta.clocktower ? buildClockTower(world.meta.clocktower) : null;
if (clockTower) scene.add(clockTower);
const landmarks3d = (world.meta.models || []).map(buildModel).filter(Boolean);
landmarks3d.forEach((m) => scene.add(m));
const player = new Player(camera, renderer.domElement, world);
// landmark hotkeys 1..9
const lmList = document.getElementById('landmarks');
if (lmList) lmList.innerHTML = world.meta.landmarks.map((l, i) => `<kbd>${i + 1}</kbd> ${l.name}`).join('<br>');
addEventListener('keydown', (e) => {
  const n = Number(e.key);
  const lm = world.meta.landmarks[n - 1];
  if (n >= 1 && lm) player.teleport(lm.x, lm.z);
});

// --- day / night (N toggles, ?night in the URL starts at night)
let nightTarget = new URLSearchParams(location.search).has('night') ? 1 : 0;
NIGHT.night.value = nightTarget;
addEventListener('keydown', (e) => { if (e.code === 'KeyN') nightTarget = 1 - nightTarget; });
const towerLight = new THREE.PointLight(0xfff0dc, 0, 40, 1.6);
const tw = world.meta.landmarks[0];
towerLight.position.set(tw.x + 4, world.heightAt(tw.x, tw.z) + 3, tw.z + 4);
scene.add(towerLight);
const C = (h) => new THREE.Color(h);
const DAY = { fog: C(0xbdd0de), hemiSky: C(0xcfe3ff), hemiGnd: C(0x6b5f4a) };
const NGT = { fog: C(0x0b1322), hemiSky: C(0x34466e), hemiGnd: C(0x1a1712) };
const tmpC = new THREE.Color();
const NIGHT_BG = new THREE.Color(0x060b18);
function applyTime(n) {
  const sm = n * n * (3 - 2 * n);
  // sun sinks below the horizon (gives a dusk sky on the way)
  const elev = 42 - 56 * sm;
  su.sunPosition.value.setFromSphericalCoords(1, deg(90 - elev), deg(215 + 40 * sm));
  su.rayleigh.value = THREE.MathUtils.lerp(1.2, 0.25, sm);
  su.turbidity.value = THREE.MathUtils.lerp(4, 1, sm);
  su.mieCoefficient.value = 0.004 * (1 - 0.7 * sm);
  // directional light: sun by day, moon by night (zero at the crossover)
  if (sm < 0.5) { lightDir.copy(sunDir); sun.color.set(0xfff1dc); sun.intensity = 3.2 * (1 - sm * 2); }
  else { lightDir.copy(moonDir); sun.color.set(0x9db4ff); sun.intensity = 0.5 * (sm * 2 - 1); }
  hemi.intensity = THREE.MathUtils.lerp(1.1, 0.16, sm);
  hemi.color.copy(DAY.hemiSky).lerp(NGT.hemiSky, sm);
  hemi.groundColor.copy(DAY.hemiGnd).lerp(NGT.hemiGnd, sm);
  scene.fog.color.copy(tmpC.copy(DAY.fog).lerp(NGT.fog, sm));
  scene.fog.near = THREE.MathUtils.lerp(250, 120, sm);
  scene.fog.far = THREE.MathUtils.lerp(9000, 3500, sm);
  renderer.toneMappingExposure = THREE.MathUtils.lerp(0.72, 0.85, sm);
  NIGHT.night.value = sm;
  haloMaterial.opacity = THREE.MathUtils.clamp(sm * 1.4 - 0.2, 0, 1);
  world.stars.material.opacity = THREE.MathUtils.clamp(sm * 2 - 1, 0, 1);
  towerLight.intensity = 6 * sm;
  // the Sky shader goes flat grey below the horizon: swap to a deep blue background late in the transition
  sky.visible = sm < 0.8;
  scene.background = sm < 0.8 ? null : NIGHT_BG;
}
let nightNow = nightTarget;
applyTime(nightNow);
window.__k3d = { clockTower, landmarks3d, THREE, scene, camera, renderer, world, player, NIGHT, setNight: (v) => (nightTarget = v) }; // debugging hook
player.onLock = (locked) => (overlay.style.display = locked ? 'none' : 'flex');
overlay.addEventListener('click', () => player.lock());

window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

// --- adaptive resolution: drop the render scale on slow machines, raise it when there's headroom
const maxRatio = Math.min(window.devicePixelRatio, 1.5);
let ratio = renderer.getPixelRatio(), aT = 0, aF = 0;
function adaptResolution(dt) {
  if (document.hidden) { aT = 0; aF = 0; return; }
  aT += dt; aF++;
  if (aT < 2) return;
  const f = aF / aT;
  aT = 0; aF = 0;
  const next = f < 38 ? Math.max(0.5, ratio - 0.15) : f > 57 ? Math.min(maxRatio, ratio + 0.1) : ratio;
  if (Math.abs(next - ratio) > 0.01) { ratio = next; renderer.setPixelRatio(ratio); }
}

const clock = new THREE.Clock();
let fpsT = 0, frames = 0, fps = 0;
const { lat, lon } = world.meta.origin;
const mLat = 110944, mLon = 111320 * Math.cos((lat * Math.PI) / 180);

function frame() {
  const dt = Math.min(clock.getDelta(), 0.1);
  player.update(dt);
  world.tiles.update(camera.position.x, camera.position.z, dt);
  clockTower?.userData.update();
  landmarks3d[0]?.userData.update();   // shared night materials: one call updates all models
  adaptResolution(dt);
  world.water.userData.uniforms.time.value += dt;
  if (nightNow !== nightTarget) {
    nightNow = nightTarget > nightNow ? Math.min(nightTarget, nightNow + dt / 3) : Math.max(nightTarget, nightNow - dt / 3);
    applyTime(nightNow);
  }

  // shadow camera follows the player, snapped to texels to avoid shimmering
  const p = camera.position;
  const texel = (2 * SH) / sun.shadow.mapSize.x;
  const tx = Math.round(p.x / texel) * texel, tz = Math.round(p.z / texel) * texel;
  sun.target.position.set(tx, 0, tz);
  sun.position.set(tx, 0, tz).addScaledVector(lightDir, 400);

  renderer.render(scene, camera);

  frames++; fpsT += dt;
  if (fpsT > 0.5) {
    fps = Math.round(frames / fpsT); frames = 0; fpsT = 0;
    const la = (lat - p.z / mLat).toFixed(5), lo = (lon + p.x / mLon).toFixed(5);
    const dist = Math.hypot(p.x, p.z).toFixed(0);
    const st = world.tiles.stats;
    hud.innerHTML = `${player.fly ? 'FLY' : 'WALK'} · ${nightTarget ? 'NIGHT' : 'DAY'} · ${fps} fps · scale ${ratio.toFixed(2)}`
      + `<br>${la}°N ${lo}°E · ${dist} m from Ghanta Ghar`
      + `<br>tiles: ${st.full} full · ${st.lod} lod${st.loading ? ` · loading ${st.loading}` : ''} · trees ${world.tiles.trees.count}`;
  }
}
renderer.setAnimationLoop(frame);
window.__k3d.frame = frame; // lets tests step frames when the tab is hidden

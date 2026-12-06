// First-person walking (ground following + building/water collision) and a free fly mode.
import * as THREE from 'three';
import { PointerLockControls } from 'three/examples/jsm/controls/PointerLockControls.js';

const EYE = 1.7, RADIUS = 0.35, WALK = 4.2, RUN = 10, FLY = 40;

export class Player {
  constructor(camera, dom, world) {
    this.camera = camera;
    this.world = world;
    this.controls = new PointerLockControls(camera, dom);
    this.keys = {};
    this.fly = false;
    this.onLock = () => {};
    this.controls.addEventListener('lock', () => this.onLock(true));
    this.controls.addEventListener('unlock', () => this.onLock(false));
    addEventListener('keydown', (e) => {
      this.keys[e.code] = true;
      if (e.code === 'KeyF') this.toggleFly();
      if (e.code === 'KeyT') this.spawn();
    });
    addEventListener('keyup', (e) => (this.keys[e.code] = false));
    this.spawn();
  }

  lock() { this.controls.lock(); }

  // jump anywhere in the city; the exact spot is fixed up once that tile's collision has streamed in
  teleport(x, z) {
    this.fly = false;
    this.pending = { x, z };
    this.camera.position.set(x, this.world.heightAt(x, z) + EYE, z);
  }

  nearestFree(x0, z0) {
    let x = x0, z = z0;
    for (let r = 0, a = 0; r < 80 && !this.free(x, z); r += 0.25, a += 0.6) {
      x = x0 + Math.cos(a) * r; z = z0 + Math.sin(a) * r;
    }
    return [x, z];
  }

  spawn() {
    const { spawn, landmarks } = this.world.meta;
    // spiral out to the nearest walkable spot in case the spawn point is blocked
    const [sx, sz] = this.nearestFree(spawn.x, spawn.z);
    this.camera.position.set(sx, this.world.heightAt(sx, sz) + EYE, sz);
    const t = landmarks[0];
    this.camera.lookAt(t.x, this.camera.position.y + 6, t.z);
    this.fly = false;
  }

  toggleFly() {
    this.fly = !this.fly;
    if (!this.fly) {
      // drop back to the ground somewhere walkable
      const p = this.camera.position;
      if (this.world.blockedAt(p.x, p.z)) this.spawn();
    } else {
      this.camera.position.y += 30;
    }
  }

  free(x, z) {
    const b = this.world.blockedAt;
    if (b(x, z)) return false;
    for (let a = 0; a < 8; a++) {
      const t = (a / 8) * Math.PI * 2;
      if (b(x + Math.cos(t) * RADIUS, z + Math.sin(t) * RADIUS)) return false;
    }
    return true;
  }

  update(dt) {
    if (this.pending && this.world.tiles.ready(this.pending.x, this.pending.z)) {
      const [x, z] = this.nearestFree(this.pending.x, this.pending.z);
      this.camera.position.set(x, this.world.heightAt(x, z) + EYE, z);
      this.pending = null;
    }
    const k = this.keys;
    const f = (k.KeyW || k.ArrowUp ? 1 : 0) - (k.KeyS || k.ArrowDown ? 1 : 0);
    const r = (k.KeyD || k.ArrowRight ? 1 : 0) - (k.KeyA || k.ArrowLeft ? 1 : 0);
    const p = this.camera.position;
    const fwd = new THREE.Vector3();
    this.camera.getWorldDirection(fwd);

    if (this.fly) {
      const speed = FLY * (k.ShiftLeft || k.ShiftRight ? 4 : 1) * dt;
      const right = new THREE.Vector3().crossVectors(fwd, this.camera.up).normalize();
      p.addScaledVector(fwd, f * speed).addScaledVector(right, r * speed);
      if (k.Space) p.y += speed;
      if (k.KeyC) p.y -= speed;
      p.y = Math.max(p.y, this.world.heightAt(p.x, p.z) + 1);
      return;
    }

    fwd.y = 0; fwd.normalize();
    const right = new THREE.Vector3(-fwd.z, 0, fwd.x);
    const move = new THREE.Vector3().addScaledVector(fwd, f).addScaledVector(right, r);
    if (move.lengthSq() > 0) {
      move.normalize().multiplyScalar((k.ShiftLeft || k.ShiftRight ? RUN : WALK) * dt);
      // slide along walls: try full move, then each axis
      if (this.free(p.x + move.x, p.z + move.z)) { p.x += move.x; p.z += move.z; }
      else if (this.free(p.x + move.x, p.z)) p.x += move.x;
      else if (this.free(p.x, p.z + move.z)) p.z += move.z;
    }
    const target = this.world.heightAt(p.x, p.z) + EYE;
    p.y += (target - p.y) * Math.min(1, dt * 12);
  }
}

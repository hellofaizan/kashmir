"""Minimal glTF 2.0 binary (.glb) writer: named meshes with position, normal,
uv, colour attributes and uint32 indices. Materials are assigned in three.js by
mesh name, so none are written here."""
import json
import struct

import numpy as np


class MeshBuilder:
    """Accumulates triangles. Positions in three.js space (x east, y up, z south)."""

    def __init__(self):
        self.pos, self.nrm, self.uv, self.col, self.idx = [], [], [], [], []
        self.n = 0

    def add(self, pos, nrm, uv, col, idx):
        pos = np.asarray(pos, np.float32).reshape(-1, 3)
        k = len(pos)
        self.pos.append(pos)
        self.nrm.append(np.asarray(nrm, np.float32).reshape(k, 3))
        self.uv.append(np.asarray(uv, np.float32).reshape(k, 2))
        c = np.asarray(col, np.float32)
        if c.ndim == 1:
            c = np.tile(c, (k, 1))
        self.col.append(c.reshape(k, 3))
        self.idx.append(np.asarray(idx, np.uint32).reshape(-1) + self.n)
        self.n += k

    def empty(self):
        return self.n == 0

    def arrays(self):
        return (np.concatenate(self.pos), np.concatenate(self.nrm), np.concatenate(self.uv),
                np.concatenate(self.col), np.concatenate(self.idx))


def write_glb(path, meshes):
    """meshes: list of (name, MeshBuilder)."""
    gltf = {"asset": {"version": "2.0", "generator": "kashmir3d"}, "scene": 0,
            "scenes": [{"nodes": []}], "nodes": [], "meshes": [],
            "buffers": [], "bufferViews": [], "accessors": []}
    blob = bytearray()

    def add_view(arr, target):
        nonlocal blob
        while len(blob) % 4:
            blob.append(0)
        off = len(blob)
        b = arr.tobytes()
        blob += b
        gltf["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": len(b), "target": target})
        return len(gltf["bufferViews"]) - 1

    def add_acc(arr, ctype, typ, target, minmax=False):
        v = add_view(arr, target)
        acc = {"bufferView": v, "componentType": ctype, "count": int(len(arr)), "type": typ}
        if minmax:
            acc["min"] = arr.min(axis=0).tolist()
            acc["max"] = arr.max(axis=0).tolist()
        gltf["accessors"].append(acc)
        return len(gltf["accessors"]) - 1

    for name, mb in meshes:
        if mb.empty():
            continue
        p, nm, uv, c, ix = mb.arrays()
        attrs = {
            "POSITION": add_acc(p, 5126, "VEC3", 34962, True),
            "NORMAL": add_acc(nm, 5126, "VEC3", 34962),
            "TEXCOORD_0": add_acc(uv, 5126, "VEC2", 34962),
            "COLOR_0": add_acc(c, 5126, "VEC3", 34962),
        }
        ia = add_acc(ix, 5125, "SCALAR", 34963)
        gltf["meshes"].append({"name": name, "primitives": [{"attributes": attrs, "indices": ia}]})
        gltf["nodes"].append({"name": name, "mesh": len(gltf["meshes"]) - 1})
        gltf["scenes"][0]["nodes"].append(len(gltf["nodes"]) - 1)

    while len(blob) % 4:
        blob.append(0)
    gltf["buffers"].append({"byteLength": len(blob)})
    js = json.dumps(gltf, separators=(",", ":")).encode()
    while len(js) % 4:
        js += b" "
    total = 12 + 8 + len(js) + 8 + len(blob)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))

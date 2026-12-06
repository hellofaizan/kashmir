"""Shared mesh-building helpers: extruded walls, flat/pitched roofs, colours, the clock tower."""
import hashlib
import math
import re

import mapbox_earcut as earcut
import numpy as np
from shapely.geometry import Polygon
from shapely.geometry.polygon import orient

from glb import MeshBuilder


def zero_uv(e, n):
    return [0.0, 0.0]

FLOOR = 3.1


def h01(*key):
    """Deterministic hash -> [0, 1)."""
    s = hashlib.md5(repr(key).encode()).digest()
    return int.from_bytes(s[:4], "little") / 2**32


def fix_winding(pos, idx, nrm):
    tri = idx.reshape(-1, 3)
    a, b, c = pos[tri[:, 0]], pos[tri[:, 1]], pos[tri[:, 2]]
    fn = np.cross(b - a, c - a)
    flip = (fn * nrm[tri[:, 0]]).sum(1) < 0
    tri[flip] = tri[flip][:, [0, 2, 1]]
    return tri.reshape(-1)


def v3(e, y, n):
    return [e, y, -n]


def add_flat(mb, poly, y, color, up=True, uv_fn=zero_uv):
    """Triangulate polygon (with holes) at height y."""
    poly = orient(poly, 1.0)
    rings = [np.asarray(poly.exterior.coords[:-1])] + [np.asarray(r.coords[:-1]) for r in poly.interiors]
    rings = [r for r in rings if len(r) >= 3]
    if not rings:
        return
    verts = np.concatenate(rings).astype(np.float64)
    ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
    tri = earcut.triangulate_float64(verts, ends).astype(np.uint32)
    if len(tri) == 0:
        return
    pos = np.array([v3(e, y, n) for e, n in verts], np.float32)
    nrm = np.tile([0, 1 if up else -1, 0], (len(pos), 1)).astype(np.float32)
    uv = np.array([uv_fn(e, n) for e, n in verts], np.float32)
    mb.add(pos, nrm, uv, color, fix_winding(pos, tri, nrm))


def add_walls(mb, poly, y0, y1, color, base, uscale=3.0, uoff=0.0):
    """Extrude every ring of poly from y0 to y1. UVs in bays/floors."""
    poly = orient(poly, 1.0)
    for ring in [poly.exterior, *poly.interiors]:
        c = np.asarray(ring.coords)
        along = 0.0
        P, Nn, U, I = [], [], [], []
        for i in range(len(c) - 1):
            (e0, n0), (e1, n1) = c[i], c[i + 1]
            de, dn = e1 - e0, n1 - n0
            L = math.hypot(de, dn)
            if L < 0.05:
                continue
            nx, nz = dn / L, de / L   # outward normal (three.js x, z)
            k = len(P)
            P += [v3(e0, y0, n0), v3(e1, y0, n1), v3(e1, y1, n1), v3(e0, y1, n0)]
            Nn += [[nx, 0, nz]] * 4
            u0, u1 = uoff + along / uscale, uoff + (along + L) / uscale
            vb, vt = (y0 - base) / FLOOR, (y1 - base) / FLOOR
            U += [[u0, vb], [u1, vb], [u1, vt], [u0, vt]]
            I += [k, k + 1, k + 2, k, k + 2, k + 3]
            along += L
        if P:
            P = np.array(P, np.float32)
            Nn = np.array(Nn, np.float32)
            mb.add(P, Nn, U, color, fix_winding(P, np.array(I, np.uint32), Nn))


def add_tris(mb, pts3, color, uv=None, uv_fn=zero_uv):
    """Planar polygon fan (pts3 in three.js coords), normal from geometry."""
    P = np.array(pts3, np.float32)
    nrm = np.cross(P[1] - P[0], P[2] - P[0])
    nrm /= np.linalg.norm(nrm) + 1e-9
    if nrm[1] < -0.01:  # roof faces point up
        nrm = -nrm
    I = []
    for i in range(1, len(P) - 1):
        I += [0, i, i + 1]
    Nn = np.tile(nrm, (len(P), 1))
    if uv is None:
        uv = [uv_fn(p[0], -p[2]) for p in P]
    mb.add(P, Nn, uv, color, fix_winding(P, np.array(I, np.uint32), Nn))


def add_box_faces(mb, cx, cz, hw, hd, y0, y1, color, ang=0.0):
    """Oriented box (three.js coords). Used for landmark pieces."""
    ca, sa = math.cos(ang), math.sin(ang)
    corners = [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)]
    pts = [(cx + x * ca - z * sa, cz + x * sa + z * ca) for x, z in corners]
    poly = Polygon([(x, -z) for x, z in pts])  # back to (east, north)
    add_walls(mb, poly, y0, y1, color, y0)
    add_flat(mb, poly, y1, color)


WALLS = [  # Srinagar facades: brick, cream plaster, whitewash, ochre, grey
    (0.55, 0.30, 0.22), (0.62, 0.36, 0.26), (0.85, 0.80, 0.68), (0.90, 0.88, 0.82),
    (0.86, 0.75, 0.55), (0.68, 0.66, 0.62), (0.80, 0.70, 0.62), (0.74, 0.78, 0.72),
]


TIN = [  # corrugated tin roofs
    (0.22, 0.42, 0.26), (0.18, 0.36, 0.22), (0.52, 0.17, 0.13), (0.60, 0.62, 0.64),
    (0.45, 0.47, 0.50), (0.24, 0.40, 0.30), (0.36, 0.22, 0.16), (0.55, 0.56, 0.55),
]


NAMED = {"red": (0.6, 0.22, 0.16), "green": (0.22, 0.45, 0.25), "white": (0.92, 0.92, 0.9),
         "brown": (0.45, 0.3, 0.2), "grey": (0.6, 0.6, 0.6), "gray": (0.6, 0.6, 0.6),
         "yellow": (0.9, 0.8, 0.45), "blue": (0.25, 0.35, 0.6), "beige": (0.85, 0.78, 0.62)}


def parse_colour(v):
    if not v:
        return None
    v = v.strip().lower()
    if v in NAMED:
        return NAMED[v]
    m = re.fullmatch(r"#?([0-9a-f]{6})", v)
    if m:
        x = int(m.group(1), 16)
        return ((x >> 16) / 255, ((x >> 8) & 255) / 255, (x & 255) / 255)
    return None


def parse_m(v):
    if not v:
        return None
    m = re.match(r"\s*([0-9.]+)", str(v))
    try:
        return float(m.group(1)) if m else None
    except ValueError:
        return None


ROAD_W = {"motorway": 16, "trunk": 14, "primary": 12, "secondary": 10, "tertiary": 8,
          "unclassified": 6, "residential": 6, "living_street": 5, "service": 4.5,
          "pedestrian": 6, "footway": 2.5, "path": 2, "steps": 2.5, "cycleway": 2.5,
          "track": 3, "road": 6}


MAIN = {"trunk", "primary", "secondary", "tertiary", "motorway"}


FOOT = {"footway", "path", "steps", "cycleway", "pedestrian", "track"}


def road_width(t):
    hw = t.get("highway", "").replace("_link", "")
    w = parse_m(t.get("width"))
    if w and 2 <= w <= 30:
        return w
    lanes = parse_m(t.get("lanes"))
    if lanes and hw not in FOOT:
        return max(lanes * 3.3, ROAD_W.get(hw, 6))
    return ROAD_W.get(hw)


def add_pitched_roof(mbr, mbw, rect, top, wall_col, tin_col, hip):
    """Gable or hip roof on the oriented rectangle (with eaves)."""
    rect = rect.buffer(0.45, join_style=2)
    c = np.asarray(rect.exterior.coords)[:4]
    l01 = np.linalg.norm(c[1] - c[0])
    l12 = np.linalg.norm(c[2] - c[1])
    if l12 > l01:  # make c0-c1 the long side
        c = np.roll(c, -1, axis=0)
        l01, l12 = l12, l01
    rh = float(np.clip(l12 * 0.32, 1.0, 4.5))
    y0, y1 = top, top + rh
    r0 = (c[3] + c[0]) / 2
    r1 = (c[1] + c[2]) / 2
    if hip:
        d = (r1 - r0) / max(np.linalg.norm(r1 - r0), 1e-6)
        inset = min(l12 / 2, l01 / 2 - 0.1)
        r0, r1 = r0 + d * inset, r1 - d * inset
    P = lambda q, y: v3(q[0], y, q[1])
    add_tris(mbr, [P(c[0], y0), P(c[1], y0), P(r1, y1), P(r0, y1)], tin_col)
    add_tris(mbr, [P(c[2], y0), P(c[3], y0), P(r0, y1), P(r1, y1)], tin_col)
    if hip:
        add_tris(mbr, [P(c[1], y0), P(c[2], y0), P(r1, y1)], tin_col)
        add_tris(mbr, [P(c[3], y0), P(c[0], y0), P(r0, y1)], tin_col)
    else:
        for a, b, r in ((c[1], c[2], r1), (c[3], c[0], r0)):
            pts = [P(a, y0), P(b, y0), P(r, y1)]
            Pn = np.array(pts, np.float32)
            nrm = np.cross(Pn[1] - Pn[0], Pn[2] - Pn[0])
            nrm /= np.linalg.norm(nrm) + 1e-9
            mid = (a + b) / 2
            out = np.array([mid[0] - (r0 + r1)[0] / 2, 0, -(mid[1] - (r0 + r1)[1] / 2)])
            if np.dot(nrm, out) < 0:
                nrm = -nrm
            # uoff=0 and v>=1 so the shader draws plain wall (no windows) for gable ends
            mbw.add(Pn, np.tile(nrm, (3, 1)), [[0, 50], [0, 50], [0, 50]], wall_col,
                    fix_winding(Pn, np.array([0, 1, 2], np.uint32), np.tile(nrm, (3, 1))))
    # roof underside (eaves) so it doesn't look paper thin from below
    add_tris(mbr, [P(c[3], y0 - 0.02), P(c[2], y0 - 0.02), P(c[1], y0 - 0.02), P(c[0], y0 - 0.02)], tuple(x * 0.5 for x in tin_col))


def build_clock_tower(tower, ground_y):
    """Ghanta Ghar: red brick shaft, cream clock stage with 4 faces, green pyramid roof."""
    mb = MeshBuilder()
    rect = tower.minimum_rotated_rectangle
    c = np.asarray(rect.exterior.coords)[:4]
    side = float(max(3.2, min(np.linalg.norm(c[1] - c[0]), np.linalg.norm(c[2] - c[1]))))
    ang = math.atan2(c[1][1] - c[0][1], c[1][0] - c[0][0])
    cx, cn = tower.centroid.x, tower.centroid.y
    cz = -cn
    hw = side / 2
    a3 = -ang  # rotation in three.js xz (z flipped)
    brick = (0.58, 0.22, 0.15)
    trim = (0.88, 0.84, 0.74)
    green = (0.16, 0.42, 0.24)
    y = ground_y
    add_box_faces(mb, cx, cz, hw + 1.6, hw + 1.6, y - 1, y + 0.45, (0.62, 0.6, 0.56), a3)  # platform
    add_box_faces(mb, cx, cz, hw + 0.9, hw + 0.9, y + 0.45, y + 0.9, (0.7, 0.68, 0.62), a3)
    add_box_faces(mb, cx, cz, hw + 0.3, hw + 0.3, y + 0.9, y + 2.4, brick, a3)          # plinth
    add_box_faces(mb, cx, cz, hw, hw, y + 2.4, y + 16.0, brick, a3)                     # shaft
    for yy in (y + 6.0, y + 11.0):
        add_box_faces(mb, cx, cz, hw + 0.12, hw + 0.12, yy, yy + 0.35, trim, a3)        # bands
    add_box_faces(mb, cx, cz, hw + 0.35, hw + 0.35, y + 16.0, y + 16.5, trim, a3)       # cornice
    add_box_faces(mb, cx, cz, hw + 0.15, hw + 0.15, y + 16.5, y + 19.8, trim, a3)       # clock stage
    add_box_faces(mb, cx, cz, hw + 0.45, hw + 0.45, y + 19.8, y + 20.2, brick, a3)      # eave
    # pyramid roof + finial
    s = hw + 0.6
    ca, sa = math.cos(a3), math.sin(a3)
    corners = [(cx + x * ca - z * sa, cz + x * sa + z * ca) for x, z in ((-s, -s), (s, -s), (s, s), (-s, s))]
    apex = [cx, y + 23.6, cz]
    for i in range(4):
        p0, p1 = corners[i], corners[(i + 1) % 4]
        add_tris(mb, [[p0[0], y + 20.2, p0[1]], [p1[0], y + 20.2, p1[1]], apex], green)
    add_box_faces(mb, cx, cz, 0.12, 0.12, y + 23.4, y + 25.0, (0.75, 0.62, 0.25), a3)
    # clock faces (white discs with dark hands) on four sides
    fy = y + 18.15
    R = min(0.95, hw * 0.85)
    for k in range(4):
        th = a3 + k * math.pi / 2
        nx, nz = -math.sin(th), math.cos(th)    # outward
        tx, tz = math.cos(th), math.sin(th)     # tangent
        d = hw + 0.17
        ox, oz = cx + nx * d, cz + nz * d
        ring = [[ox + tx * R * math.cos(q), fy + R * math.sin(q), oz + tz * R * math.cos(q)]
                for q in np.linspace(0, 2 * math.pi, 20, endpoint=False)]
        P = np.array([[ox, fy, oz]] + ring, np.float32)
        I = []
        for i in range(20):
            I += [0, 1 + i, 1 + (i + 1) % 20]
        nr = np.tile([nx, 0, nz], (len(P), 1)).astype(np.float32)
        mb.add(P, nr, np.zeros((len(P), 2)), (0.95, 0.95, 0.92), fix_winding(P, np.array(I, np.uint32), nr))
        # hands: hour (short, to 10) and minute (long, to 2)
        for ln, q, wd in ((R * 0.55, math.radians(150), 0.07), (R * 0.85, math.radians(30), 0.05)):
            ex, ey = math.cos(q) * ln, math.sin(q) * ln
            px_, py_ = -math.sin(q) * wd, math.cos(q) * wd
            o = 0.02
            pts = [[ox + nx * o + tx * (px_), fy + py_, oz + nz * o + tz * (px_)],
                   [ox + nx * o + tx * (ex + px_), fy + ey + py_, oz + nz * o + tz * (ex + px_)],
                   [ox + nx * o + tx * (ex - px_), fy + ey - py_, oz + nz * o + tz * (ex - px_)],
                   [ox + nx * o + tx * (-px_), fy - py_, oz + nz * o + tz * (-px_)]]
            P = np.array(pts, np.float32)
            nr = np.tile([nx, 0, nz], (4, 1)).astype(np.float32)
            mb.add(P, nr, np.zeros((4, 2)), (0.08, 0.08, 0.08),
                   fix_winding(P, np.array([0, 1, 2, 0, 2, 3], np.uint32), nr))
    return mb

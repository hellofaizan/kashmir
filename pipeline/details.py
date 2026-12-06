"""M2 street details: split merged blocks into shop-sized buildings, 3D signboards,
blade signs, tin awnings, bund railings, street lamps, electric poles and
rooftop water tanks."""
import math

import numpy as np
from shapely import STRtree
from shapely.geometry import Point, Polygon
from shapely.geometry.polygon import orient

from glb import MeshBuilder
from osm import iter_polys

INSTITUTIONAL = {"school", "college", "university", "hospital", "government", "mosque", "religious",
                 "stadium", "Stadium", "public", "civic", "church", "temple", "shrine", "office", "hotel"}

SIGN_COLOURS = [(0.78, 0.10, 0.10), (0.10, 0.32, 0.68), (0.95, 0.78, 0.12), (0.08, 0.45, 0.22),
                (0.94, 0.94, 0.90), (0.88, 0.38, 0.08), (0.10, 0.10, 0.12), (0.55, 0.12, 0.45),
                (0.05, 0.55, 0.65)]
TANK_COLOURS = [(0.07, 0.07, 0.07)] * 7 + [(0.15, 0.3, 0.6), (0.15, 0.3, 0.6), (0.85, 0.85, 0.82)]


def split_long(bld, h01):
    """Google/MS footprints often merge a whole row of shops into one long block.
    Cut long blocks across their long axis into 5.5-11 m strips, each its own building."""
    out = []
    for p, t, oid in bld:
        if (t.get("building") in INSTITUTIONAL or p.area > 6000 or t.get("height")
                or t.get("building:levels")):
            out.append((p, t, oid))
            continue
        rect = p.minimum_rotated_rectangle
        c = np.asarray(rect.exterior.coords)[:4]
        a, b = c[1] - c[0], c[2] - c[1]
        la, lb = np.linalg.norm(a), np.linalg.norm(b)
        if la < lb:
            a, b, la, lb = b, a, lb, la
        if la < 20 or lb > 45:
            out.append((p, t, oid))
            continue
        u, v = a / la, b / lb
        ctr = c.mean(axis=0)
        s, k = -la / 2, 0
        while s < la / 2 - 0.5:
            wdt = 5.5 + 5.5 * h01(oid, "w", k)
            s1 = min(la / 2 + 1, s + wdt)
            if la / 2 - s1 < 4:  # don't leave a sliver at the end
                s1 = la / 2 + 1
            hw = lb / 2 + 1
            strip = Polygon([ctr + u * s - v * hw, ctr + u * s1 - v * hw, ctr + u * s1 + v * hw, ctr + u * s + v * hw])
            for q in iter_polys(p.intersection(strip)):
                if q.area >= 6:
                    out.append((q, t, f"{oid}_{k}"))
            s, k = s1, k + 1
    return out


# ------------------------------------------------------------------ helpers
def v3(e, y, n):
    return [e, y, -n]


def quad(mb, pts, nrm, uv, col):
    from geom import fix_winding
    P = np.array(pts, np.float32)
    Nn = np.tile(np.asarray(nrm, np.float32), (4, 1))
    mb.add(P, Nn, uv, col, fix_winding(P, np.array([0, 1, 2, 0, 2, 3], np.uint32), Nn))


def board(mb, a0, a1, o, d0, d1, y0, y1, col, uv_front):
    """Box sticking out of a wall: a0..a1 along the wall (EN), o = outward unit normal (EN)."""
    f0, f1 = a0 + o * d1, a1 + o * d1
    b0, b1 = a0 + o * d0, a1 + o * d0
    n_out = [o[0], 0, -o[1]]
    quad(mb, [v3(f0[0], y0, f0[1]), v3(f1[0], y0, f1[1]), v3(f1[0], y1, f1[1]), v3(f0[0], y1, f0[1])],
         n_out, uv_front, col)
    side = [[0, -1], [0, -1], [0, -1], [0, -1]]
    dark = tuple(c * 0.7 for c in col)
    quad(mb, [v3(b0[0], y1, b0[1]), v3(b1[0], y1, b1[1]), v3(f1[0], y1, f1[1]), v3(f0[0], y1, f0[1])], [0, 1, 0], side, dark)
    quad(mb, [v3(b0[0], y0, b0[1]), v3(b1[0], y0, b1[1]), v3(f1[0], y0, f1[1]), v3(f0[0], y0, f0[1])], [0, -1, 0], side, dark)
    d = (a1 - a0) / (np.linalg.norm(a1 - a0) + 1e-9)
    for e0, e1, sgn in ((b0, f0, -1), (b1, f1, 1)):
        quad(mb, [v3(e0[0], y0, e0[1]), v3(e1[0], y0, e1[1]), v3(e1[0], y1, e1[1]), v3(e0[0], y1, e0[1])],
             [sgn * d[0], 0, -sgn * d[1]], side, dark)


# ------------------------------------------------------------------ shopfronts
def shopfronts(shops, rt, bt, h01, tin_colours):
    """Signboards + awnings on shop walls that face a street. rt/bt: STRtrees of road lines / footprints."""
    signs, awnings = MeshBuilder(), MeshBuilder()
    n_signs = 0
    fronts = []  # [x, z, nx, nz, width] in three.js coords, for night-time light spill
    for p, base, levels, oid in shops:
        c = np.asarray(orient(p, 1.0).exterior.coords)
        for i in range(len(c) - 1):
            e0, e1 = c[i], c[i + 1]
            L = float(np.linalg.norm(e1 - e0))
            if L < 2.5:
                continue
            d = (e1 - e0) / L
            o = np.array([d[1], -d[0]])  # outward (CCW ring)
            mid = (e0 + e1) / 2
            probe = Point(*(mid + o * 3.0))
            if len(bt.query(probe, predicate="intersects")):
                continue
            if not len(rt.query(probe, predicate="dwithin", distance=12)):
                continue
            seed = int(h01(oid, i, "seed") * 900)
            col = SIGN_COLOURS[int(h01(oid, i, "sc") * len(SIGN_COLOURS))]
            inset = min(0.35, L * 0.1)
            a0, a1 = e0 + d * inset, e1 - d * inset
            Ls = L - 2 * inset
            y0, y1 = base + 2.4, base + 3.05 + 0.25 * h01(oid, i, "sh")
            uvf = [[seed * 100, 0], [seed * 100 + Ls, 0], [seed * 100 + Ls, 1], [seed * 100, 1]]
            board(signs, a0, a1, o, 0.0, 0.18, y0, y1, col, uvf)
            n_signs += 1
            fronts.append([round(float(mid[0]), 1), round(float(-mid[1]), 1), round(float(o[0]), 2),
                           round(float(-o[1]), 2), round(Ls, 1)])
            if h01(oid, i, "aw") < 0.6:  # corrugated tin awning over the shutters
                tc = tin_colours[int(h01(oid, i, "tc") * len(tin_colours))]
                ya, yb = base + 2.35, base + 2.0
                out = 1.0 + 0.4 * h01(oid, i, "ao")
                f0, f1 = a0 + o * out, a1 + o * out
                nrm = np.array([o[0] * 0.33, 1, -o[1] * 0.33])
                nrm /= np.linalg.norm(nrm)
                quad(awnings, [v3(a0[0], ya, a0[1]), v3(a1[0], ya, a1[1]), v3(f1[0], yb, f1[1]), v3(f0[0], yb, f0[1])],
                     nrm, [[0, 0], [Ls, 0], [Ls, out], [0, out]], tc)
            if levels >= 2 and Ls > 3 and h01(oid, i, "bl") < 0.3:  # blade sign sticking out
                bc = SIGN_COLOURS[int(h01(oid, i, "bc") * len(SIGN_COLOURS))]
                at = a0 + d * 0.5
                bseed = int(h01(oid, i, "bs") * 900)
                y0b, y1b = base + 3.6, base + 4.9
                # thin board perpendicular to the wall: treat the wall-normal as its "length"
                b0, b1 = at + o * 0.15, at + o * 1.05
                uvb = [[bseed * 100, 0], [bseed * 100 + 0.9, 0], [bseed * 100 + 0.9, 1], [bseed * 100, 1]]
                board(signs, b0, b1, -d, -0.04, 0.04, y0b, y1b, bc, uvb)
                board(signs, b1, b0, d, -0.04, 0.04, y0b, y1b, bc, uvb)
    return signs, awnings, n_signs, fronts


# ------------------------------------------------------------------ bund railing
def railing_ring(river_u, decks, clip):
    """Footprint of the low concrete parapet along the river bunds (gaps at bridges)."""
    ring = river_u.buffer(1.4).difference(river_u.buffer(1.15))
    if decks:
        from shapely.ops import unary_union
        ring = ring.difference(unary_union([dk.buffer(1.5) for dk in decks]))
    ring = ring.intersection(clip)
    return [q.segmentize(2.0) for q in iter_polys(ring) if q.area >= 0.5]


def railing(geoms, hfn):
    from geom import fix_winding
    mb = MeshBuilder()
    for q in geoms:
        for r in [q.exterior, *q.interiors]:
            cc = np.asarray(r.coords)
            g = hfn(cc[:, 0], cc[:, 1])
            for i in range(len(cc) - 1):
                (e0, n0), (e1, n1) = cc[i], cc[i + 1]
                L = math.hypot(e1 - e0, n1 - n0)
                if L < 0.01:
                    continue
                y0a, y0b = g[i] - 0.6, g[i + 1] - 0.6
                y1a, y1b = g[i] + 0.95, g[i + 1] + 0.95
                nrm = [(n1 - n0) / L, 0, (e1 - e0) / L]
                P = np.array([v3(e0, y0a, n0), v3(e1, y0b, n1), v3(e1, y1b, n1), v3(e0, y1a, n0)], np.float32)
                Nn = np.tile(np.array(nrm, np.float32), (4, 1))
                mb.add(P, Nn, np.zeros((4, 2)), (0.78, 0.76, 0.7),
                       fix_winding(P, np.array([0, 1, 2, 0, 2, 3], np.uint32), Nn))
        # top cap (flat-ish: per-vertex heights)
        import mapbox_earcut as earcut
        qq = orient(q, 1.0)
        rings = [np.asarray(qq.exterior.coords[:-1])] + [np.asarray(r.coords[:-1]) for r in qq.interiors]
        verts = np.concatenate(rings)
        ends = np.cumsum([len(r) for r in rings]).astype(np.uint32)
        tri = earcut.triangulate_float64(verts, ends).astype(np.uint32)
        if len(tri):
            gy = hfn(verts[:, 0], verts[:, 1]) + 0.95
            P = np.array([v3(e, y, n) for (e, n), y in zip(verts, gy)], np.float32)
            Nn = np.tile(np.array([0, 1, 0], np.float32), (len(P), 1))
            mb.add(P, Nn, np.zeros((len(P), 2)), (0.85, 0.83, 0.78), fix_winding(P, tri, Nn))
    return mb


# ------------------------------------------------------------------ street furniture
def furniture(roads, bt, in_water, inside, hfn, h01, MAIN, FOOT):
    """bt: STRtree of footprints; in_water(x, y) / inside(x, y): point tests."""
    taken = {}

    def ok(x, y):
        if not inside(x, y):
            return False
        pt = Point(x, y)
        return not len(bt.query(pt, predicate="dwithin", distance=0.5)) and not in_water(x, y)

    def near_taken(x, y, r, kind):
        cell = (kind, int(x // r), int(y // r))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                q = taken.get((kind, cell[1] + dx, cell[2] + dy))
                if q is not None and math.hypot(q[0] - x, q[1] - y) < r:
                    return q
        return None

    lamps, chains = [], []
    for ls, t, w, oid in roads:
        hw = t["highway"].replace("_link", "")
        if hw in FOOT or t.get("bridge") not in (None, "no"):
            continue
        L = ls.length
        if hw in MAIN:
            s, side = 8.0, 1
            while s < L:
                p0, p1 = ls.interpolate(s), ls.interpolate(min(L, s + 0.5))
                dx, dy = p1.x - p0.x, p1.y - p0.y
                dl = math.hypot(dx, dy) or 1
                nx, ny = -dy / dl, dx / dl
                off = w / 2 + 1.0
                x, y = p0.x + nx * off * side, p0.y + ny * off * side
                if ok(x, y) and not near_taken(x, y, 12, "lamp"):
                    yaw = math.atan2(-ny * side, -nx * side)  # arm points to the road
                    lamps.append([round(x, 2), round(float(hfn([x], [y])[0]), 2), round(-y, 2), round(yaw, 3)])
                    taken[("lamp", int(x // 12), int(y // 12))] = (x, y)
                s += 26
                side = -side
        else:
            chain = []
            s = 5.0
            while s < L:
                p0, p1 = ls.interpolate(s), ls.interpolate(min(L, s + 0.5))
                dx, dy = p1.x - p0.x, p1.y - p0.y
                dl = math.hypot(dx, dy) or 1
                off = w / 2 + 0.5
                x, y = p0.x - dy / dl * off, p0.y + dx / dl * off
                q = near_taken(x, y, 7, "pole")
                if q is not None:
                    x, y = q
                if q is not None or ok(x, y):
                    taken[("pole", int(x // 7), int(y // 7))] = (x, y)
                    chain.append([round(x, 2), round(float(hfn([x], [y])[0]), 2), round(-y, 2)])
                else:
                    if len(chain) > 1:
                        chains.append(chain)
                    chain = []
                s += 30
            if len(chain) > 1:
                chains.append(chain)
    return lamps, chains


def tanks(flat_roofs, h01):
    out = []
    for p, top, oid in flat_roofs:
        if p.area < 30 or h01(oid, "tk") > 0.65:
            continue
        inner = p.buffer(-1.3)
        if inner.is_empty:
            continue
        n = 1 + (p.area > 250) + (p.area > 900)
        minx, miny, maxx, maxy = inner.bounds
        for k in range(n):
            for tries in range(8):
                x = minx + (maxx - minx) * h01(oid, k, tries, "x")
                y = miny + (maxy - miny) * h01(oid, k, tries, "y")
                if inner.contains(Point(x, y)):
                    r = 0.5 + 0.25 * h01(oid, k, "r")
                    hh = 1.0 + 0.5 * h01(oid, k, "h")
                    c = TANK_COLOURS[int(h01(oid, k, "c") * len(TANK_COLOURS))]
                    out.append([round(x, 2), round(top, 2), round(-y, 2), round(r, 2), round(hh, 2), *c])
                    break
    return out


# ------------------------------------------------------------------ zebra crossings
def zebras(osm, roads, hfn, MAIN, FOOT, mb_for):
    """Zebra crossings on main roads, a few metres back from each junction.
    mb_for(e, n) -> MeshBuilder of the tile that owns a crossing centred there."""
    from geom import fix_winding
    from collections import Counter
    usage = Counter()
    kinds = {}
    for ls, t, w, wid in roads:
        hw = t["highway"].replace("_link", "")
        if hw in FOOT or hw == "service":
            continue
        for nd in set(osm.ways[wid]["nodes"]):
            usage[nd] += 1
            kinds.setdefault(nd, set()).add(wid)
    placed = []
    grid = {}
    width_of = {rw: rw_w for _, _, rw_w, rw in roads}
    for ls, t, w, wid in roads:
        hw = t["highway"].replace("_link", "")
        if hw not in MAIN or t.get("bridge") not in (None, "no"):
            continue
        L = ls.length
        for nd in osm.ways[wid]["nodes"]:
            if usage[nd] < 2 or nd not in osm.nodes:
                continue
            others = [rw for rw in kinds[nd] if rw != wid]
            # widest crossing road decides how far back the crossing sits
            ow = max((width_of.get(rw, 6) for rw in others), default=6)
            s0 = ls.project(Point(osm.nodes[nd]))
            for d in (s0 - (ow / 2 + 3.5), s0 + (ow / 2 + 3.5)):
                if d < 2 or d > L - 2:
                    continue
                c = ls.interpolate(d)
                gk = (int(c.x // 18), int(c.y // 18))
                if any(math.hypot(c.x - px, c.y - py) < 18
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                       for px, py in grid.get((gk[0] + dx, gk[1] + dy), ())):
                    continue
                mb = mb_for(c.x, c.y)
                if mb is None:
                    continue
                placed.append((c.x, c.y))
                grid.setdefault(gk, []).append((c.x, c.y))
                p1 = ls.interpolate(min(L, d + 0.5))
                p0 = ls.interpolate(max(0, d - 0.5))
                tx, ty = p1.x - p0.x, p1.y - p0.y
                tl = math.hypot(tx, ty) or 1
                tx, ty = tx / tl, ty / tl
                nx, ny = -ty, tx
                o = -w / 2 + 0.4
                while o + 0.5 <= w / 2 - 0.3:
                    pts = []
                    for lo, la in ((-1.6, o), (1.6, o), (1.6, o + 0.5), (-1.6, o + 0.5)):
                        e, n = c.x + tx * lo + nx * la, c.y + ty * lo + ny * la
                        pts.append((e, n))
                    ee = np.array([q[0] for q in pts]); nn = np.array([q[1] for q in pts])
                    yy = hfn(ee, nn) + 0.07
                    P = np.array([v3(e, y, n) for e, n, y in zip(ee, nn, yy)], np.float32)
                    Nn = np.tile(np.array([0, 1, 0], np.float32), (4, 1))
                    mb.add(P, Nn, np.zeros((4, 2)), (0.92, 0.92, 0.9),
                           fix_winding(P, np.array([0, 1, 2, 0, 2, 3], np.uint32), Nn))
                    o += 1.0
    return len(placed)

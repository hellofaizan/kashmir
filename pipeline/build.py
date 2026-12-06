"""Tiled city build (M3).

Global, computed once:  terrain (2.5 m), water levels, buildings + heights, roads,
                        bridges, street furniture, zebra crossings.
Per 400 m tile (parallel):
  tiles/<i>_<j>/terrain.u16   render heights, 161x161, row 0 = north edge
                walk.u16      walking heights (terrain + bridge decks)
                ground.jpg    1024 px satellite + painted roads/water/AO
                collision.png 0.5 m mask (white = blocked)
                full.glb      walls/roofs/signs/awnings/bridges/water/railings/zebras/landmarks
                lod.glb       simplified buildings + water for distant viewing
                trees.json    [x, y, z, radius, height, kind]
                street.json   lamps, poles, wires, tanks, shopfronts
Whole area:     meta.json, lod_terrain.u16 (10 m), overview.jpg (~2 m/px),
                glow.jpg (night light pools), far.bin/far.jpg (60 km backdrop)
Heights in .u16 files: metres = value / 50 - 100.

Usage: python build.py [workers]
"""
import json
import math
import multiprocessing as mp
import re
import shutil
import sys
import time

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from shapely import STRtree
from shapely.geometry import Point, Polygon, box, shape
from shapely.ops import substring, unary_union

import details
import tiles
from common import AREA, OUT, fetch_osm, to_local, zone_tiles
from geom import (FLOOR, FOOT, MAIN, TIN, WALLS, add_flat, add_pitched_roof, add_walls,
                  build_clock_tower, h01, parse_colour, parse_m, road_width)
from glb import MeshBuilder, write_glb
from osm import OSM, iter_polys
from overture import fetch_buildings

E0, E1, N0, N1 = AREA["bounds"]
T = AREA["tile"]
NTX, NTY = int(round((E1 - E0) / T)), int(round((N1 - N0) / T))
RES = 2.5
NX, NY = int(round((E1 - E0) / RES)) + 1, int(round((N1 - N0) / RES)) + 1
TS = int(round(T / RES))           # terrain samples per tile edge (160) -> 161 with border
TEXT = 1024                         # ground texture per tile
PADPX = 32                          # raster padding (AO + road continuity across tile edges)
MASKT = int(T / 0.5)                # collision pixels per tile
OV_RES = 2.0                        # overview / glow map metres per pixel
LOD_STEP = 4                        # coarse terrain = every 4th sample (10 m)
CLOCK_TOWER_IDS = {671970123, 679193876}
ZONE_TILES = set(zone_tiles())
WORKERS = int(sys.argv[1]) if len(sys.argv) > 1 else 3

t0 = time.time()
G = {}   # global state shared with forked workers


def log(*a):
    print(f"[{time.time() - t0:7.1f}s]", *a, flush=True)


def tile_bounds(i, j):
    e0 = E0 + i * T
    n1 = N1 - j * T
    return e0, n1 - T, e0 + T, n1


def tile_of(e, n):
    i, j = int((e - E0) // T), int((N1 - n) // T)
    if 0 <= i < NTX and 0 <= j < NTY:
        return i, j
    return None


def enc16(h):
    return np.clip(np.round((np.asarray(h) + 100.0) * 50.0), 0, 65535).astype("<u2")


# ---------------------------------------------------------------- rasters
def _px(bounds, W, Hh):
    e0, n0, e1, n1 = bounds
    sx, sy = W / (e1 - e0), Hh / (n1 - n0)
    return lambda coords: [((x - e0) * sx, (n1 - y) * sy) for x, y in coords]


def raster_b(geoms, bounds, W, Hh, buffer=0.0):
    """Rasterise polygons into a W x Hh mask covering bounds (e0, n0, e1, n1)."""
    img = Image.new("L", (W, Hh), 0)
    d = ImageDraw.Draw(img)
    px = _px(bounds, W, Hh)
    for g in geoms:
        if buffer:
            g = g.buffer(buffer)
        for p in iter_polys(g):
            d.polygon(px(p.exterior.coords), fill=255)
            for r in p.interiors:
                d.polygon(px(r.coords), fill=0)
    return np.asarray(img) > 0


def raster_vals(items, bounds, W, Hh):
    """items: [(polygon, int value)] -> int32 grid (0 = none)."""
    img = Image.new("I", (W, Hh), 0)
    d = ImageDraw.Draw(img)
    px = _px(bounds, W, Hh)
    for g, v in items:
        for p in iter_polys(g):
            d.polygon(px(p.exterior.coords), fill=int(v))
            for r in p.interiors:
                d.polygon(px(r.coords), fill=0)
    return np.asarray(img, dtype=np.int32)


GRID_B = (E0 - RES / 2, N0 - RES / 2, E1 + RES / 2, N1 + RES / 2)   # pixel centres = grid samples


def gsample(grid, e, n):
    """Bilinear sample of a global (NY, NX) grid at local (east, north)."""
    fx = (np.asarray(e, np.float64) - E0) / RES
    fy = (N1 - np.asarray(n, np.float64)) / RES
    x0 = np.clip(np.floor(fx).astype(int), 0, NX - 2)
    y0 = np.clip(np.floor(fy).astype(int), 0, NY - 2)
    tx = np.clip(fx - x0, 0, 1)
    ty = np.clip(fy - y0, 0, 1)
    a, b = grid[y0, x0], grid[y0, x0 + 1]
    c, d = grid[y0 + 1, x0], grid[y0 + 1, x0 + 1]
    return (a * (1 - tx) + b * tx) * (1 - ty) + (c * (1 - tx) + d * tx) * ty


def gnearest(grid, e, n):
    x = int(np.clip(round((e - E0) / RES), 0, NX - 1))
    y = int(np.clip(round((N1 - n) / RES), 0, NY - 1))
    return grid[y, x]


def window_raster(geom, buffer=0.0):
    """Rasterise one polygon into the global grid, only over its own bounding window."""
    g = geom.buffer(buffer) if buffer else geom
    minx, miny, maxx, maxy = g.bounds
    c0 = max(0, int((minx - E0) / RES) - 1)
    c1 = min(NX, int((maxx - E0) / RES) + 2)
    r0 = max(0, int((N1 - maxy) / RES) - 1)
    r1 = min(NY, int((N1 - miny) / RES) + 2)
    if c1 <= c0 or r1 <= r0:
        return None
    b = (E0 + c0 * RES - RES / 2, N1 - r1 * RES + RES / 2, E0 + c1 * RES - RES / 2, N1 - r0 * RES + RES / 2)
    return r0, r1, c0, c1, raster_b([g], b, c1 - c0, r1 - r0)


# ================================================================ global stage
def load_vectors():
    clip = box(E0, N0, E1, N1)
    zclip = unary_union([box(*tile_bounds(i, j)) for i, j in ZONE_TILES])
    log("OSM")
    osm = OSM(fetch_osm())

    def is_water(t):
        return (t.get("natural") == "water" or t.get("waterway") == "riverbank"
                or t.get("water") in ("river", "canal", "lake", "pond", "oxbow", "lagoon")
                or t.get("landuse") == "reservoir")

    def is_river(t):
        return t.get("water") in ("river", "canal") or t.get("waterway") in ("riverbank", "river", "canal")

    water, river = [], []
    for g, t, _ in osm.areas(is_water):
        g = g.intersection(clip)
        if not g.is_empty:
            water.append(g)
            if is_river(t):
                river.append(g)
    for ls, t, _ in osm.lines(lambda t: t.get("waterway") in ("river", "canal")):
        w = 40 if t["waterway"] == "river" else 6
        g = ls.buffer(w / 2, cap_style=2).intersection(clip)
        water.append(g)
        river.append(g)
    water_u = unary_union(water)
    river_u = unary_union(river) if river else Polygon()
    log(f"  water {water_u.area / 1e6:.2f} km² (river {river_u.area / 1e6:.2f} km²)")

    roads = []
    for ls, t, wid in osm.lines(lambda t: "highway" in t):
        if t.get("area") == "yes" or t.get("tunnel") in ("yes", "culvert") or not ls.intersects(zclip):
            continue
        w = road_width(t)
        if w:
            roads.append((ls, t, w, wid))
    log(f"  roads {len(roads)}")

    bld = []
    for g, t, oid in osm.areas(lambda t: "building" in t and t["building"] not in ("no", "roof")):
        if oid in CLOCK_TOWER_IDS:
            continue
        for p in iter_polys(g.intersection(zclip)):
            p = p.buffer(0)
            if p.area >= 6 and not p.is_empty:
                bld.append((p.simplify(0.15), t, oid))
    n_osm = len(bld)
    osm_tree = STRtree([p for p, _, _ in bld]) if bld else None
    for k, f in enumerate(fetch_buildings()["features"]):
        pr = f["properties"]
        if pr["src"] == "OpenStreetMap":
            continue
        try:
            g = shape(f["geometry"])
        except Exception:
            continue
        for p in iter_polys(g):
            p = Polygon([to_local(x, y) for x, y in p.exterior.coords],
                        [[to_local(x, y) for x, y in r.coords] for r in p.interiors]).buffer(0)
            if not zclip.intersects(p):
                continue
            p = p.intersection(zclip)
            if p.is_empty or p.area < 8:
                continue
            if osm_tree is not None:
                hits = osm_tree.query(p, predicate="intersects")
                if any(bld[i][0].intersection(p).area > 0.3 * p.area for i in hits):
                    continue
            t = {"building": pr.get("class") or "yes"}
            if pr.get("height"):
                t["height"] = str(pr["height"])
            if pr.get("num_floors"):
                t["building:levels"] = str(pr["num_floors"])
            for q in iter_polys(p):
                if q.area >= 8:
                    bld.append((q.simplify(0.2), t, f"ov{k}"))
    log(f"  buildings {len(bld)} ({n_osm} OSM + {len(bld) - n_osm} Overture)")
    bld = details.split_long(bld, h01)
    log(f"  after splitting long blocks: {len(bld)}")

    tower_way = osm.ways.get(671970123)
    tower = osm.way_geom(tower_way, True) if tower_way else Point(0, 0).buffer(2.6, 4)
    return osm, clip, water_u, river_u, roads, bld, tower


def build_terrain(water_u, river_u):
    log("terrain")
    gx = E0 + np.arange(NX) * RES
    gy = N1 - np.arange(NY) * RES
    dem = np.empty((NY, NX), np.float32)
    for r0 in range(0, NY, 256):
        ee, nn = np.meshgrid(gx, gy[r0:r0 + 256])
        dem[r0:r0 + 256] = tiles.sample_grid("dem", 15, ee, nn, decode=tiles.terrarium)
    # the elevation tiles have a few void spikes (e.g. -460 m in Dal Lake): clamp + despike
    dem = np.clip(dem, AREA.get("min_elevation", 1572.0), 4000.0)   # Srinagar valley floor ≈ 1575 m
    med = ndimage.median_filter(dem, size=9)
    dem = np.where(np.abs(dem - med) > 25.0, med, dem).astype(np.float32)
    del med
    wmask = raster_b([water_u], GRID_B, NX, NY)
    if wmask.any():
        idx = ndimage.distance_transform_edt(wmask, return_distances=False, return_indices=True)
        dem = dem[idx[0], idx[1]]
        del idx
    # SRTM is a surface model (roofs, trees) and noisy: smooth hard in the flat city,
    # lightly on real hills (Hari Parbat, Shankaracharya, Zabarwan)
    heavy = ndimage.gaussian_filter(ndimage.median_filter(dem, size=5), sigma=8, mode="nearest")
    light = ndimage.gaussian_filter(dem, sigma=2.0, mode="nearest")
    gy_, gx_ = np.gradient(ndimage.gaussian_filter(dem, sigma=6, mode="nearest"), RES)
    slope = np.hypot(gx_, gy_)
    w = np.clip((slope - 0.04) / 0.08, 0, 1).astype(np.float32)
    ground = (heavy * (1 - w) + light * w).astype(np.float32)
    del heavy, light, gx_, gy_, slope, w, dem
    oy, ox = int(round(N1 / RES)), int(round(-E0 / RES))
    base_level = float(ground[oy, ox])
    ground -= base_level

    # water level per connected water body (rivers sit ~3 m below the bund, lakes ~0.8 m below shore)
    comps = []
    for c in iter_polys(water_u):
        if c.area < 30:
            continue
        rv = river_u.intersection(c).area > 0.4 * c.area if not river_u.is_empty else False
        cc = np.asarray(c.buffer(6).exterior.segmentize(10.0).coords)
        shore = gsample(ground, cc[:, 0], cc[:, 1])
        lvl = float(np.median(shore)) - (2.8 if rv else 0.8)
        comps.append((c, lvl, rv))
    lvl_grid = raster_vals([(c, round(l * 100) + 100000) for c, l, _ in comps], GRID_B, NX, NY)
    riv_grid = raster_b([c for c, _, rv in comps if rv], GRID_B, NX, NY)
    level = np.where(lvl_grid > 0, (lvl_grid - 100000) / 100.0, np.nan).astype(np.float32)
    d_in = (ndimage.distance_transform_edt(wmask) * RES).astype(np.float32)
    tt = np.clip(d_in / 6.0, 0, 1)
    tt = tt * tt * (3 - 2 * tt)
    depth = np.where(riv_grid, 3.2, 1.8).astype(np.float32)
    lv = np.where(np.isnan(level), ground - 1.0, level)
    terrain = np.where(wmask, np.minimum(ground, lv - 0.4 - depth * tt), ground).astype(np.float32)
    del d_in, tt, depth, lv, lvl_grid
    log(f"  {base_level:.0f} m asl at Lal Chowk; relief {ground.min():.0f}..{ground.max():.0f} m; "
        f"{len(comps)} water bodies")
    return ground, terrain, wmask, level, comps, base_level


def build_bridges(roads, ground, level, clip):
    decks = []
    for ls, t, w, _ in roads:
        if t.get("bridge") in (None, "no"):
            continue
        ls = ls.intersection(clip)
        if ls.is_empty or ls.geom_type != "LineString":
            continue
        a, b = ls.coords[0], ls.coords[-1]
        ends = gsample(ground, np.array([a[0], b[0]]), np.array([a[1], b[1]]))
        y = float(ends.max()) + 0.25
        m = ls.interpolate(0.5, normalized=True)
        lv = gnearest(level, m.x, m.y)
        if not np.isnan(lv):
            y = max(y, float(lv) + 2.2)
        decks.append((ls.buffer(w / 2 + 0.6, cap_style=2), y, ls, w))
    return decks


def estimate_buildings(bld, roads, terrain, level):
    log("building heights + roofs")
    main_lines = [ls for ls, t, _, _ in roads if t["highway"].replace("_link", "") in MAIN]
    main_tree = STRtree(main_lines) if main_lines else None
    tagged = []
    for p, t, _ in bld:
        hh, lv = parse_m(t.get("height")), parse_m(t.get("building:levels"))
        if hh:
            tagged.append((p.centroid, hh))
        elif lv:
            tagged.append((p.centroid, lv * FLOOR + 0.6))
    tag_tree = STRtree([c for c, _ in tagged]) if tagged else None
    log(f"  tagged heights: {len(tagged)} / {len(bld)}")

    out = []
    for bi, (p, t, oid) in enumerate(bld):
        hh, lv = parse_m(t.get("height")), parse_m(t.get("building:levels"))
        b = t.get("building")
        a = p.area
        c = p.centroid
        if hh and 2 < hh < 80:
            h = hh
        elif lv and 0 < lv < 25:
            h = lv * FLOOR + 0.6
        elif b in ("mosque", "religious", "church", "temple", "shrine", "cathedral", "chapel"):
            h = 8 + 4 * h01(oid)
        else:
            near_main = bool(main_tree is not None and len(main_tree.query(c, predicate="dwithin", distance=30)))
            if b in ("garage", "garages", "shed", "hut", "kiosk", "service", "cabin", "toilets", "carport"):
                levels = 1
            elif b in ("commercial", "retail", "office", "hotel", "hospital", "school", "university",
                       "college", "public", "government", "civic", "apartments"):
                levels = 3 + (a > 800)
            elif b in ("house", "residential", "detached", "semidetached_house", "terrace"):
                levels = 2 + (a > 120)
            else:
                levels = 1 if a < 25 else 2 if a < 120 else 3 if a < 1500 else 4
            if near_main and levels < 3 and h01(oid, "m") < 0.6:
                levels += 1
            h = levels * FLOOR + 0.6
            if tag_tree is not None:
                near = tag_tree.query(c, predicate="dwithin", distance=90)
                if len(near) >= 3:
                    h = 0.5 * h + 0.5 * float(np.median([tagged[i][1] for i in near]))
            h += (h01(oid, "j") - 0.5) * FLOOR
            h = max(1, round((h - 0.6) / FLOOR)) * FLOOR + 0.6
        ex = np.asarray(p.exterior.coords)
        base = float(gsample(terrain, ex[:, 0], ex[:, 1]).min())
        wl = gnearest(level, c.x, c.y)
        if not np.isnan(wl):
            base = max(base, float(wl) - 0.3)   # houseboats / buildings standing in water
        levels = max(1, round((h - 0.6) / FLOOR))
        col = parse_colour(t.get("building:colour")) or WALLS[int(h01(oid, "c") * len(WALLS))]
        shade = 0.9 + 0.2 * h01(oid, "s")
        col = tuple(min(1, x * shade) for x in col)
        shop = bool(b in ("commercial", "retail") or t.get("shop") or
                    (main_tree is not None and len(main_tree.query(c, predicate="dwithin", distance=22))))
        rect = p.minimum_rotated_rectangle
        rectness = a / max(rect.area, 1e-6)
        rshape = t.get("roof:shape")
        pitched = rshape in ("gabled", "hipped", "pyramidal", "half-hipped") or (
            rshape is None and a < 450 and rectness > 0.82 and levels <= 4
            and h01(oid, "r") < (0.55 if shop else 0.8))
        if rshape == "flat" or rect.geom_type != "Polygon":
            pitched = False
        out.append(dict(i=bi, p=p, oid=oid, base=base, top=base + h, levels=levels, col=col,
                        shop=shop, rect=rect, pitched=pitched,
                        tin=parse_colour(t.get("roof:colour")) or TIN[int(h01(oid, "t") * len(TIN))],
                        hip=h01(oid, "h") < 0.55 or rshape in ("hipped", "pyramidal"),
                        tile=tile_of(c.x, c.y)))
    log(f"  pitched roofs: {sum(b['pitched'] for b in out)} / {len(out)}")
    return out


# ================================================================ per-tile stage
def build_tile(ij):
    i, j = ij
    e0, n0, e1, n1 = tb = tile_bounds(i, j)
    tbox = box(*tb)
    d = OUT / "tiles" / f"{i}_{j}"
    d.mkdir(parents=True, exist_ok=True)
    g = G

    # --- terrain + walk
    r0, c0 = j * TS, i * TS
    enc16(g["terrain"][r0:r0 + TS + 1, c0:c0 + TS + 1]).tofile(d / "terrain.u16")
    enc16(g["walk"][r0:r0 + TS + 1, c0:c0 + TS + 1]).tofile(d / "walk.u16")

    # --- ground texture
    px = T / TEXT
    cols = e0 + (np.arange(TEXT) + 0.5) * px
    rows = n1 - (np.arange(TEXT) + 0.5) * px
    ee, nn = np.meshgrid(cols, rows)
    sat = tiles.sample_grid("sat", 18, ee, nn).astype(np.float32)
    del ee, nn
    sat = np.clip((sat - 12) * 1.12, 0, 255)
    P = PADPX
    pb = (e0 - P * px, n0 - P * px, e1 + P * px, n1 + P * px)
    pbox = box(*pb)
    S = TEXT + 2 * P

    def near(tree, items, geom=pbox):
        return [items[k] for k in tree.query(geom, predicate="intersects")] if tree is not None else []

    foot = near(g["bt"], g["foot"])
    bm_pad = raster_b(foot + ([g["tower"]] if g["tower"].intersects(pbox) else []), pb, S, S)
    bmask = bm_pad[P:-P, P:-P]
    wpad = raster_b([g["water_u"].intersection(pbox)], pb, S, S)
    wtex = wpad[P:-P, P:-P]
    out = sat.copy()
    rng = np.random.default_rng(i * 1000 + j)
    noise = ndimage.gaussian_filter(rng.normal(0, 1, (TEXT, TEXT)).astype(np.float32), 1.2) * 10

    def paint(mask, rgb, alpha):
        m = mask[P:-P, P:-P] & ~bmask & ~wtex
        for c in range(3):
            out[..., c][m] = out[..., c][m] * (1 - alpha) + (rgb[c] + noise[m]) * alpha

    rp = g["road_polys"]
    paint(raster_b(near(g["rt_walk"], rp["walk"]), pb, S, S), (140, 132, 120), 0.55)
    paint(raster_b(near(g["rt_foot"], rp["foot"]), pb, S, S), (150, 140, 125), 0.45)
    paint(raster_b(near(g["rt_minor"], rp["minor"]), pb, S, S), (78, 76, 74), 0.65)
    paint(raster_b(near(g["rt_main"], rp["main"]), pb, S, S), (62, 62, 64), 0.78)
    paint(raster_b(near(g["dash_tree"], g["dashes"]), pb, S, S), (225, 222, 210), 0.8)
    for c, v in enumerate((60, 62, 45)):
        out[..., c][wtex] = out[..., c][wtex] * 0.3 + v * 0.7
    ao = ndimage.gaussian_filter(bm_pad.astype(np.float32), sigma=2.0 / px)[P:-P, P:-P]
    out *= (1 - 0.45 * np.clip(ao * 1.6, 0, 1) * (~bmask))[..., None]
    Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).save(d / "ground.jpg", quality=84)
    del out, noise, ao

    # --- collision
    tfoot = near(g["bt"], g["foot"], tbox)
    rails = near(g["rail_tree"], g["rail_geoms"], tbox)
    posts = [Point(x, y).buffer(0.25) for x, y in g["posts"] if e0 - 1 < x < e1 + 1 and n0 - 1 < y < n1 + 1]
    blk = raster_b(tfoot + rails + posts + ([g["tower"].buffer(0.6)] if g["tower"].intersects(tbox) else []),
                   tb, MASKT, MASKT)
    blk |= raster_b([g["water_u"].intersection(tbox)], tb, MASKT, MASKT)
    tdecks = [dk for dk, *_ in g["decks"] if dk.intersects(tbox)]
    if tdecks:
        blk &= ~raster_b(tdecks, tb, MASKT, MASKT)
    Image.fromarray((blk * 255).astype(np.uint8)).save(d / "collision.png", optimize=True)

    # --- trees
    trees = plant_trees(sat, bmask, wtex, near(g["rt_main"], rp["main"]) + near(g["rt_minor"], rp["minor"]) + tdecks,
                        tb, i, j)
    (d / "trees.json").write_text(json.dumps(trees, separators=(",", ":")))
    del sat

    # --- meshes
    uv_tile = lambda e, n: [(e - e0) / T, (n - n0) / T]
    uv_glob = lambda e, n: [(e - E0) / (E1 - E0), (n - N0) / (N1 - N0)]
    walls, roof_flat, roof_tin = MeshBuilder(), MeshBuilder(), MeshBuilder()
    lw, lflat, ltin = MeshBuilder(), MeshBuilder(), MeshBuilder()
    shops, flat_roofs = [], []
    for B in g["by_tile"].get((i, j), []):
        p, base, top, col = B["p"], B["base"], B["top"], B["col"]
        uoff = (20000.0 if B["shop"] and B["levels"] >= 2 else 0.0) + (B["i"] % 97) * 200.0
        add_walls(walls, p, base - 1.5, top, col, base, uoff=uoff)
        if B["shop"]:
            shops.append((p, base, B["levels"], B["oid"]))
        # LOD: simplified footprint, flat roofs only
        q = p.simplify(1.2)
        if q.is_empty or q.geom_type != "Polygon" or not q.is_valid:
            q = p
        add_walls(lw, q, base - 1.0, top, col, base, uoff=uoff)
        if B["pitched"]:
            add_pitched_roof(roof_tin, walls, B["rect"], top, col, B["tin"], hip=B["hip"])
            r = B["rect"]
            cc = np.asarray(r.exterior.coords)[:4]
            short = min(np.linalg.norm(cc[1] - cc[0]), np.linalg.norm(cc[2] - cc[1]))
            add_flat(ltin, r.buffer(0.45, join_style=2), top + float(np.clip(short * 0.32, 1, 4.5)) * 0.45, B["tin"])
        else:
            add_flat(roof_flat, p, top, (1, 1, 1), uv_fn=uv_tile)
            flat_roofs.append((p, top, B["oid"]))
            pc = tuple(x * 0.85 for x in col)
            for rq in iter_polys(p.difference(p.buffer(-0.25))):
                add_walls(walls, rq, top, top + 0.7, pc, top - 100 * FLOOR, uoff=0)
                add_flat(roof_flat, rq, top + 0.7, pc, uv_fn=uv_tile)
            add_flat(lflat, q, top, (1, 1, 1), uv_fn=uv_glob)
    signs, awnings, n_signs, fronts = details.shopfronts(shops, g["rt_lines"], g["bt"], h01, TIN)

    bridges = MeshBuilder()
    for deck, y, ls, w in g["decks"]:
        if tile_of(deck.centroid.x, deck.centroid.y) != (i, j):
            continue
        add_flat(bridges, deck, y, (0.32, 0.32, 0.33))
        add_flat(bridges, deck, y - 1.2, (0.5, 0.5, 0.48), up=False)
        add_walls(bridges, deck, y - 1.2, y, (0.62, 0.6, 0.56), y - 1.2)
        for side in (1, -1):
            off = ls.offset_curve(side * (w / 2 + 0.35))
            if off.is_empty:
                continue
            for q in iter_polys(off.buffer(0.2, cap_style=2)):
                add_walls(bridges, q, y, y + 1.0, (0.7, 0.68, 0.62), y)
                add_flat(bridges, q, y + 1.0, (0.75, 0.73, 0.68))

    water = MeshBuilder()
    for c, lvl, _ in g["comps"]:
        if not c.intersects(tbox):
            continue
        for q in iter_polys(c.intersection(tbox)):
            if q.area > 1:
                add_flat(water, q, lvl, (1, 1, 1), uv_fn=lambda e, n: [e / 20, n / 20])

    rail_parts = [r.intersection(tbox) for r in rails]
    rail = details.railing([q for r in rail_parts for q in iter_polys(r) if q.area > 0.2],
                           lambda e, n: gsample(g["terrain"], e, n))
    landmark = MeshBuilder()   # the clock tower is modelled in the browser (web/src/clocktower.js)
    zebra = g["zebras"].get((i, j), MeshBuilder())

    write_glb(d / "full.glb", [("walls", walls), ("roofflat", roof_flat), ("rooftin", roof_tin), ("signs", signs),
                               ("awnings", awnings), ("bridges", bridges), ("water", water), ("railing", rail),
                               ("zebra", zebra), ("landmark", landmark)])
    write_glb(d / "lod.glb", [("walls", lw), ("roofflat", lflat), ("rooftin", ltin), ("water", water),
                              ("bridges", bridges), ("landmark", landmark)])

    # --- street furniture
    tanks = details.tanks(flat_roofs, h01)
    st = {"lamps": g["lamps_by"].get((i, j), []), "poles": g["poles_by"].get((i, j), []),
          "wires": g["wires_by"].get((i, j), []), "tanks": tanks, "shops": fronts}
    (d / "street.json").write_text(json.dumps(st, separators=(",", ":")))
    return (i, j), fronts, len(g["by_tile"].get((i, j), [])), len(trees)


def build_lite(ij):
    """Tiles outside the zones: just the water surface (terrain + photo come from the coarse layer)."""
    i, j = ij
    tbox = box(*tile_bounds(i, j))
    water = MeshBuilder()
    for c, lvl, _ in G["comps"]:
        if c.intersects(tbox):
            for q in iter_polys(c.intersection(tbox)):
                if q.area > 1:
                    add_flat(water, q, lvl, (1, 1, 1), uv_fn=lambda e, n: [e / 20, n / 20])
    if water.empty():
        return ij, False
    d = OUT / "tiles" / f"{i}_{j}"
    d.mkdir(parents=True, exist_ok=True)
    write_glb(d / "lod.glb", [("water", water)])
    return ij, True


def plant_trees(sat, bmask, wtex, road_geoms, tb, ti, tj):
    """OSM trees + vegetation detected in the satellite photo (greedy disc packing), 1 m grid."""
    e0, n0, e1, n1 = tb
    S = int(T)
    small = np.asarray(Image.fromarray(np.clip(sat, 0, 255).astype(np.uint8)).resize((S, S), Image.BOX), np.float32)
    r, gg, b = small[..., 0], small[..., 1], small[..., 2]
    exg = (2 * gg - r - b) / (r + gg + b + 1)
    veg = ndimage.binary_opening((exg > 0.06) & (gg > 35), iterations=1)
    shrink = lambda m: np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((S, S), Image.BOX)) > 0
    block = shrink(bmask) | shrink(wtex) | raster_b(road_geoms, tb, S, S)
    veg &= ~ndimage.binary_dilation(block, iterations=2)
    edt = ndimage.distance_transform_edt(veg)
    occ = np.zeros((S, S), bool)
    trees = []

    def place(e, n, rad, kind):
        y = float(gsample(G["terrain"], [e], [n])[0])
        hgt = rad * (2.6 if kind == 0 else 1.9) + 2.0
        if kind == 2:
            hgt = rad * 5 + 4
        trees.append([round(e, 2), round(y, 2), round(-n, 2), round(rad, 2), round(hgt, 2), kind])

    for (x, y), _ in G["osm_trees_by"].get((ti, tj), []):
        place(x, y, 3.0 + 2 * h01(x, y), 0)
        jj, ii = int(x - e0), int(n1 - y)
        occ[max(0, ii - 3):ii + 4, max(0, jj - 3):jj + 4] = True
    ii, jj = np.nonzero(edt >= 1.6)
    for k in np.argsort(-edt[ii, jj]):
        a, c = ii[k], jj[k]
        if occ[a, c]:
            continue
        rad = float(min(edt[a, c] + 0.8, 7.5))
        e, n = e0 + c + 0.5, n1 - a - 0.5
        kind = 0 if rad > 4.0 else (2 if h01(e, n, "p") < 0.25 else 1)
        if kind == 2:
            rad = min(rad, 1.8)
        place(e, n, rad, kind)
        rr = int(math.ceil(rad * 1.3))
        occ[max(0, a - rr):a + rr + 1, max(0, c - rr):c + rr + 1] = True
    return trees


# ================================================================ whole-area images
def overview_and_far(base_level):
    log("overview texture")
    W, Hh = int((E1 - E0) / OV_RES), int((N1 - N0) / OV_RES)
    img = np.zeros((Hh, W, 3), np.uint8)
    cols = E0 + (np.arange(W) + 0.5) * OV_RES
    for r0 in range(0, Hh, 400):
        rows = N1 - (np.arange(r0, min(r0 + 400, Hh)) + 0.5) * OV_RES
        ee, nn = np.meshgrid(cols, rows)
        img[r0:r0 + len(rows)] = np.clip((tiles.sample_grid("sat", 16, ee, nn) - 12) * 1.12, 0, 255).astype(np.uint8)
    Image.fromarray(img).save(OUT / "overview.jpg", quality=82)
    del img

    log("far backdrop")
    FAR, FN = 60000.0, 401
    gl = np.linspace(-FAR / 2, FAR / 2, FN)
    ee, nn = np.meshgrid(gl, gl[::-1])
    dem = tiles.sample_grid("dem", 11, ee, nn, decode=tiles.terrarium) - base_level
    inside = (ee > E0) & (ee < E1) & (nn > N0) & (nn < N1)
    dem[inside] = np.minimum(dem[inside], 0) - 6.0
    dem.astype(np.float32).tofile(OUT / "far.bin")
    S = 4096
    c = -FAR / 2 + (np.arange(S) + 0.5) * (FAR / S)
    far = np.zeros((S, S, 3), np.uint8)
    for r0 in range(0, S, 512):
        ee, nn = np.meshgrid(c, -c[r0:r0 + 512])
        far[r0:r0 + 512] = np.clip((tiles.sample_grid("sat", 13, ee, nn) - 10) * 1.1, 0, 255).astype(np.uint8)
    Image.fromarray(far).resize((2048, 2048), Image.LANCZOS).save(OUT / "far.jpg", quality=82)
    return {"size": FAR, "n": FN}


def glow_map(lamps, fronts):
    """Night light pools: warm blobs under lamps and in front of open shops (baked, ~2 m/px)."""
    W, Hh = int((E1 - E0) / OV_RES), int((N1 - N0) / OV_RES)
    a = np.zeros((Hh, W), np.float32)
    s = np.zeros((Hh, W), np.float32)

    def put(arr, x, z, w):
        c, r = int((x - E0) / OV_RES), int((N1 + z) / OV_RES)   # north = -z; row 0 = north edge
        if 0 <= c < W and 0 <= r < Hh:
            arr[r, c] += w

    for x, y, z, yaw in lamps:
        put(a, x + math.cos(yaw) * 1.6, z - math.sin(yaw) * 1.6, 1.0)
    for k, (x, z, nx, nz, w) in enumerate(fronts):
        if (k * 7919) % 10 >= 4:      # ~60% of shops open at night
            put(s, x + nx * 2.5, z + nz * 2.5, 0.35 + min(w, 8) * 0.05)
    a = ndimage.gaussian_filter(a, 6.0 / OV_RES) * (2 * math.pi * (6.0 / OV_RES) ** 2) * 0.55
    s = ndimage.gaussian_filter(s, 3.0 / OV_RES) * (2 * math.pi * (3.0 / OV_RES) ** 2) * 0.5
    rgb = np.stack([a + s, a * 0.75 + s * 0.84, a * 0.47 + s * 0.63], -1)
    Image.fromarray(np.clip(rgb * 255, 0, 255).astype(np.uint8)).save(OUT / "glow.jpg", quality=90)


def model_placements(osm, terrain):
    """Placement records for the browser-side landmark models + their solid footprints
    (removed from the generic buildings, added to collision / ground AO)."""
    from shapely import affinity
    from shapely.geometry import box as sbox
    out, solids = [], []
    for m in AREA.get("models", []):
        if m["kind"] == "dargah":
            way = osm.ways.get(m["osm_way"])
            if not way:
                continue
            fp = osm.way_geom(way, True).simplify(0.4)
            c = fp.centroid
            ax = math.radians(m["axis"])
            ground = float(gsample(terrain, [c.x], [c.y])[0])
            out.append({"kind": "dargah", "x": round(c.x, 2), "z": round(-c.y, 2), "y": round(ground, 2),
                        "angle": round(ax, 4),
                        "footprint": [[round(x, 2), round(-y, 2)] for x, y in fp.exterior.coords[:-1]],
                        "dome": [m["dome"][0], -m["dome"][1]]})
            solids.append(fp)
        else:
            x, y = m["at"]
            into = math.radians(m["into"])
            ox, on = -math.cos(into), -math.sin(into)          # outward (east, north)
            ang = math.atan2(ox, -on)                          # three.js rotation.y: local +z -> outward
            ground = float(gsample(terrain, [x], [y])[0])
            out.append({"kind": m["kind"], "x": round(x, 2), "z": round(-y, 2), "y": round(ground, 2),
                        "angle": round(ang, 4), "solid": m["solid"]})
            # gate space -> local (east, north): x across = (cos a, -sin a) in three xz ...
            for x0, x1, z0, z1 in m["solid"]:
                b = sbox(x0, z0, x1, z1)                          # (gate x, gate z)
                # three.js: world_x = x cos a + z sin a ; world_z = -x sin a + z cos a ; north = -world_z
                ca, sa = math.cos(ang), math.sin(ang)
                pts = [(gx * ca + gz * sa + x, -(-gx * sa + gz * ca) + y) for gx, gz in b.exterior.coords]
                solids.append(Polygon(pts))
    return out, solids


def find_landmarks(tower):
    out = [{"name": "Ghanta Ghar, Lal Chowk", "x": float(tower.centroid.x), "z": float(-tower.centroid.y)}]
    for name, lon, lat in AREA.get("landmarks", []):
        x, y = to_local(lon, lat)
        if E0 < x < E1 and N0 < y < N1:
            out.append({"name": name, "x": round(x, 1), "z": round(-y, 1)})
    return out


def clock_tower_meta(tower, terrain):
    """Placement for the browser-side clock tower model: centre, ground height, orientation, shaft width."""
    rect = tower.minimum_rotated_rectangle
    c = np.asarray(rect.exterior.coords)[:4]
    side = float(np.clip(min(np.linalg.norm(c[1] - c[0]), np.linalg.norm(c[2] - c[1])), 3.0, 5.2))
    ang = math.atan2(c[1][1] - c[0][1], c[1][0] - c[0][0])
    cx, cy = tower.centroid.x, tower.centroid.y
    return {"x": round(cx, 2), "z": round(-cy, 2), "y": round(float(gsample(terrain, [cx], [cy])[0]), 2),
            "angle": round(ang, 4), "side": round(side, 2)}


def main():
    # empty the folder rather than deleting it (Vite's dev server loses track of a re-created public dir)
    OUT.mkdir(parents=True, exist_ok=True)
    for child in OUT.iterdir():
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    (OUT / "tiles").mkdir()
    osm, clip, water_u, river_u, roads, bld, tower = load_vectors()
    ground, terrain, wmask, level, comps, base_level = build_terrain(water_u, river_u)

    log("bridges + walk grid")
    decks = build_bridges(roads, ground, level, clip)
    walk = terrain.copy()
    for deck, y, *_ in decks:
        wr = window_raster(deck, buffer=RES)
        if wr:
            r0, r1, c0, c1, m = wr
            sub = walk[r0:r1, c0:c1]
            sub[m] = np.maximum(sub[m], y)
    del ground
    enc16(terrain[::LOD_STEP, ::LOD_STEP]).tofile(OUT / "lod_terrain.u16")

    # landmark models replace whatever generic footprints stood there
    _ms = [m for m in AREA.get("models", [])]
    if _ms:
        _, _solids = model_placements(osm, terrain)
        _clear = unary_union([g.buffer(2.0) for g in _solids])
        n0 = len(bld)
        bld = [(p, t, oid) for p, t, oid in bld if not p.intersects(_clear)]
        log(f"  removed {n0 - len(bld)} generic buildings under landmark models")
    B = estimate_buildings(bld, roads, terrain, level)
    by_tile = {}
    for b in B:
        if b["tile"]:
            by_tile.setdefault(b["tile"], []).append(b)
    foot = [b["p"] for b in B]

    log("roads + furniture + crossings")
    road_polys = {"main": [], "minor": [], "foot": [], "walk": []}
    dashes = []
    for ls, t, w, _ in roads:
        hw = t["highway"].replace("_link", "")
        if hw in FOOT:
            road_polys["foot"].append(ls.buffer(w / 2, cap_style=1))
        else:
            road_polys["main" if hw in MAIN else "minor"].append(ls.buffer(w / 2, cap_style=1))
            if hw in MAIN:
                road_polys["walk"].append(ls.buffer(w / 2 + 2.2, cap_style=1))
                if t.get("oneway") != "yes":
                    for s0 in np.arange(0, ls.length - 3, 7.0):
                        dashes.append(substring(ls, s0, s0 + 3.0).buffer(0.13, cap_style=2))
    bt = STRtree(foot)
    rt_lines = STRtree([ls for ls, t, _, _ in roads if t["highway"].replace("_link", "") not in FOOT])
    in_water = lambda x, y: bool(wmask[int(np.clip(round((N1 - y) / RES), 0, NY - 1)),
                                       int(np.clip(round((x - E0) / RES), 0, NX - 1))])
    inside = lambda x, y: E0 + 2 < x < E1 - 2 and N0 + 2 < y < N1 - 2
    hfn = lambda e, n: gsample(terrain, e, n)
    lamps, chains = details.furniture(roads, bt, in_water, inside, hfn, h01, MAIN, FOOT)
    if AREA.get("models"):
        # keep lamps / electric poles out of the landmark models
        _, _ms = model_placements(osm, terrain)
        keep_out = unary_union([g.buffer(6.0) for g in _ms])
        lamps = [l for l in lamps if not keep_out.contains(Point(l[0], -l[2]))]
        split = []
        for ch in chains:
            cur = []
            for q in ch:
                if keep_out.contains(Point(q[0], -q[2])):
                    if len(cur) > 1:
                        split.append(cur)
                    cur = []
                else:
                    cur.append(q)
            if len(cur) > 1:
                split.append(cur)
        chains = split
    lamps_by, poles_by, wires_by, posts = {}, {}, {}, []
    for l in lamps:
        k = tile_of(l[0], -l[2])
        if k:
            lamps_by.setdefault(k, []).append(l)
            posts.append((l[0], -l[2]))
    n_poles = 0
    for ch in chains:
        for a in range(len(ch)):
            x, y, z = ch[a]
            k = tile_of(x, -z)
            if not k:
                continue
            nb, pb = ch[min(a + 1, len(ch) - 1)], ch[max(a - 1, 0)]
            yaw = math.atan2(-(nb[2] - pb[2]), nb[0] - pb[0])
            poles_by.setdefault(k, []).append([x, y, z, round(yaw, 3)])
            posts.append((x, -z))
            n_poles += 1
            if a + 1 < len(ch):
                wires_by.setdefault(k, []).append([x, y, z, *ch[a + 1]])
    zebras = {}

    def mb_for(e, n):
        k = tile_of(e, n)
        return zebras.setdefault(k, MeshBuilder()) if k else None

    nz = details.zebras(osm, roads, hfn, MAIN, FOOT, mb_for)
    rail_geoms = details.railing_ring(river_u, [dk[0] for dk in decks], clip) if not river_u.is_empty else []
    log(f"  lamps {len(lamps)}, poles {n_poles}, zebra crossings {nz}, railing pieces {len(rail_geoms)}")

    osm_trees_by = {}
    for pt, t in osm.points:
        if t.get("natural") == "tree":
            k = tile_of(pt.x, pt.y)
            if k:
                osm_trees_by.setdefault(k, []).append(((pt.x, pt.y), t))
    landmarks = find_landmarks(tower)
    models, model_solids = model_placements(osm, terrain)
    tower_meta = clock_tower_meta(tower, terrain)
    # walk/collision/AO footprint of the new tower model: shaft + stepped plinth
    tower = Point(tower.centroid.x, tower.centroid.y).buffer(tower_meta["side"] / 2 + 1.4, cap_style=3)
    from shapely import affinity
    tower = affinity.rotate(tower, tower_meta["angle"], use_radians=True)
    del osm

    tower = unary_union([tower] + model_solids)       # clock tower plinth + landmark models: solid
    G.update(terrain=terrain, walk=walk, water_u=water_u, comps=comps, tower=tower, decks=decks,
             foot=foot, bt=bt, rt_lines=rt_lines, by_tile=by_tile, road_polys=road_polys,
             rt_main=STRtree(road_polys["main"]), rt_minor=STRtree(road_polys["minor"]),
             rt_foot=STRtree(road_polys["foot"]), rt_walk=STRtree(road_polys["walk"]),
             dashes=dashes, dash_tree=STRtree(dashes), rail_geoms=rail_geoms,
             rail_tree=STRtree(rail_geoms) if rail_geoms else None, posts=posts, zebras=zebras,
             lamps_by=lamps_by, poles_by=poles_by, wires_by=wires_by, osm_trees_by=osm_trees_by)

    jobs = sorted(ZONE_TILES)
    # Lal Chowk tiles first, so a partial build is already walkable at the origin
    jobs.sort(key=lambda ij: math.hypot(E0 + (ij[0] + 0.5) * T, N1 - (ij[1] + 0.5) * T))
    lite_jobs = [(i, j) for j in range(NTY) for i in range(NTX) if (i, j) not in ZONE_TILES]
    log(f"tiles: {len(jobs)} detailed + {len(lite_jobs)} water-only ({NTX} x {NTY} grid), {WORKERS} workers")
    all_fronts, n_b, n_t = [], 0, 0
    ctx = mp.get_context("fork")
    with ctx.Pool(WORKERS, maxtasksperchild=40) as pool:
        for k, (ij, fronts, nb, ntr) in enumerate(pool.imap_unordered(build_tile, jobs)):
            all_fronts += fronts
            n_b += nb
            n_t += ntr
            if (k + 1) % 20 == 0 or k + 1 == len(jobs):
                log(f"  {k + 1}/{len(jobs)} tiles  ({n_b} buildings, {n_t} trees)")

        lite = [ij for ij, has in pool.imap_unordered(build_lite, lite_jobs, chunksize=8) if has]
    log(f"  water-only tiles with water: {len(lite)}")

    glow_map(lamps, all_fronts)
    far = overview_and_far(base_level)
    meta = {
        "name": AREA["name"], "origin": {"lat": AREA["lat"], "lon": AREA["lon"]},
        "elevation_asl": base_level, "bounds": [E0, E1, N0, N1], "tile": T, "tiles": [NTX, NTY],
        "tile_samples": TS + 1, "res": RES, "tex": TEXT, "mask": MASKT,
        "lod_terrain": {"nx": len(range(0, NX, LOD_STEP)), "ny": len(range(0, NY, LOD_STEP)), "res": RES * LOD_STEP},
        "far": far, "spawn": {"x": 0.0, "z": 16.0},
        "tiles_full": sorted([list(ij) for ij in ZONE_TILES]), "tiles_lite": sorted([list(ij) for ij in lite]),
        "zones": [name for name, _ in AREA["zones"]], "clocktower": tower_meta, "models": models,
        "landmarks": landmarks,
        "attribution": "Map data © OpenStreetMap contributors · Buildings: Overture Maps (Google, Microsoft) · "
                       "Elevation: NASA SRTM via AWS Terrain Tiles · Imagery: Esri World Imagery",
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1))
    log(f"done → {OUT}  landmarks: {[l['name'] for l in meta['landmarks']]}")


if __name__ == "__main__":
    main()

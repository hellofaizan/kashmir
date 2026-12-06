"""Shared config, projection helpers and cached downloads."""
import json
import math
import os
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
RAW.mkdir(parents=True, exist_ok=True)

AREA = {
    "name": "srinagar",
    # origin: Ghanta Ghar, Lal Chowk (OSM way 671970123)
    "lat": 34.0712724,
    "lon": 74.8106107,
    # local bounds in metres (east0, east1, north0, north1), multiples of the tile size.
    # Everything inside gets terrain + satellite + water; only the zones get buildings etc.
    "bounds": (-800.0, 7200.0, -1600.0, 9600.0),
    "tile": 400.0,
    # detailed zones. ("rect", e0, n0, e1, n1) local metres | ("circle", lon, lat, r) |
    # ("line", [(lon, lat), ...], half_width)
    "zones": [
        ("Lal Chowk + Rajbagh", ("rect", -700.0, -1300.0, 2400.0, 700.0)),
        ("Hazratbal Dargah", ("circle", 74.84138, 34.12876, 700.0)),
        ("Fore Shore Road", ("line", [(74.84138, 34.12876), (74.83975, 34.13950), (74.84400, 34.14420),
                                      (74.84790, 34.14612), (74.85324, 34.14714), (74.85498, 34.14703),
                                      (74.85659, 34.14628), (74.86120, 34.14270), (74.86687, 34.13525),
                                      (74.87395, 34.13205), (74.87723, 34.12827), (74.87784, 34.12613)], 250.0)),
        ("Shalimar Ghat Road", ("line", [(74.86120, 34.14270), (74.86560, 34.14500), (74.87600, 34.14750)], 220.0)),
        ("SKUAST + Shalimar Bagh", ("circle", 74.87600, 34.14750, 750.0)),
    ],
    # hand-modelled landmarks (web/src/models.js). Local metres; "into" = direction (deg, from east,
    # counter-clockwise) of the road going *into* the campus, so the gate faces the other way.
    # Each gate's solid parts are boxes in gate space (x across the road, z along it, metres).
    "models": [
        {"kind": "dargah", "osm_way": 517005631, "dome": [2939.8, 6397.7], "axis": -74.6},
        {"kind": "gate_ku", "at": [2398.2, 6266.0], "into": 95.0,
         "solid": [[-6.4, -2.8, -0.65, 0.65], [3.6, 4.8, -0.6, 0.6], [-16.0, -6.4, -0.25, 0.25], [4.8, 16.0, -0.25, 0.25]]},
        {"kind": "gate_nit", "at": [2494.0, 5979.3], "into": -9.0,
         "solid": [[-7.4, -6.0, -0.7, 0.7], [6.0, 7.4, -0.7, 0.7], [-18.0, -7.4, -0.25, 0.25], [7.4, 18.0, -0.25, 0.25]]},
        {"kind": "gate_skuast", "at": [6089.5, 8270.8], "into": 30.3,
         "solid": [[-2.1, 2.1, -1.7, 1.7], [-8.7, -7.5, -0.6, 0.6], [7.5, 8.7, -0.6, 0.6], [-18.0, -8.7, -0.25, 0.25], [8.7, 18.0, -0.25, 0.25]]},
    ],
    # teleport points (lon, lat); Ghanta Ghar is added from OSM
    "landmarks": [
        ("Rajbagh", 74.82790, 34.06599),
        ("Hazratbal Dargah", 74.84030, 34.12860),
        ("Kashmir University, Sir Syed Gate", 74.83669, 34.12760),
        ("NIT Srinagar Main Gate", 74.83680, 34.12505),
        ("Fore Shore Road", 74.85498, 34.14703),
        ("SKUAST-K Main Gate", 74.87545, 34.14560),
        ("Shalimar Bagh", 74.87323, 34.14971),
    ],
}
if os.environ.get("K3D_TEST"):
    # small 1.6 km test area around Lal Chowk (uses the cached Lal Chowk downloads)
    AREA.update(name="lalchowk", bounds=(-800.0, 800.0, -800.0, 800.0),
                zones=[("Lal Chowk", ("rect", -800.0, -800.0, 800.0, 800.0))], landmarks=[])
OUT = ROOT / "web" / "public" / "data" / AREA["name"]

UA = {"User-Agent": "kashmir3d-dev/0.1 (open-data city prototype)"}

R_EARTH = 6378137.0
LAT0 = math.radians(AREA["lat"])
# Local tangent-plane scale (metres per degree) at the origin.
M_PER_DEG_LAT = 111132.92 - 559.82 * math.cos(2 * LAT0) + 1.175 * math.cos(4 * LAT0)
M_PER_DEG_LON = 111412.84 * math.cos(LAT0) - 93.5 * math.cos(3 * LAT0)


def to_local(lon, lat):
    """lon/lat -> (east, north) metres from the origin."""
    return ((lon - AREA["lon"]) * M_PER_DEG_LON, (lat - AREA["lat"]) * M_PER_DEG_LAT)


def to_lonlat(east, north):
    return (AREA["lon"] + east / M_PER_DEG_LON, AREA["lat"] + north / M_PER_DEG_LAT)


def zones_local():
    """[(name, shapely geometry in local metres)] and their union."""
    from shapely.geometry import LineString, Point, box
    from shapely.ops import unary_union
    out = []
    for name, z in AREA["zones"]:
        if z[0] == "rect":
            g = box(*z[1:])
        elif z[0] == "circle":
            g = Point(*to_local(z[1], z[2])).buffer(z[3], 24)
        else:
            g = LineString([to_local(*p) for p in z[1]]).buffer(z[2], 8)
        out.append((name, g))
    return out, unary_union([g for _, g in out])


def zone_tiles():
    """Tile indices (i, j) that touch a detailed zone (i from the west edge, j from the north edge)."""
    from shapely.geometry import box
    _, zu = zones_local()
    e0, e1, n0, n1 = AREA["bounds"]
    T = AREA["tile"]
    out = []
    for j in range(int(round((n1 - n0) / T))):
        for i in range(int(round((e1 - e0) / T))):
            if box(e0 + i * T, n1 - (j + 1) * T, e0 + (i + 1) * T, n1 - j * T).intersects(zu):
                out.append((i, j))
    return out


def bbox_lonlat(pad=0.0):
    e0, e1, n0, n1 = AREA["bounds"]
    w, s = to_lonlat(e0 - pad, n0 - pad)
    e, n = to_lonlat(e1 + pad, n1 + pad)
    return w, s, e, n


# --- Web Mercator tile maths ---------------------------------------------
def lonlat_to_tilef(lon, lat, z):
    n = 2.0 ** z
    x = (lon + 180.0) / 360.0 * n
    lr = math.radians(lat)
    y = (1.0 - math.asinh(math.tan(lr)) / math.pi) / 2.0 * n
    return x, y


def get_cached(url, path: Path, tries=5):
    if path.exists() and path.stat().st_size > 0:
        return path.read_bytes()
    delay = 2
    for i in range(tries):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            if r.status_code == 200:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(r.content)
                return r.content
            print(f"  {r.status_code} for {url}")
        except requests.RequestException as e:
            print(f"  error {e} for {url}")
        time.sleep(delay)
        delay *= 2
    raise RuntimeError(f"failed: {url}")


OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]


# chunk grid anchored where the first (bigger) city download put it, so those files are reused
_ANCHOR = (-2400.0, 5600.0, -1600.0, 6000.0)
_K = 5


def _chunk_grid():
    cw, cs = to_lonlat(_ANCHOR[0] - 150, _ANCHOR[2] - 150)
    ce, cn = to_lonlat(_ANCHOR[1] + 150, _ANCHOR[3] + 150)
    return cw, cs, (ce - cw) / _K, (cn - cs) / _K


def _merge(merged, elements):
    for el in elements:
        k = (el["type"], el["id"])
        old = merged.get(k)
        # keep the fullest copy ("out body" beats "out skel")
        if old is None or (len(el.get("tags", {})) + len(el.get("members", []))
                           > len(old.get("tags", {})) + len(old.get("members", []))):
            merged[k] = el


def fetch_osm():
    """Full OSM data for the detailed zones (chunked: Overpass struggles with big boxes)
    plus water bodies over the whole area (cheap), merged."""
    import math as _m
    from shapely.geometry import box as _box
    path = RAW / f"osm_{AREA['name']}.json"
    if path.exists():
        return json.loads(path.read_text())
    if AREA["name"] == "lalchowk":
        raise RuntimeError("test area expects data/raw/osm_lalchowk.json")
    _, zu = zones_local()
    zu = zu.buffer(150)
    cw, cs, dlon, dlat = _chunk_grid()
    w, s, e, n = bbox_lonlat(pad=150)
    merged = {}
    chunks = []
    for a in range(_m.floor((w - cw) / dlon), _m.ceil((e - cw) / dlon)):
        for b in range(_m.floor((s - cs) / dlat), _m.ceil((n - cs) / dlat)):
            c_w, c_s = cw + a * dlon, cs + b * dlat
            x0, y0 = to_local(c_w, c_s)
            x1, y1 = to_local(c_w + dlon, c_s + dlat)
            if _box(x0, y0, x1, y1).intersects(zu):
                chunks.append((a, b, c_w, c_s))
    print(f"  OSM: {len(chunks)} chunks for the zones", flush=True)
    for a, b, c_w, c_s in chunks:
        name = f"{a}{b}" if 0 <= a < 10 and 0 <= b < 10 else f"{a}_{b}"
        part = RAW / f"osm_{AREA['name']}_{_K}_{name}.json"
        if part.exists():
            d = json.loads(part.read_text())
        else:
            d = _overpass(c_w, c_s, c_w + dlon, c_s + dlat)
            part.write_text(json.dumps(d))
            print(f"    chunk {name} ok", flush=True)
        _merge(merged, d["elements"])
    wpart = RAW / f"osm_{AREA['name']}_water.json"
    if wpart.exists():
        d = json.loads(wpart.read_text())
    else:
        d = _overpass(w, s, e, n, water_only=True)
        wpart.write_text(json.dumps(d))
    _merge(merged, d["elements"])
    data = {"elements": list(merged.values())}
    path.write_text(json.dumps(data))
    return data


def _overpass(w, s, e, n, water_only=False):
    if water_only:
        bb = f"({s},{w},{n},{e})"
        q = f"""[out:json][timeout:180];
(
  way["natural"="water"]{bb}; relation["natural"="water"]{bb};
  way["water"]{bb}; relation["water"]{bb};
  way["waterway"~"riverbank|river|canal"]{bb}; relation["waterway"="riverbank"]{bb};
);
out body; >; out skel qt;"""
        return _post(q)
    q = f"""[out:json][timeout:120];
(
  way({s},{w},{n},{e});
  relation["type"="multipolygon"]({s},{w},{n},{e});
  node["natural"="tree"]({s},{w},{n},{e});
  node["highway"="street_lamp"]({s},{w},{n},{e});
);
out body; >; out skel qt;"""
    return _post(q)


def _post(q):
    delay = 3
    for attempt in range(16):
        url = OVERPASS[attempt % len(OVERPASS)]
        try:
            print(f"  overpass: {url}")
            r = requests.post(url, data={"data": q}, headers=UA, timeout=180)
            if r.status_code == 200 and r.text.lstrip().startswith("{"):
                return r.json()
            print(f"  {r.status_code}")
        except requests.RequestException as ex:
            print(f"  error {ex}")
        time.sleep(delay)
        delay = min(delay * 2, 30)
    raise RuntimeError("Overpass failed")

"""XYZ tile access (satellite + terrarium elevation): parallel prefetch into the
disk cache, and resampling onto local metre coordinates using only the tiles a
given request needs (the whole city at z18 would not fit in memory)."""
import io
import math
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

from common import RAW, bbox_lonlat, get_cached, lonlat_to_tilef, to_lonlat

SOURCES = {
    "sat": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    "dem": "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png",
}


def _path(kind, z, x, y):
    ext = "png" if kind == "dem" else "jpg"
    return RAW / "tiles" / kind / str(z) / f"{x}_{y}.{ext}"


def _fetch(kind, z, x, y):
    return get_cached(SOURCES[kind].format(z=z, x=x, y=y), _path(kind, z, x, y))


def tile_range(z, w, s, e, n):
    x0, y0 = lonlat_to_tilef(w, n, z)
    x1, y1 = lonlat_to_tilef(e, s, z)
    return int(x0), int(y0), int(x1), int(y1)


def prefetch(kind, z, pad=200, bbox=None, workers=6):
    w, s, e, n = bbox or bbox_lonlat(pad)
    tx0, ty0, tx1, ty1 = tile_range(z, w, s, e, n)
    todo = [(x, y) for y in range(ty0, ty1 + 1) for x in range(tx0, tx1 + 1)
            if not _path(kind, z, x, y).exists()]
    total = (tx1 - tx0 + 1) * (ty1 - ty0 + 1)
    print(f"  {kind} z{z}: {total} tiles, {len(todo)} to download", flush=True)
    done = 0
    with ThreadPoolExecutor(workers) as ex:
        for _ in ex.map(lambda xy: _fetch(kind, z, *xy), todo):
            done += 1
            if done % 250 == 0:
                print(f"    {done}/{len(todo)}", flush=True)


_mcache = OrderedDict()


def mosaic_range(kind, z, tx0, ty0, tx1, ty1):
    key = (kind, z, tx0, ty0, tx1, ty1)
    if key in _mcache:
        _mcache.move_to_end(key)
        return _mcache[key]
    img = Image.new("RGB", ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256))
    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            data = _fetch(kind, z, tx, ty)
            img.paste(Image.open(io.BytesIO(data)).convert("RGB"), ((tx - tx0) * 256, (ty - ty0) * 256))
    arr = np.asarray(img)
    _mcache[key] = arr
    while len(_mcache) > 3:
        _mcache.popitem(last=False)
    return arr


def bilinear(arr, px, py):
    """Sample arr (H,W[,C]) at float pixel coords (pixel centres at +0.5)."""
    px = px - 0.5
    py = py - 0.5
    H, W = arr.shape[:2]
    x0 = np.clip(np.floor(px).astype(np.int32), 0, W - 2)
    y0 = np.clip(np.floor(py).astype(np.int32), 0, H - 2)
    fx = np.clip(px - x0, 0, 1).astype(np.float32)
    fy = np.clip(py - y0, 0, 1).astype(np.float32)
    if arr.ndim == 3:
        fx = fx[..., None]
        fy = fy[..., None]
    a = arr[y0, x0]
    b = arr[y0, x0 + 1]
    c = arr[y0 + 1, x0]
    d = arr[y0 + 1, x0 + 1]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy


def sample_grid(kind, z, east, north, decode=None, **_):
    """Resample tiles at local (east, north) metre arrays. Only loads the tiles covering them."""
    east = np.asarray(east, np.float64)
    north = np.asarray(north, np.float64)
    lon, lat = to_lonlat(east, north)
    n = 2.0 ** z
    gx = (lon + 180.0) / 360.0 * n
    gy = (1.0 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2.0 * n
    tx0, ty0 = int(np.floor(gx.min() - 0.01)), int(np.floor(gy.min() - 0.01))
    tx1, ty1 = int(np.floor(gx.max() + 0.01)), int(np.floor(gy.max() + 0.01))
    arr = mosaic_range(kind, z, tx0, ty0, tx1, ty1).astype(np.float32)
    if decode:
        arr = decode(arr)
    return bilinear(arr, (gx - tx0) * 256, (gy - ty0) * 256)


def terrarium(arr):
    return arr[..., 0] * 256.0 + arr[..., 1] + arr[..., 2] / 256.0 - 32768.0

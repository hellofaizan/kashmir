"""Download (and cache) the map tiles the build needs: elevation + overview photo for the
whole area, street-level photo (z18) only for tiles in the detailed zones."""
import tiles
from common import AREA, to_lonlat, zone_tiles

if __name__ == "__main__":
    tiles.prefetch("dem", 15)
    tiles.prefetch("sat", 16)          # overview texture (~2 m/px)
    FAR = 60000
    w, s = to_lonlat(-FAR / 2, -FAR / 2)
    e, n = to_lonlat(FAR / 2, FAR / 2)
    tiles.prefetch("dem", 11, bbox=(w, s, e, n))
    tiles.prefetch("sat", 13, bbox=(w, s, e, n))
    e0, e1, n0, n1 = AREA["bounds"]
    T = AREA["tile"]
    zt = zone_tiles()
    print(f"  {len(zt)} zone tiles", flush=True)
    for k, (i, j) in enumerate(zt):
        a, b = to_lonlat(e0 + i * T - 20, n1 - (j + 1) * T - 20)
        c, d = to_lonlat(e0 + (i + 1) * T + 20, n1 - j * T + 20)
        tiles.prefetch("sat", 18, bbox=(a, b, c, d), workers=6)
    print("tiles downloaded", flush=True)

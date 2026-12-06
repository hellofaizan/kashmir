"""Download (and cache) the vector data the city build needs (map tiles: fetch_tiles.py)."""
import overture
from common import fetch_osm

if __name__ == "__main__":
    print("Overture buildings", flush=True)
    print(f"  {len(overture.fetch_buildings()['features'])} buildings", flush=True)
    print("OSM", flush=True)
    print(f"  {len(fetch_osm()['elements'])} elements", flush=True)
    print("vectors downloaded", flush=True)

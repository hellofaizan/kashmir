"""Building footprints from Overture Maps (OSM + Microsoft + Google ML footprints).
OSM alone has only a few hundred buildings around Lal Chowk; Overture fills the gaps."""
import json

from common import AREA, RAW, bbox_lonlat

RELEASE = "2026-11-18.0"


def fetch_buildings():
    path = RAW / f"overture_buildings_{AREA['name']}.geojson"
    if path.exists():
        return json.loads(path.read_text())
    import duckdb

    w, s, e, n = bbox_lonlat(pad=150)
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
    q = f"""
    SELECT id, height, num_floors, class, subtype, roof_shape, roof_color, facade_color,
           sources[1].dataset AS src, ST_AsGeoJSON(geometry) AS geom
    FROM read_parquet('s3://overturemaps-us-west-2/release/{RELEASE}/theme=buildings/type=building/*', hive_partitioning=1)
    WHERE bbox.xmin < {e} AND bbox.xmax > {w} AND bbox.ymin < {n} AND bbox.ymax > {s}
    """
    rows = con.execute(q).fetchall()
    cols = ["id", "height", "num_floors", "class", "subtype", "roof_shape", "roof_color", "facade_color", "src"]
    feats = [{"type": "Feature", "properties": dict(zip(cols, r[:-1])), "geometry": json.loads(r[-1])} for r in rows]
    fc = {"type": "FeatureCollection", "features": feats}
    path.write_text(json.dumps(fc))
    return fc


if __name__ == "__main__":
    from collections import Counter
    fc = fetch_buildings()
    print(len(fc["features"]), Counter(f["properties"]["src"] for f in fc["features"]))
    print("with height", sum(1 for f in fc["features"] if f["properties"]["height"]))

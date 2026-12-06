"""Turn raw Overpass JSON into shapely geometries in local metres."""
from collections import defaultdict

from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import linemerge, polygonize, unary_union
from shapely.validation import make_valid

from common import AREA, to_local


class OSM:
    def __init__(self, data):
        self.nodes = {}
        self.ways = {}
        self.rels = []
        self.points = []  # tagged nodes
        for e in data["elements"]:
            if e["type"] == "node":
                self.nodes[e["id"]] = to_local(e["lon"], e["lat"])
                if e.get("tags"):
                    self.points.append((Point(self.nodes[e["id"]]), e["tags"]))
            elif e["type"] == "way":
                self.ways[e["id"]] = e
            elif e["type"] == "relation":
                self.rels.append(e)
        e0, e1, n0, n1 = AREA["bounds"]
        self.clip = box(e0, n0, e1, n1)
        self.clip_pad = box(e0 - 100, n0 - 100, e1 + 100, n1 + 100)

    def coords(self, way):
        return [self.nodes[n] for n in way.get("nodes", []) if n in self.nodes]

    def way_geom(self, way, area):
        c = self.coords(way)
        if len(c) < 2:
            return None
        closed = way["nodes"][0] == way["nodes"][-1]
        if area and closed and len(c) >= 4:
            p = Polygon(c)
            return p if p.is_valid else make_valid(p)
        return LineString(c)

    def areas(self, pred):
        """Closed ways + multipolygon relations whose tags match pred -> [(geom, tags, id)]."""
        out = []
        for w in self.ways.values():
            t = w.get("tags", {})
            if t and pred(t):
                g = self.way_geom(w, True)
                if g is not None and g.geom_type in ("Polygon", "MultiPolygon", "GeometryCollection"):
                    g = _polys(g)
                    if g is not None and g.intersects(self.clip_pad):
                        out.append((g, t, w["id"]))
        for r in self.rels:
            t = r.get("tags", {})
            if not pred(t):
                continue
            g = self.multipolygon(r)
            if g is not None and not g.is_empty and g.intersects(self.clip_pad):
                out.append((g, t, -r["id"]))
        return out

    def lines(self, pred):
        out = []
        for w in self.ways.values():
            t = w.get("tags", {})
            if t and pred(t):
                c = self.coords(w)
                if len(c) >= 2:
                    ls = LineString(c)
                    if ls.intersects(self.clip_pad):
                        out.append((ls, t, w["id"]))
        return out

    def multipolygon(self, rel):
        outer, inner = [], []
        for m in rel.get("members", []):
            if m["type"] != "way" or m["ref"] not in self.ways:
                continue
            c = self.coords(self.ways[m["ref"]])
            if len(c) < 2:
                continue
            (inner if m.get("role") == "inner" else outer).append(LineString(c))
        if not outer:
            return None
        try:
            outer_p = list(polygonize(linemerge(outer)))
            inner_p = list(polygonize(linemerge(inner))) if inner else []
        except Exception:
            return None
        if not outer_p:
            return None
        g = unary_union(outer_p)
        if inner_p:
            g = g.difference(unary_union(inner_p))
        return _polys(make_valid(g))


def _polys(g):
    if g.geom_type == "Polygon":
        return g
    if g.geom_type == "MultiPolygon":
        return g
    if g.geom_type == "GeometryCollection":
        ps = [x for x in g.geoms if x.geom_type in ("Polygon", "MultiPolygon")]
        if ps:
            return unary_union(ps)
    return None


def iter_polys(g):
    if g is None or g.is_empty:
        return
    if g.geom_type == "Polygon":
        yield g
    elif g.geom_type in ("MultiPolygon", "GeometryCollection"):
        for x in g.geoms:
            yield from iter_polys(x)

"""Coordinate systems: WGS84 (EPSG:4326) <-> S-JTSK / Krovak East North (EPSG:5514).

ČÚZK services use EPSG:5514 (ArcGIS WKID 102067). All metric computations
(areas, slopes, distances) are done in S-JTSK, which is in metres.
"""
from functools import lru_cache

from pyproj import Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform as shp_transform

WGS84 = 4326
SJTSK = 5514

# Bounding box of the Czech Republic (with a small margin) in WGS84
CZ_BBOX = (12.0, 48.5, 18.95, 51.1)


@lru_cache(maxsize=4)
def _transformer(src, dst):
    return Transformer.from_crs(src, dst, always_xy=True)


def to_sjtsk(lon, lat):
    return _transformer(WGS84, SJTSK).transform(lon, lat)


def to_wgs84(x, y):
    return _transformer(SJTSK, WGS84).transform(x, y)


def geom_to_sjtsk(geom):
    return shp_transform(_transformer(WGS84, SJTSK).transform, geom)


def geom_to_wgs84(geom):
    return shp_transform(_transformer(SJTSK, WGS84).transform, geom)


def geojson_to_sjtsk(geojson_geom):
    return geom_to_sjtsk(shape(geojson_geom))


def sjtsk_to_geojson(geom, precision=7):
    g = geom_to_wgs84(geom)
    return _round_coords(mapping(g), precision)


def _round_coords(obj, p):
    if isinstance(obj, dict):
        return {k: _round_coords(v, p) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(float(v), p) for v in obj]
        return [_round_coords(v, p) for v in obj]
    return obj


def in_czechia(lon, lat):
    w, s, e, n = CZ_BBOX
    return w <= lon <= e and s <= lat <= n

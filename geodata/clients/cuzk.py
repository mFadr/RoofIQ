"""Client for the public ČÚZK services (ags.cuzk.gov.cz).

Verified services (2026-12):
  * RÚIAN MapServer (Query): layers 1 AdresniMisto, 3 StavebniObjekt, 5 Parcela, 7 KatastralniUzemi
  * dmp/ImageServer   – DMP OK, digital surface model from image correlation, 0.5 m, Float32, EPSG:5514
  * dmr5g/ImageServer – DMR 5G, digital terrain model, 2 m grid, Float32, EPSG:5514
  * ORTOFOTO/MapServer – orthophoto (export of images; not analytical data)

ImageServer `exportImage` with `format=tiff&pixelType=F32` returns the real elevation
values (not a rendered picture), which is what the roof analysis uses.
"""
import datetime as dt
import io
import logging
from dataclasses import dataclass, field

import numpy as np
from django.conf import settings
from shapely.geometry import Point, shape

from geodata import crs
from geodata.clients.http import ExternalServiceError, get_bytes, get_json

log = logging.getLogger("roofiq.cuzk")

DAY = 60 * 60 * 24


def _cfg(key):
    return settings.ROOFIQ[key]


# ---------------------------------------------------------------------------
# RÚIAN
# ---------------------------------------------------------------------------
def _query_layer(layer, **params):
    base = {
        "f": "geojson",
        "outFields": "*",
        "returnGeometry": "true",
        "outSR": crs.SJTSK,
    }
    base.update(params)
    return get_json("RÚIAN", f"{_cfg('CUZK_RUIAN_URL')}/{layer}/query", base, cache_seconds=7 * DAY)


def _point_params(lon, lat, distance=None):
    p = {
        "geometry": f"{lon},{lat}",
        "geometryType": "esriGeometryPoint",
        "inSR": crs.WGS84,
        "spatialRel": "esriSpatialRelIntersects",
    }
    if distance:
        p.update(distance=distance, units="esriSRUnit_Meter")
    return p


def _ms_to_date(ms):
    if ms is None:
        return None
    try:
        return (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=ms)).date().isoformat()
    except (OverflowError, TypeError):
        return None


@dataclass
class BuildingRecord:
    code: int
    footprint: object  # shapely geometry in EPSG:5514
    attrs: dict = field(default_factory=dict)
    source: str = "RÚIAN – stavební objekt"

    @property
    def area_m2(self):
        return self.footprint.area

    def summary(self):
        a = self.attrs
        return {
            "ruian_code": self.code,
            "house_numbers": a.get("cisladomovni"),
            "floors": a.get("pocetpodlazi"),
            "built_up_area_m2": a.get("zastavenaplocha"),
            "flats": a.get("pocetbytu"),
            "completed": _ms_to_date(a.get("dokonceni")),
            "identification_parcel_id": a.get("identifikacniparcela"),
            "footprint_area_m2": round(self.area_m2, 1),
        }


def find_building_at(lon, lat, search_radius_m=25):
    """Return the RÚIAN building containing (or nearest to) the point, or None."""
    data = _query_layer(3, **_point_params(lon, lat))
    feats = data.get("features") or []
    if not feats:
        data = _query_layer(3, **_point_params(lon, lat, distance=search_radius_m))
        feats = data.get("features") or []
    feats = [f for f in feats if f.get("geometry")]
    if not feats:
        return None
    x, y = crs.to_sjtsk(lon, lat)
    pt = Point(x, y)
    best = min(feats, key=lambda f: shape(f["geometry"]).distance(pt))
    geom = shape(best["geometry"])
    if not geom.is_valid:
        geom = geom.buffer(0)
    props = best.get("properties") or {}
    return BuildingRecord(code=int(props.get("kod")), footprint=geom, attrs=props)


def get_building_by_code(code):
    data = _query_layer(3, where=f"kod = {int(code)}")
    feats = [f for f in data.get("features") or [] if f.get("geometry")]
    if not feats:
        return None
    geom = shape(feats[0]["geometry"])
    if not geom.is_valid:
        geom = geom.buffer(0)
    return BuildingRecord(code=int(code), footprint=geom, attrs=feats[0].get("properties") or {})


def addresses_for_building(code):
    data = _query_layer(1, where=f"stavebniobjekt = {int(code)}", returnGeometry="false",
                        outFields="adresa,kod")
    return [f["properties"]["adresa"] for f in data.get("features") or [] if f.get("properties", {}).get("adresa")]


def nearest_address(lon, lat, radius_m=40):
    data = _query_layer(1, **_point_params(lon, lat, distance=radius_m), outFields="adresa,kod,stavebniobjekt")
    feats = data.get("features") or []
    if not feats:
        return None
    x, y = crs.to_sjtsk(lon, lat)
    pt = Point(x, y)
    best = min(feats, key=lambda f: shape(f["geometry"]).distance(pt))
    return best["properties"]


def parcel_at(lon, lat):
    data = _query_layer(5, **_point_params(lon, lat), returnGeometry="false",
                        outFields="id,cisloparcely,katastralniuzemi,vymeraparcely,druhcislovanikod")
    feats = data.get("features") or []
    if not feats:
        return None
    p = feats[0]["properties"]
    result = {
        "parcel_id": p.get("id"),
        "parcel_number": p.get("cisloparcely"),
        "parcel_area_m2": p.get("vymeraparcely"),
        "cadastral_area_code": p.get("katastralniuzemi"),
        "cadastral_area_name": None,
    }
    if p.get("katastralniuzemi"):
        try:
            ku = _query_layer(7, where=f"kod = {int(p['katastralniuzemi'])}", returnGeometry="false",
                              outFields="kod,nazev")
            kf = ku.get("features") or []
            if kf:
                result["cadastral_area_name"] = kf[0]["properties"].get("nazev")
        except ExternalServiceError:
            pass
    return result


def neighbour_footprints(bbox_sjtsk):
    """Building footprints intersecting a bbox (x0, y0, x1, y1) in S-JTSK."""
    x0, y0, x1, y1 = bbox_sjtsk
    data = _query_layer(
        3,
        geometry=f"{x0},{y0},{x1},{y1}",
        geometryType="esriGeometryEnvelope",
        inSR=crs.SJTSK,
        spatialRel="esriSpatialRelIntersects",
        outFields="kod",
    )
    out = []
    for f in data.get("features") or []:
        if f.get("geometry"):
            g = shape(f["geometry"])
            out.append(g if g.is_valid else g.buffer(0))
    return out


# ---------------------------------------------------------------------------
# Elevation rasters (DMP OK / DMR 5G)
# ---------------------------------------------------------------------------
@dataclass
class Raster:
    data: np.ndarray          # 2-D float array, NaN = no data
    transform: object         # rasterio Affine
    resolution: float
    bbox: tuple               # (x0, y0, x1, y1) in EPSG:5514
    source: str


def export_elevation(kind, bbox_sjtsk, resolution):
    """Download a Float32 GeoTIFF from the ČÚZK ImageServer and return a Raster.

    kind: 'dmp' (DMP OK – surface incl. buildings and vegetation) or 'dmr' (DMR 5G – terrain).
    """
    import rasterio
    from rasterio.transform import from_bounds

    url = _cfg("CUZK_DMP_URL") if kind == "dmp" else _cfg("CUZK_DMR_URL")
    label = "DMP OK" if kind == "dmp" else "DMR 5G"
    x0, y0, x1, y1 = bbox_sjtsk
    w = max(2, int(round((x1 - x0) / resolution)))
    h = max(2, int(round((y1 - y0) / resolution)))
    if w > 4000 or h > 4000:
        raise ExternalServiceError(label, "požadovaná oblast je příliš velká")
    params = {
        "bbox": f"{x0},{y0},{x1},{y1}",
        "bboxSR": crs.SJTSK,
        "imageSR": crs.SJTSK,
        "size": f"{w},{h}",
        "format": "tiff",
        "pixelType": "F32",
        "noData": -9999,
        "noDataInterpretation": "esriNoDataMatchAny",
        "interpolation": "RSP_BilinearInterpolation",
        "f": "image",
    }
    content = get_bytes(label, f"{url}/exportImage", params, cache_seconds=30 * DAY)
    try:
        with rasterio.MemoryFile(io.BytesIO(content)) as mem, mem.open() as ds:
            arr = ds.read(1).astype("float64")
            nodata = ds.nodata
    except Exception as exc:  # rasterio raises various error types for corrupt data
        raise ExternalServiceError(label, f"nelze načíst rastr ({exc})") from exc
    if nodata is not None:
        arr[arr == nodata] = np.nan
    arr[(arr < -500) | (arr > 2000)] = np.nan  # outside the plausible altitude range of Czechia
    if np.isnan(arr).all():
        raise ExternalServiceError(label, "pro danou oblast nejsou k dispozici výšková data")
    transform = from_bounds(x0, y0, x1, y1, arr.shape[1], arr.shape[0])
    return Raster(arr, transform, (x1 - x0) / arr.shape[1], (x0, y0, x1, y1), label)


def export_orthophoto_png(bbox_sjtsk, px=512):
    """Orthophoto image (PNG bytes) for a bbox – used for the report and CV preview."""
    x0, y0, x1, y1 = bbox_sjtsk
    ratio = (y1 - y0) / (x1 - x0)
    params = {
        "bbox": f"{x0},{y0},{x1},{y1}",
        "bboxSR": crs.SJTSK,
        "imageSR": crs.SJTSK,
        "size": f"{px},{max(16, int(px * ratio))}",
        "format": "png",
        "f": "image",
    }
    return get_bytes("Ortofoto ČR", f"{_cfg('CUZK_ORTOFOTO_URL')}/export", params, cache_seconds=30 * DAY)

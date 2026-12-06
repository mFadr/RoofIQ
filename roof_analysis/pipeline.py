"""Roof analysis pipeline: footprint + elevation data -> roof segments with geometry and shading."""
import logging
import math

import numpy as np
from django.conf import settings
from shapely.affinity import rotate
from shapely.geometry import LineString, Point
from shapely.ops import split

from geodata import crs
from geodata.clients import cuzk
from geodata.clients.http import ExternalServiceError
from roof_analysis import shading
from roof_analysis.segmentation import SECTOR_NAMES, aspect_to_sector
from roof_analysis.segmenters import DsmPlaneSegmenter

log = logging.getLogger("roofiq.roof")


def _source(name, status, detail=""):
    return {"name": name, "status": status, "detail": detail}


def analyze_roof(footprint, lon, lat):
    """Run the roof analysis for a footprint (shapely, EPSG:5514).

    Returns a JSON-serialisable dict. Segments additionally carry non-serialisable
    keys ('polygon', 'mask') that the caller strips after the solar evaluation.
    """
    cfg = settings.ROOFIQ
    res = cfg["DSM_RESOLUTION_M"]
    radius = cfg["SHADING_RADIUS_M"]
    sources = []
    warnings = []

    minx, miny, maxx, maxy = footprint.bounds
    pad = radius + 2
    bbox = (math.floor(minx - pad), math.floor(miny - pad), math.ceil(maxx + pad), math.ceil(maxy + pad))

    # --- elevation data ---------------------------------------------------
    dsm = None
    try:
        dsm = cuzk.export_elevation("dmp", bbox, res)
        sources.append(_source("DMP OK (ČÚZK)", "ok", f"digitální model povrchu, rastr {res} m, EPSG:5514"))
    except ExternalServiceError as exc:
        sources.append(_source("DMP OK (ČÚZK)", "unavailable", str(exc)))

    dmr = None
    try:
        dmr = cuzk.export_elevation("dmr", bbox, 2.0)
        sources.append(_source("DMR 5G (ČÚZK)", "ok", "digitální model reliéfu, rastr 2 m"))
    except ExternalServiceError as exc:
        sources.append(_source("DMR 5G (ČÚZK)", "unavailable", str(exc)))

    if dsm is None:
        result = _demo_roof(footprint)
        result["data_sources"] = sources
        result["warnings"] = warnings + [
            "Výšková data DMP OK nejsou dostupná – geometrie střechy je DEMONSTRAČNÍ (předpokládaná "
            "sedlová střecha se sklonem 35°). Výsledky neodpovídají skutečné budově."
        ]
        return result

    # --- segmentation -----------------------------------------------------
    segmenter = DsmPlaneSegmenter()
    segments, _labels, diag = segmenter.segment(dsm, footprint)
    if diag["nodata_fraction"] > 0.2:
        warnings.append(f"Pro {diag['nodata_fraction']:.0%} plochy střechy chybí výšková data.")

    # --- terrain / building height -----------------------------------------
    terrain_alt = None
    if dmr is not None:
        ring = footprint.buffer(6).difference(footprint.buffer(1))
        from rasterio import features as rfeat

        m = rfeat.rasterize([(ring, 1)], out_shape=dmr.data.shape, transform=dmr.transform).astype(bool)
        vals = dmr.data[m]
        vals = vals[np.isfinite(vals)]
        if vals.size:
            terrain_alt = float(np.median(vals))
    roof_vals = np.concatenate([dsm.data[s["mask"]] for s in segments]) if segments else np.array([])
    roof_vals = roof_vals[np.isfinite(roof_vals)]
    roof_median = float(np.median(roof_vals)) if roof_vals.size else None
    roof_max = float(np.percentile(roof_vals, 98)) if roof_vals.size else None
    building_height = (roof_max - terrain_alt) if (roof_max is not None and terrain_alt is not None) else None
    if building_height is not None and building_height < 2.5:
        warnings.append(
            "Výška povrchu nad terénem je menší než 2,5 m – výšková data nemusí zachycovat tuto budovu "
            "(např. stavba vznikla až po pořízení podkladů DMP OK). Výsledky berte s rezervou."
        )

    # --- shading -------------------------------------------------------------
    neighbours = []
    try:
        neighbours = [g for g in cuzk.neighbour_footprints(bbox) if not g.equals(footprint)]
        sources.append(_source("RÚIAN – okolní budovy", "ok", f"{len(neighbours)} budov v okruhu {int(radius)} m"))
    except ExternalServiceError as exc:
        sources.append(_source("RÚIAN – okolní budovy", "unavailable", str(exc)))

    for s in segments:
        s["shading"] = shading.segment_horizon(dsm, s["mask"], footprint, neighbours, radius)

    # --- serialise -----------------------------------------------------------
    out_segments = []
    for i, s in enumerate(segments, start=1):
        c = s["polygon"].centroid
        clon, clat = crs.to_wgs84(c.x, c.y)
        reliability = "vysoká" if s["plane_rmse_m"] < 0.25 else ("střední" if s["plane_rmse_m"] < 0.6 else "nízká")
        out_segments.append({
            "id": i,
            "name": f"Segment {i}",
            "sector": s["sector"],
            "orientation_name": SECTOR_NAMES[s["sector"]],
            "aspect_deg": round(s["aspect_deg"], 1),
            "slope_deg": round(s["slope_deg"], 1),
            "is_flat": bool(s["is_flat"]),
            "plan_area_m2": round(s["plan_area_m2"], 1),
            "true_area_m2": round(s["true_area_m2"], 1),
            "height_mean_m": round(s["height_mean_m"], 2) if s["height_mean_m"] is not None else None,
            "height_above_terrain_m": round(s["height_mean_m"] - terrain_alt, 1)
            if (s["height_mean_m"] is not None and terrain_alt is not None) else None,
            "plane_rmse_m": round(s["plane_rmse_m"], 2),
            "reliability": reliability,
            "centroid": [round(clon, 7), round(clat, 7)],
            "geometry": crs.sjtsk_to_geojson(s["polygon"]),
            "shading": s["shading"],
            "polygon": s["polygon"],  # internal, removed before saving
        })

    plan_total = sum(s["plan_area_m2"] for s in out_segments)
    return {
        "demo": False,
        "method": segmenter.name,
        "data_sources": sources,
        "warnings": warnings,
        "roof": {
            "footprint_area_m2": round(footprint.area, 1),
            "plan_area_m2": round(plan_total, 1),
            "true_area_m2": round(sum(s["true_area_m2"] for s in out_segments), 1),
            "segment_count": len(out_segments),
            "roof_altitude_median_m": round(roof_median, 1) if roof_median is not None else None,
            "terrain_altitude_m": round(terrain_alt, 1) if terrain_alt is not None else None,
            "building_height_m": round(building_height, 1) if building_height is not None else None,
            "dsm_nodata_fraction": round(diag["nodata_fraction"], 3),
            "shading_evaluated": True,
            "shading_radius_m": radius,
        },
        "segments": out_segments,
    }


def _demo_roof(footprint):
    """DEMO: assume a gable roof (35°) with the ridge along the footprint's long axis."""
    mrr = footprint.minimum_rotated_rectangle
    coords = list(mrr.exterior.coords)[:4]
    edges = [(coords[i], coords[(i + 1) % 4]) for i in range(4)]
    long_edge = max(edges, key=lambda e: Point(e[0]).distance(Point(e[1])))
    dx, dy = long_edge[1][0] - long_edge[0][0], long_edge[1][1] - long_edge[0][1]
    ridge_angle = math.degrees(math.atan2(dy, dx))
    c = footprint.centroid
    L = max(mrr.bounds[2] - mrr.bounds[0], mrr.bounds[3] - mrr.bounds[1]) * 2
    ridge = rotate(LineString([(c.x - L, c.y), (c.x + L, c.y)]), ridge_angle, origin=c)
    parts = list(split(footprint, ridge).geoms) if footprint.is_valid else [footprint]
    if len(parts) < 2:
        parts = [footprint]
    segs = []
    for i, p in enumerate(sorted(parts, key=lambda g: -g.area)[:2], start=1):
        pc = p.centroid
        aspect = (math.degrees(math.atan2(pc.x - c.x, pc.y - c.y)) + 360) % 360
        slope = 35.0 if len(parts) > 1 else 0.0
        sector = aspect_to_sector(aspect) if slope else "FLAT"
        lon, lat = crs.to_wgs84(pc.x, pc.y)
        segs.append({
            "id": i, "name": f"Segment {i} (DEMO)", "sector": sector,
            "orientation_name": SECTOR_NAMES[sector], "aspect_deg": round(aspect, 1), "slope_deg": slope,
            "is_flat": slope == 0, "plan_area_m2": round(p.area, 1),
            "true_area_m2": round(p.area / math.cos(math.radians(slope)), 1),
            "height_mean_m": None, "height_above_terrain_m": None, "plane_rmse_m": None,
            "reliability": "demonstrační", "centroid": [round(lon, 7), round(lat, 7)],
            "geometry": crs.sjtsk_to_geojson(p), "shading": None, "polygon": p,
        })
    return {
        "demo": True,
        "method": "DEMO – předpokládaná sedlová střecha",
        "roof": {
            "footprint_area_m2": round(footprint.area, 1),
            "plan_area_m2": round(sum(s["plan_area_m2"] for s in segs), 1),
            "true_area_m2": round(sum(s["true_area_m2"] for s in segs), 1),
            "segment_count": len(segs),
            "roof_altitude_median_m": None, "terrain_altitude_m": None, "building_height_m": None,
            "dsm_nodata_fraction": None, "shading_evaluated": False, "shading_radius_m": None,
        },
        "segments": segs,
    }

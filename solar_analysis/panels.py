"""Panel layout on a roof segment.

Pitched roofs: panels lie in the roof plane. The segment polygon is rotated so that the
down-slope direction points to -y and stretched by 1/cos(slope) to obtain the true in-plane
geometry; a regular grid of panels (portrait and landscape, several grid offsets) is tested
and the layout with the most fully contained panels wins.

Flat roofs: south-facing rows tilted by `flat_roof_tilt_deg` with row spacing to limit
mutual shading; the plan footprint of one panel is (width × height·cos(tilt)).
"""
import math

import numpy as np
import shapely
from shapely.affinity import rotate, scale


def _grid_count(poly, cell_w, cell_h, pan_w, pan_h, offsets=4):
    minx, miny, maxx, maxy = poly.bounds
    best = (0, None)
    for ox in np.linspace(0, cell_w, offsets, endpoint=False):
        for oy in np.linspace(0, cell_h, offsets, endpoint=False):
            xs = np.arange(minx - ox, maxx, cell_w)
            ys = np.arange(miny - oy, maxy, cell_h)
            if xs.size * ys.size > 20000:
                return best
            gx, gy = np.meshgrid(xs, ys)
            gx, gy = gx.ravel(), gy.ravel()
            boxes = shapely.box(gx, gy, gx + pan_w, gy + pan_h)
            inside = shapely.contains_properly(poly, boxes) | shapely.within(boxes, poly)
            n = int(inside.sum())
            if n > best[0]:
                best = (n, boxes[inside])
    return best


def layout_segment(polygon, slope_deg, aspect_deg, is_flat, p):
    """Return dict with panel count, mounting tilt/azimuth and panel polygons (EPSG:5514)."""
    setback = p["edge_setback_m"]
    usable = polygon.buffer(-setback, join_style=2)
    if usable.is_empty or usable.area < 1.0:
        return {"count": 0, "panels": [], "tilt_deg": slope_deg, "azimuth_deg": aspect_deg,
                "usable_plan_area_m2": 0.0}
    pw, ph, gap = p["panel_width_m"], p["panel_height_m"], p["panel_gap_m"]
    origin = usable.centroid

    if is_flat:
        tilt = p["flat_roof_tilt_deg"]
        azimuth = 180.0
        depth = ph * math.cos(math.radians(tilt))
        pitch = depth + p["flat_roof_row_spacing_m"]
        n, boxes = _grid_count(usable, pw + gap, pitch, pw, depth)
        panels = list(boxes) if boxes is not None else []
        return {"count": n, "panels": panels, "tilt_deg": tilt, "azimuth_deg": azimuth,
                "usable_plan_area_m2": round(usable.area, 1)}

    # pitched roof – work in the roof plane
    rot = aspect_deg - 180.0
    cos_s = max(math.cos(math.radians(slope_deg)), 0.2)
    local = scale(rotate(usable, rot, origin=origin), xfact=1.0, yfact=1.0 / cos_s, origin=origin)
    best_n, best_boxes = 0, None
    for w, h in ((pw, ph), (ph, pw)):
        n, boxes = _grid_count(local, w + gap, h + gap, w, h)
        if n > best_n:
            best_n, best_boxes = n, boxes
    panels = []
    if best_boxes is not None:
        for b in best_boxes:
            panels.append(rotate(scale(b, xfact=1.0, yfact=cos_s, origin=origin), -rot, origin=origin))
    return {"count": best_n, "panels": panels, "tilt_deg": slope_deg, "azimuth_deg": aspect_deg,
            "usable_plan_area_m2": round(usable.area, 1)}

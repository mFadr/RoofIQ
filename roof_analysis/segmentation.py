"""Roof plane segmentation from the digital surface model (DMP OK).

Algorithm (classical computer vision on the elevation raster):
  1. Rasterise the RÚIAN footprint; erode it by ~1 m to remove façade/edge pixels.
  2. Smooth the DSM (Gaussian, σ = 1 px) and compute slope and aspect from gradients.
  3. Classify each pixel: flat (< FLAT_ROOF_MAX_SLOPE) or one of 8 aspect sectors.
  4. Remove noise with a majority (mode) filter and morphological opening (OpenCV).
  5. Connected components per class = candidate roof planes; tiny ones are merged into
     neighbours (nearest-label fill).
  6. A least-squares plane z = a·x + b·y + c is fitted to the raw DSM of each segment
     (with one outlier-rejection pass) -> slope, aspect, RMSE (planarity / reliability).
  7. Segments are polygonised and clipped to the footprint.
"""
import logging
import math

import numpy as np
from rasterio import features
from scipy import ndimage
from shapely.geometry import shape
from shapely.ops import unary_union

log = logging.getLogger("roofiq.segmentation")

try:  # OpenCV is optional – if its native libraries are missing, SciPy morphology is used
    import cv2
except ImportError as exc:  # pragma: no cover - depends on the runtime image
    cv2 = None
    log.warning("OpenCV not available (%s) – using SciPy morphology", exc)

_DISK3 = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], dtype=bool)


def _open(mask):
    """Morphological opening with a 3×3 elliptical (cross) kernel."""
    if cv2 is not None:
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        return cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, kernel).astype(bool)
    return ndimage.binary_opening(mask, structure=_DISK3)

SECTORS = ["S", "SV", "V", "JV", "J", "JZ", "Z", "SZ"]
SECTOR_NAMES = {
    "S": "sever", "SV": "severovýchod", "V": "východ", "JV": "jihovýchod",
    "J": "jih", "JZ": "jihozápad", "Z": "západ", "SZ": "severozápad", "FLAT": "plochá",
}


def aspect_to_sector(aspect_deg):
    return SECTORS[int(((aspect_deg + 22.5) % 360) // 45)]


def slope_aspect(dsm, res):
    """Slope (deg) and aspect (deg from north, clockwise, direction the plane faces)."""
    gy_rows, gx = np.gradient(dsm, res)
    gn = -gy_rows  # rows increase southwards
    slope = np.degrees(np.arctan(np.hypot(gx, gn)))
    aspect = (np.degrees(np.arctan2(-gx, -gn)) + 360.0) % 360.0
    return slope, aspect


def _fill_nan(a):
    if not np.isnan(a).any():
        return a
    mask = np.isnan(a)
    idx = ndimage.distance_transform_edt(mask, return_distances=False, return_indices=True)
    return a[tuple(idx)]


def _mode_filter(labels, valid, n_classes, size=5):
    """Majority filter over classes 1..n_classes restricted to the valid mask."""
    counts = np.zeros((n_classes + 1,) + labels.shape, dtype=np.float32)
    for c in range(1, n_classes + 1):
        counts[c] = ndimage.uniform_filter(((labels == c) & valid).astype(np.float32), size=size)
    out = counts.argmax(axis=0)
    out[~valid] = 0
    return out


def fit_plane(xs, ys, zs):
    """Least squares plane with one outlier rejection pass. Returns (a, b, c, rmse, n_used)."""
    A = np.column_stack([xs, ys, np.ones_like(xs)])
    coef, *_ = np.linalg.lstsq(A, zs, rcond=None)
    res = zs - A @ coef
    sd = res.std()
    if sd > 0 and xs.size > 20:
        keep = np.abs(res) < 2.5 * sd
        if keep.sum() >= 10:
            coef, *_ = np.linalg.lstsq(A[keep], zs[keep], rcond=None)
            res = zs[keep] - A[keep] @ coef
    rmse = float(np.sqrt(np.mean(res ** 2))) if res.size else 0.0
    return coef[0], coef[1], coef[2], rmse, int(res.size)


def segment_roof(dsm_raster, footprint, flat_max_slope=10.0, min_area_m2=4.0):
    """Segment roof planes inside the footprint.

    dsm_raster: geodata.clients.cuzk.Raster (EPSG:5514)
    footprint:  shapely polygon (EPSG:5514)
    Returns (segments, label_raster, diagnostics).
    """
    res = dsm_raster.resolution
    tr = dsm_raster.transform
    shape_ = dsm_raster.data.shape
    full_mask = features.rasterize([(footprint, 1)], out_shape=shape_, transform=tr, fill=0,
                                   all_touched=False).astype(bool)
    if full_mask.sum() < 8:
        raise ValueError("půdorys budovy je pro analýzu příliš malý")
    erode_px = 2 if full_mask.sum() > 400 else 1
    core = ndimage.binary_erosion(full_mask, iterations=erode_px)
    if core.sum() < 8:
        core = full_mask.copy()

    raw = dsm_raster.data
    nan_frac = float(np.isnan(raw[full_mask]).mean())
    dsm = ndimage.gaussian_filter(_fill_nan(raw), sigma=1.0)
    slope, aspect = slope_aspect(dsm, res)

    cls = np.zeros(shape_, dtype=np.int32)
    sector_idx = (((aspect + 22.5) % 360) // 45).astype(np.int32) + 2  # 2..9
    cls[core] = np.where(slope[core] < flat_max_slope, 1, sector_idx[core])
    cls[core & (slope > 72)] = 0  # walls / steep edges / noise
    valid = core & (cls > 0)
    cls = _mode_filter(cls, valid, 9, size=5)

    # Morphological opening per class to remove thin noise strands
    opened = np.zeros_like(cls)
    for c in range(1, 10):
        m = cls == c
        if m.any():
            opened[_open(m)] = c
    cls = opened

    # Connected components
    min_px = max(4, int(min_area_m2 / (res * res)))
    comp = np.zeros(shape_, dtype=np.int32)
    next_id = 1
    for c in range(1, 10):
        lab, n = ndimage.label(cls == c, structure=np.ones((3, 3)))
        for i in range(1, n + 1):
            m = lab == i
            if m.sum() >= min_px:
                comp[m] = next_id
                next_id += 1
    if next_id == 1:
        # Fall back to one segment covering the whole roof
        comp[core] = 1
        next_id = 2

    # Fill the full footprint with nearest segment labels (edges, small removed parts)
    idx = ndimage.distance_transform_edt(comp == 0, return_distances=False, return_indices=True)
    filled = comp[tuple(idx)]
    filled[~full_mask] = 0

    rows, cols = np.indices(shape_)
    xs_all = tr.c + (cols + 0.5) * tr.a
    ys_all = tr.f + (rows + 0.5) * tr.e

    segments = []
    for sid in range(1, next_id):
        fit_mask = (comp == sid) & ~np.isnan(raw)
        area_mask = filled == sid
        n_area = int(area_mask.sum())
        if n_area == 0 or fit_mask.sum() < 6:
            continue
        xs, ys, zs = xs_all[fit_mask], ys_all[fit_mask], raw[fit_mask]
        x0, y0 = xs.mean(), ys.mean()
        a, b, c, rmse, n_used = fit_plane(xs - x0, ys - y0, zs)
        p_slope = math.degrees(math.atan(math.hypot(a, b)))
        p_aspect = (math.degrees(math.atan2(-a, -b)) + 360) % 360
        flat = p_slope < flat_max_slope
        polys = [shape(g) for g, v in features.shapes(area_mask.astype(np.uint8), mask=area_mask, transform=tr)
                 if v == 1]
        poly = unary_union(polys).buffer(0).simplify(res * 0.7, preserve_topology=True).intersection(footprint)
        if poly.is_empty:
            continue
        plan_area = n_area * res * res
        segments.append({
            "plan_area_m2": plan_area,
            "slope_deg": p_slope,
            "aspect_deg": p_aspect,
            "is_flat": flat,
            "sector": "FLAT" if flat else aspect_to_sector(p_aspect),
            "true_area_m2": plan_area / max(math.cos(math.radians(p_slope)), 0.2),
            "height_mean_m": float(np.nanmean(raw[area_mask])) if np.isfinite(raw[area_mask]).any() else None,
            "height_max_m": float(np.nanmax(raw[area_mask])) if np.isfinite(raw[area_mask]).any() else None,
            "plane_rmse_m": rmse,
            "n_points": n_used,
            "polygon": poly,
            "mask": area_mask,
        })

    segments = _merge_similar(segments, footprint, res)
    segments.sort(key=lambda s: -s["plan_area_m2"])
    diagnostics = {
        "nodata_fraction": nan_frac,
        "footprint_pixels": int(full_mask.sum()),
        "erosion_px": erode_px,
        "resolution_m": res,
    }
    return segments, filled, diagnostics


def _angle_diff(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def _merge_similar(segments, footprint, res):
    """Merge touching segments describing the same plane (e.g. split by a chimney)."""
    merged = True
    while merged:
        merged = False
        for i in range(len(segments)):
            for j in range(i + 1, len(segments)):
                s1, s2 = segments[i], segments[j]
                if not s1["polygon"].buffer(res * 1.5).intersects(s2["polygon"]):
                    continue
                same = (s1["is_flat"] and s2["is_flat"]) or (
                    not s1["is_flat"] and not s2["is_flat"]
                    and _angle_diff(s1["aspect_deg"], s2["aspect_deg"]) < 20
                    and abs(s1["slope_deg"] - s2["slope_deg"]) < 8
                )
                if not same:
                    continue
                w1, w2 = s1["plan_area_m2"], s2["plan_area_m2"]
                big, small = (s1, s2) if w1 >= w2 else (s2, s1)
                big["polygon"] = unary_union([s1["polygon"], s2["polygon"]]).buffer(0)
                big["mask"] = s1["mask"] | s2["mask"]
                big["plan_area_m2"] = w1 + w2
                big["true_area_m2"] = s1["true_area_m2"] + s2["true_area_m2"]
                big["plane_rmse_m"] = (s1["plane_rmse_m"] * w1 + s2["plane_rmse_m"] * w2) / (w1 + w2)
                big["n_points"] = s1["n_points"] + s2["n_points"]
                hs = [s["height_mean_m"] for s in (s1, s2) if s["height_mean_m"] is not None]
                big["height_mean_m"] = float(np.mean(hs)) if hs else None
                segments.remove(small)
                merged = True
                break
            if merged:
                break
    return segments

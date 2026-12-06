"""Horizon (obstruction) analysis on the digital surface model.

For sample points on a roof segment we cast rays in 36 azimuth directions (10° step)
up to SHADING_RADIUS_M and record the maximum elevation angle of the surface (DMP OK),
which includes neighbouring buildings and vegetation. Each blocking obstacle is
attributed to 'budovy' if it lies inside a RÚIAN building footprint and to
'vegetace a jiné objekty' otherwise (above-terrain objects outside buildings are
mostly trees).

Limits: the DSM is a 2.5-D model (no overhangs), vegetation is captured as it was at
the time of image acquisition (season!), obstacles further than the radius are ignored.
"""
import numpy as np
from rasterio import features
from scipy import ndimage

N_AZ = 36
START_DIST_M = 1.0
EYE_HEIGHT_M = 0.25  # approx. panel height above the roof surface


def sample_points(mask, max_points=9, rng_seed=0):
    rows, cols = np.nonzero(mask)
    if rows.size == 0:
        return np.empty((0, 2), dtype=int)
    if rows.size <= max_points:
        return np.column_stack([rows, cols])
    # Prefer interior points: pick evenly across a sorted ordering + random jitter
    rng = np.random.default_rng(rng_seed)
    order = rng.permutation(rows.size)[: max_points * 6]
    pts = np.column_stack([rows[order], cols[order]])
    # Greedy farthest point sampling for good coverage
    chosen = [pts[0]]
    d = np.hypot(*(pts - pts[0]).T)
    for _ in range(max_points - 1):
        k = int(d.argmax())
        chosen.append(pts[k])
        d = np.minimum(d, np.hypot(*(pts - pts[k]).T))
    return np.array(chosen)


def building_mask(raster, footprints):
    if not footprints:
        return np.zeros(raster.data.shape, dtype=bool)
    return features.rasterize([(g, 1) for g in footprints], out_shape=raster.data.shape,
                              transform=raster.transform, fill=0).astype(bool)


def horizon_at(dsm, res, row, col, radius_m, bmask=None):
    """Return (horizon_deg[36], obstacle_type[36]) for one pixel.

    obstacle_type: 0 = none, 1 = building, 2 = vegetation/other.
    """
    h, w = dsm.shape
    z0 = dsm[row, col]
    if not np.isfinite(z0):
        return np.zeros(N_AZ), np.zeros(N_AZ, dtype=int)
    z0 = z0 + EYE_HEIGHT_M
    dists = np.arange(START_DIST_M, radius_m + res, res)
    az = np.radians(np.arange(N_AZ) * (360.0 / N_AZ))
    # rows go south, cols go east
    dr = -np.cos(az)[:, None] * dists[None, :] / res
    dc = np.sin(az)[:, None] * dists[None, :] / res
    rr = np.rint(row + dr).astype(int)
    cc = np.rint(col + dc).astype(int)
    inside = (rr >= 0) & (rr < h) & (cc >= 0) & (cc < w)
    rr_c, cc_c = np.clip(rr, 0, h - 1), np.clip(cc, 0, w - 1)
    z = dsm[rr_c, cc_c]
    z = np.where(inside & np.isfinite(z), z, -np.inf)
    ang = np.degrees(np.arctan2(z - z0, dists[None, :]))
    k = ang.argmax(axis=1)
    hz = np.clip(ang[np.arange(N_AZ), k], 0, 90)
    otype = np.zeros(N_AZ, dtype=int)
    blocking = hz > 1.0
    if bmask is not None:
        is_b = bmask[rr_c[np.arange(N_AZ), k], cc_c[np.arange(N_AZ), k]]
        otype[blocking & is_b] = 1
        otype[blocking & ~is_b] = 2
    else:
        otype[blocking] = 2
    return hz, otype


def segment_horizon(dsm_raster, seg_mask, own_footprint, neighbour_footprints, radius_m, max_points=9):
    """Average horizon profile of a segment and the share of obstacle types."""
    res = dsm_raster.resolution
    bmask = building_mask(dsm_raster, list(neighbour_footprints) + [own_footprint])
    # sample the interior of the segment – edge pixels pick up adjacent walls and ridges
    interior = ndimage.binary_erosion(seg_mask, iterations=2)
    if interior.sum() < 3:
        interior = seg_mask
    pts = sample_points(interior, max_points=max_points)
    profiles, types = [], []
    for r, c in pts:
        hz, ot = horizon_at(dsm_raster.data, res, int(r), int(c), radius_m, bmask)
        profiles.append(hz)
        types.append(ot)
    if not profiles:
        return None
    profiles = np.array(profiles)
    types = np.array(types)
    mean_profile = profiles.mean(axis=0)
    return {
        "horizon_deg": [round(float(v), 1) for v in mean_profile],
        "max_horizon_deg": round(float(profiles.max()), 1),
        "points": int(len(pts)),
        "obstacle_share": {
            "budovy": float((types == 1).mean()),
            "vegetace_a_jine": float((types == 2).mean()),
        },
    }

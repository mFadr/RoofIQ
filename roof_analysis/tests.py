"""Tests of the geometric analysis on synthetic elevation data (no network)."""
import math

import numpy as np
from django.test import SimpleTestCase
from rasterio.transform import from_bounds
from shapely.geometry import box

from geodata.clients.cuzk import Raster
from roof_analysis import shading
from roof_analysis.segmentation import aspect_to_sector, segment_roof, slope_aspect

RES = 0.5
X0, Y0 = -742000.0, -1045000.0  # somewhere in Prague (S-JTSK)


def make_raster(fn, size_m=80.0):
    n = int(size_m / RES)
    xs = X0 + (np.arange(n) + 0.5) * RES
    ys = Y0 + size_m - (np.arange(n) + 0.5) * RES
    X, Y = np.meshgrid(xs, ys)
    z = fn(X, Y)
    tr = from_bounds(X0, Y0, X0 + size_m, Y0 + size_m, n, n)
    return Raster(z.astype(float), tr, RES, (X0, Y0, X0 + size_m, Y0 + size_m), "synthetic")


def gable_roof(slope_deg=30.0, ridge_ew=True):
    """Building 20 × 12 m in the centre, gable roof with an E–W ridge (faces south and north)."""
    cx, cy = X0 + 40, Y0 + 40
    fp = box(cx - 10, cy - 6, cx + 10, cy + 6)
    t = math.tan(math.radians(slope_deg))

    def fn(X, Y):
        z = np.full(X.shape, 250.0)
        inside = (np.abs(X - cx) <= 10) & (np.abs(Y - cy) <= 6)
        d = np.abs(Y - cy) if ridge_ew else np.abs(X - cx)
        roof = 250.0 + 8.0 + (6.0 - d) * t
        z[inside] = roof[inside]
        return z

    return make_raster(fn), fp


class SlopeAspectTests(SimpleTestCase):
    def test_plane_facing_south(self):
        # z decreases towards south (rows increase) -> plane faces south (aspect 180)
        rows = np.arange(20)[:, None] * np.ones((1, 20))
        z = 100 - rows * RES * math.tan(math.radians(30))
        slope, aspect = slope_aspect(z, RES)
        self.assertAlmostEqual(float(slope[10, 10]), 30.0, places=1)
        self.assertAlmostEqual(float(aspect[10, 10]), 180.0, places=1)

    def test_plane_facing_east(self):
        cols = np.ones((20, 1)) * np.arange(20)[None, :]
        z = 100 - cols * RES * 0.5
        _, aspect = slope_aspect(z, RES)
        self.assertAlmostEqual(float(aspect[10, 10]), 90.0, places=1)

    def test_sectors(self):
        self.assertEqual(aspect_to_sector(0), "S")
        self.assertEqual(aspect_to_sector(180), "J")
        self.assertEqual(aspect_to_sector(225), "JZ")
        self.assertEqual(aspect_to_sector(350), "S")


class SegmentationTests(SimpleTestCase):
    def test_gable_roof_two_segments(self):
        raster, fp = gable_roof(30)
        segs, _, diag = segment_roof(raster, fp)
        self.assertEqual(len(segs), 2)
        sectors = sorted(s["sector"] for s in segs)
        self.assertEqual(sectors, ["J", "S"])
        for s in segs:
            self.assertAlmostEqual(s["slope_deg"], 30.0, delta=2.0)
            self.assertLess(s["plane_rmse_m"], 0.1)
        total = sum(s["plan_area_m2"] for s in segs)
        self.assertAlmostEqual(total, fp.area, delta=fp.area * 0.08)
        self.assertEqual(diag["nodata_fraction"], 0.0)

    def test_gable_roof_east_west(self):
        raster, fp = gable_roof(40, ridge_ew=False)
        segs, _, _ = segment_roof(raster, fp)
        self.assertEqual(sorted(s["sector"] for s in segs), ["V", "Z"])

    def test_flat_roof(self):
        cx, cy = X0 + 40, Y0 + 40
        fp = box(cx - 8, cy - 8, cx + 8, cy + 8)
        rng = np.random.default_rng(1)

        def fn(X, Y):
            z = np.full(X.shape, 250.0)
            inside = (np.abs(X - cx) <= 8) & (np.abs(Y - cy) <= 8)
            z[inside] = 262.0 + rng.normal(0, 0.03, inside.sum())
            return z

        segs, _, _ = segment_roof(make_raster(fn), fp)
        self.assertEqual(len(segs), 1)
        self.assertTrue(segs[0]["is_flat"])
        self.assertEqual(segs[0]["sector"], "FLAT")


class ShadingTests(SimpleTestCase):
    def test_tall_neighbour_to_the_south_creates_horizon(self):
        cx, cy = X0 + 40, Y0 + 40

        def fn(X, Y):
            z = np.full(X.shape, 250.0)
            z[(np.abs(X - cx) <= 5) & (np.abs(Y - cy) <= 5)] = 256.0                # our flat roof (6 m)
            z[(np.abs(X - cx) <= 15) & (Y < cy - 12) & (Y > cy - 20)] = 276.0       # 26 m tower 12 m south
            return z

        r = make_raster(fn)
        mask = np.zeros(r.data.shape, dtype=bool)
        row_c, col_c = int((Y0 + 80 - cy) / RES), int((cx - X0) / RES)
        mask[row_c - 6:row_c + 6, col_c - 6:col_c + 6] = True
        neighbour = box(cx - 15, cy - 20, cx + 15, cy - 12)
        res = shading.segment_horizon(r, mask, box(cx - 5, cy - 5, cx + 5, cy + 5), [neighbour], 60)
        hz = res["horizon_deg"]
        self.assertGreater(hz[18], 30)          # south (180°) blocked
        self.assertLess(hz[0], 1)               # north free
        self.assertGreater(res["obstacle_share"]["budovy"], 0)

import math

from django.test import SimpleTestCase
from shapely.geometry import box

from solar_analysis import irradiance, scoring
from solar_analysis.panels import layout_segment
from solar_analysis.pvgis import azimuth_to_pvgis_aspect
from solar_analysis.service import panel_params, validate_params

LAT, LON = 50.08, 14.44


class IrradianceTests(SimpleTestCase):
    def test_sun_at_solar_noon_is_south(self):
        # solar noon in Prague ≈ 11:02 UTC at the June solstice
        az, el = irradiance.sun_positions(50.0, 14.4, 172, 11.0)
        self.assertAlmostEqual(float(az), 180, delta=5)
        self.assertAlmostEqual(float(el), 63.4, delta=1.0)

    def test_relative_irradiation_ordering(self):
        rel = lambda t, a: irradiance.relative_irradiation(LAT, LON, t, a)  # noqa: E731
        self.assertAlmostEqual(rel(35, 180), 1.0, delta=0.02)
        self.assertGreater(rel(35, 180), rel(35, 90))
        self.assertAlmostEqual(rel(35, 90), rel(35, 270), delta=0.01)
        self.assertGreater(rel(35, 90), rel(35, 0))
        self.assertTrue(0.82 < rel(0, 180) < 0.92)   # horizontal plane in CZ ≈ 0.87
        self.assertTrue(0.5 < rel(35, 0) < 0.7)

    def test_annual_horizontal_irradiation_plausible_for_cz(self):
        ghi = irradiance.poa_monthly(LAT, LON, 0, 180).sum()
        self.assertTrue(1000 < ghi < 1250, ghi)       # CZ: ~1050–1200 kWh/m2

    def test_shading_loss(self):
        beam0, tot0 = irradiance.shading_loss(LAT, LON, 35, 180, [0] * 36)
        self.assertEqual(beam0, 0)
        self.assertAlmostEqual(tot0, 0, delta=1e-9)
        south_block = [0] * 12 + [40] * 12 + [0] * 12
        beam, tot = irradiance.shading_loss(LAT, LON, 35, 180, south_block)
        self.assertGreater(beam, 0.3)
        self.assertGreater(tot, 0.2)
        north_block = [40] * 6 + [0] * 24 + [40] * 6
        _, tot_n = irradiance.shading_loss(LAT, LON, 35, 180, north_block)
        self.assertLess(tot_n, tot)


class ScoringTests(SimpleTestCase):
    def test_bounds(self):
        best, _ = scoring.segment_score(1.0, 0.0, 100, 35, False)
        worst, _ = scoring.segment_score(0.5, 0.5, 0, 75, False)
        self.assertEqual(best, 100)
        self.assertLess(worst, 10)

    def test_unknown_shading_is_neutral(self):
        _, f = scoring.segment_score(1.0, None, 30, 35, False)
        self.assertEqual(f["shading"], 0.5)

    def test_roof_score_weighted(self):
        segs = [{"score": 90, "true_area_m2": 100}, {"score": 30, "true_area_m2": 100}]
        self.assertEqual(scoring.roof_score(segs), 60)


class PanelLayoutTests(SimpleTestCase):
    def setUp(self):
        self.p = panel_params()

    def test_pitched_roof_panel_count(self):
        # 10 m (along contour) × 5 m plan depth at 30° -> in-plane depth 5.77 m
        seg = box(0, 0, 10, 5)
        out = layout_segment(seg, 30, 180, False, self.p)
        usable_w = 10 - 2 * self.p["edge_setback_m"]
        usable_d = (5 - 2 * self.p["edge_setback_m"]) / math.cos(math.radians(30))
        w, h, g = self.p["panel_width_m"], self.p["panel_height_m"], self.p["panel_gap_m"]
        upper = max(int(usable_w // (w + g)) * int(usable_d // (h + g)) + 2,
                    int(usable_w // (h + g)) * int(usable_d // (w + g)) + 2)
        self.assertGreater(out["count"], 10)
        self.assertLessEqual(out["count"], upper)
        for pnl in out["panels"]:
            self.assertTrue(seg.buffer(0.01).contains(pnl))

    def test_flat_roof_rows(self):
        out = layout_segment(box(0, 0, 20, 20), 0, 0, True, self.p)
        self.assertEqual(out["azimuth_deg"], 180.0)
        self.assertEqual(out["tilt_deg"], self.p["flat_roof_tilt_deg"])
        self.assertGreater(out["count"], 50)

    def test_tiny_segment(self):
        self.assertEqual(layout_segment(box(0, 0, 1, 1), 30, 180, False, self.p)["count"], 0)


class ParamsTests(SimpleTestCase):
    def test_pvgis_aspect(self):
        self.assertEqual(azimuth_to_pvgis_aspect(180), 0)
        self.assertEqual(azimuth_to_pvgis_aspect(90), -90)
        self.assertEqual(azimuth_to_pvgis_aspect(270), 90)
        self.assertEqual(azimuth_to_pvgis_aspect(0), 180)

    def test_validation(self):
        p = panel_params({"panel_power_wp": 5000})
        self.assertIn("panel_power_wp", validate_params(p))
        self.assertEqual(validate_params(panel_params()), {})

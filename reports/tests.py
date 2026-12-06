"""Integration tests of the web app in offline mode (external services disabled -> demo results)."""
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.conf import settings

from ai_assistant import rules
from reports.models import Analysis

OFFLINE = {**settings.ROOFIQ, "OFFLINE": True}

POLYGON = {"type": "Polygon", "coordinates": [[
    [14.4396, 50.0752], [14.4399, 50.0752], [14.4399, 50.0754], [14.4396, 50.0754], [14.4396, 50.0752]]]}


TEST_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "roofiq-tests"}}


# Isolated cache: offline mode serves previously cached real data, tests must start empty
@override_settings(ROOFIQ=OFFLINE, AI_PROVIDER="none", CACHES=TEST_CACHE)
class OfflineFlowTests(TestCase):
    def analyze(self, client=None):
        c = client or self.client
        r = c.post("/api/analyze/", {"polygon": POLYGON}, content_type="application/json")
        self.assertEqual(r.status_code, 201, r.content)
        return r.json()

    def test_dashboard_and_static_pages(self):
        for url in ("/", "/zdroje-dat/", "/ucet/prihlaseni/", "/ucet/registrace/"):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_external_service_unavailable_returns_503(self):
        r = self.client.get("/api/building/", {"lat": 50.0751, "lon": 14.438})
        self.assertEqual(r.status_code, 503)
        r = self.client.get("/api/geocode/", {"q": "Brno"})
        self.assertEqual(r.status_code, 503)

    def test_input_validation(self):
        self.assertEqual(self.client.get("/api/building/", {"lat": "x", "lon": 14}).status_code, 400)
        self.assertEqual(self.client.get("/api/building/", {"lat": 40.0, "lon": 14}).status_code, 400)
        r = self.client.post("/api/analyze/", {}, content_type="application/json")
        self.assertEqual(r.status_code, 400)
        outside = {"type": "Polygon", "coordinates": [[[2.0, 48.0], [2.001, 48.0], [2.001, 48.001], [2.0, 48.0]]]}
        r = self.client.post("/api/analyze/", {"polygon": outside}, content_type="application/json")
        self.assertEqual(r.status_code, 404)

    def test_manual_area_demo_analysis(self):
        data = self.analyze()
        a = Analysis.objects.get(public_id=data["id"])
        self.assertTrue(a.is_demo)
        self.assertTrue(a.result["demo"])
        self.assertEqual(a.result["summary"]["production_source"], "DEMO")
        self.assertGreater(a.result["summary"]["panel_count"], 0)
        page = self.client.get(data["url"])
        self.assertContains(page, "DEMONSTRAČNÍ")
        self.assertTrue(any("DEMONSTRAČNÍ" in w for w in a.result["warnings"]))

    def test_access_control_and_delete(self):
        data = self.analyze()
        other = self.client_class()
        self.assertEqual(other.get(data["url"]).status_code, 404)
        self.assertEqual(other.post(f"/api/analysis/{data['id']}/ask/", {"question": "x"},
                                    content_type="application/json").status_code, 404)
        r = self.client.post(f"/analyza/{data['id']}/smazat/")
        self.assertEqual(r.status_code, 302)
        self.assertFalse(Analysis.objects.filter(public_id=data["id"]).exists())

    def test_recompute_and_validation(self):
        data = self.analyze()
        url = f"/api/analysis/{data['id']}/recompute/"
        r = self.client.post(url, {"params": {"panel_power_wp": 500}}, content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["params"]["panel_power_wp"], 500)
        r = self.client.post(url, {"params": {"panel_power_wp": 5}}, content_type="application/json")
        self.assertEqual(r.status_code, 400)

    def test_assistant_rules_and_pdf(self):
        data = self.analyze()
        r = self.client.post(f"/api/analysis/{data['id']}/ask/", {"question": "Kolik panelů se vejde?"},
                             content_type="application/json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["mode"], "rules")
        self.assertIn("panelů", r.json()["answer"])
        pdf = self.client.get(f"/analyza/{data['id']}/pdf/")
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))

    def test_signup_claims_session_analyses_and_history(self):
        data = self.analyze()
        r = self.client.post("/ucet/registrace/", {"username": "tester", "email": "",
                                                   "password1": "Sl0zite-Heslo-77", "password2": "Sl0zite-Heslo-77"})
        self.assertEqual(r.status_code, 302)
        user = User.objects.get(username="tester")
        self.assertEqual(Analysis.objects.get(public_id=data["id"]).user, user)
        hist = self.client.get("/historie/")
        self.assertContains(hist, "/analyza/" + data["id"])


class RuleAnswerTests(TestCase):
    RESULT = {
        "summary": {"panel_count": 10, "installed_kwp": 4.3, "annual_kwh": 4100, "daily_avg_kwh": 11.2,
                    "monthly_kwh": [100, 200, 300, 400, 500, 600, 600, 500, 400, 300, 150, 50],
                    "specific_yield_kwh_kwp": 953, "production_is_demo": False, "production_note": ""},
        "params": {"panel_width_m": 1.1, "panel_height_m": 1.7, "panel_power_wp": 430, "edge_setback_m": 0.4,
                   "panel_gap_m": 0.02, "flat_roof_tilt_deg": 15},
        "roof": {"shading_radius_m": 60},
        "explanation": {"headline": "H", "negatives": ["N1"], "missing": ["M1"]},
        "segments": [
            {"id": 1, "name": "Segment 1", "sector": "J", "orientation_name": "jih", "is_flat": False, "slope_deg": 35,
             "true_area_m2": 40, "score": 90, "selected": True, "panel_count": 10, "relative_irradiation": 1.0,
             "shading": None},
            {"id": 2, "name": "Segment 2", "sector": "S", "orientation_name": "sever", "is_flat": False, "slope_deg": 35,
             "true_area_m2": 40, "score": 30, "selected": False, "panel_count": 0, "relative_irradiation": 0.6,
             "shading": None},
        ],
    }

    def test_answers_use_data(self):
        self.assertIn("Segment 1", rules.answer(self.RESULT, "Která část střechy je nejvhodnější?"))
        self.assertIn("Segment 2", rules.answer(self.RESULT, "Proč je severní strana horší?"))
        self.assertIn("10 panelů", rules.answer(self.RESULT, "Kolik panelů se vejde?"))
        self.assertIn("N1", rules.answer(self.RESULT, "Jaké faktory snižují potenciál?"))
        self.assertIn("M1", rules.answer(self.RESULT, "Jaké další informace potřebujeme?"))
        self.assertIn("4 100", rules.answer(self.RESULT, "Kolik kWh vyrobí?").replace("\xa0", " "))

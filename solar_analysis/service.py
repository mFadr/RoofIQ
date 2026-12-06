"""Solar potential evaluation of analysed roof segments."""
import logging
import math
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from django.conf import settings

from geodata import crs
from geodata.clients.http import ExternalServiceError
from solar_analysis import irradiance, pvgis, scoring
from solar_analysis.explain import build_explanation
from solar_analysis.panels import layout_segment

log = logging.getLogger("roofiq.solar")

DEMO_TEMPERATURE_FACTOR = 0.93


def panel_params(overrides=None):
    p = dict(settings.ROOFIQ["PANEL_DEFAULTS"])
    if overrides:
        for k, v in overrides.items():
            if k in p and v not in (None, ""):
                p[k] = float(v)
    return p


def validate_params(p):
    limits = {
        "panel_width_m": (0.5, 2.5), "panel_height_m": (0.5, 3.0), "panel_power_wp": (100, 900),
        "panel_gap_m": (0, 0.5), "edge_setback_m": (0, 3), "system_loss_pct": (0, 50),
        "flat_roof_tilt_deg": (0, 45), "flat_roof_row_spacing_m": (0, 5), "min_segment_score": (0, 100),
    }
    errors = {}
    for k, (lo, hi) in limits.items():
        if not (lo <= p[k] <= hi):
            errors[k] = f"hodnota musí být v rozsahu {lo}–{hi}"
    return errors


def evaluate(roof, lat, lon, params=None):
    """Add solar evaluation to the roof analysis dict (in place) and return it.

    roof['segments'] must still contain the internal 'polygon' key (EPSG:5514).
    """
    p = panel_params(params)
    segs = roof["segments"]
    panel_area = p["panel_width_m"] * p["panel_height_m"]
    # allow re-evaluation of an already evaluated result (new panel parameters)
    roof["data_sources"] = [d for d in roof.get("data_sources", []) if not d["name"].startswith("PVGIS")]
    for s in segs:
        s.pop("production", None)

    for s in segs:
        layout = layout_segment(s["polygon"], s["slope_deg"], s["aspect_deg"], s["is_flat"], p)
        tilt, az = layout["tilt_deg"], layout["azimuth_deg"]
        rel = irradiance.relative_irradiation(lat, lon, tilt, az)
        horizon = (s.get("shading") or {}).get("horizon_deg")
        beam_loss = total_loss = None
        if horizon:
            beam_loss, total_loss = irradiance.shading_loss(lat, lon, tilt, az, horizon)
            s["shading"]["beam_loss_pct"] = round(beam_loss * 100, 1)
            s["shading"]["total_loss_pct"] = round(total_loss * 100, 1)
        usable_area = layout["count"] * panel_area
        score, factors = scoring.segment_score(rel, total_loss, usable_area, s["slope_deg"], s["is_flat"])
        s.update({
            "relative_irradiation": round(rel, 3),
            "score": score,
            "score_label": scoring.score_label(score),
            "score_factors": factors,
            "mount_tilt_deg": round(tilt, 1),
            "mount_azimuth_deg": round(az, 1),
            "usable_plan_area_m2": layout["usable_plan_area_m2"],
            "max_panel_count": layout["count"],
            "_panels": layout["panels"],
        })

    # Only segments above the threshold get panels
    threshold = p["min_segment_score"]
    for s in segs:
        selected = s["score"] >= threshold and s["max_panel_count"] > 0 and s["relative_irradiation"] >= 0.7
        s["selected"] = bool(selected)
        s["panel_count"] = s["max_panel_count"] if selected else 0
        s["usable_area_m2"] = round(s["panel_count"] * panel_area, 1)
        s["kwp"] = round(s["panel_count"] * p["panel_power_wp"] / 1000.0, 2)
        s["panels_geojson"] = [crs.sjtsk_to_geojson(b, 7) for b in s["_panels"]] if selected else []

    production = _production(segs, lat, lon, p)
    for s in segs:
        s.pop("_panels", None)
        s.pop("polygon", None)

    total_kwp = round(sum(s["kwp"] for s in segs), 2)
    roof_score = scoring.roof_score(segs)
    roof["params"] = p
    roof["summary"] = {
        "roof_score": roof_score,
        "roof_score_label": scoring.score_label(roof_score),
        "total_area_m2": roof["roof"]["true_area_m2"],
        "usable_area_m2": round(sum(s["usable_area_m2"] for s in segs), 1),
        "suitable_segments": sum(1 for s in segs if s["selected"]),
        "panel_count": sum(s["panel_count"] for s in segs),
        "installed_kwp": total_kwp,
        "annual_kwh": production["annual_kwh"],
        "monthly_kwh": production["monthly_kwh"],
        "daily_avg_kwh": round(production["annual_kwh"] / 365.0, 1) if production["annual_kwh"] else 0,
        "specific_yield_kwh_kwp": round(production["annual_kwh"] / total_kwp) if total_kwp else None,
        "production_source": production["source"],
        "production_is_demo": production["source"] != "PVGIS",
        "production_note": production["note"],
    }
    roof["data_sources"].append({
        "name": "PVGIS (EK, JRC)",
        "status": "ok" if production["source"] == "PVGIS" else ("not_needed" if not total_kwp else "unavailable"),
        "detail": production["note"],
    })
    roof["explanation"] = build_explanation(roof)
    return roof


def _production(segs, lat, lon, p):
    selected = [s for s in segs if s["selected"] and s["kwp"] > 0]
    empty = {"annual_kwh": 0, "monthly_kwh": [0.0] * 12, "source": "none",
             "note": "Žádný segment nesplnil kritéria pro umístění panelů."}
    if not selected:
        return empty

    def run(s):
        horizon = (s.get("shading") or {}).get("horizon_deg")
        return pvgis.pv_calc(s["centroid"][1], s["centroid"][0], s["kwp"], s["mount_tilt_deg"],
                             s["mount_azimuth_deg"], p["system_loss_pct"], horizon)

    results, failed = {}, None
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {s["id"]: ex.submit(run, s) for s in selected}
        for sid, f in futs.items():
            try:
                results[sid] = f.result()
            except (ExternalServiceError, ValueError) as exc:
                failed = str(exc)
                break

    if failed is None:
        monthly = np.zeros(12)
        for s in selected:
            r = results[s["id"]]
            s["production"] = r
            monthly += np.array(r["monthly_kwh"])
        any_r = next(iter(results.values()))
        note = ("PVGIS PVcalc, databáze záření {db}{yrs}, systémové ztráty {loss} %, horizont z DMP OK."
                .format(db=any_r.get("radiation_db") or "?", yrs=f" ({any_r['years']})" if any_r.get("years") else "",
                        loss=p["system_loss_pct"]))
        return {"annual_kwh": round(float(monthly.sum())), "monthly_kwh": [round(float(v), 1) for v in monthly],
                "source": "PVGIS", "note": note}

    # DEMO fallback – simplified RoofIQ model, clearly marked
    log.warning("PVGIS unavailable (%s) – using demo production model", failed)
    monthly = np.zeros(12)
    # system losses from the parameters × ~7 % temperature/low-irradiance losses
    pr = (1 - p["system_loss_pct"] / 100.0) * DEMO_TEMPERATURE_FACTOR
    for s in selected:
        horizon = (s.get("shading") or {}).get("horizon_deg")
        poa = irradiance.poa_monthly(lat, lon, s["mount_tilt_deg"], s["mount_azimuth_deg"], horizon)
        m = poa * s["kwp"] * pr
        s["production"] = {"annual_kwh": round(float(m.sum())), "monthly_kwh": [round(float(v), 1) for v in m],
                           "source": "DEMO"}
        monthly += m
    return {
        "annual_kwh": round(float(monthly.sum())),
        "monthly_kwh": [round(float(v), 1) for v in monthly],
        "source": "DEMO",
        "note": f"DEMONSTRAČNÍ výpočet – PVGIS nedostupné ({failed}). Použit zjednodušený model "
                "RoofIQ (poloha Slunce + empirické klimatické koeficienty), nejde o naměřená data.",
    }

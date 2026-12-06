"""PVGIS (EU JRC) client – PVcalc endpoint for grid-connected fixed PV systems.

Docs: https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en
PVGIS aspect convention: 0 = south, -90 = east, 90 = west.
"""
import logging

from django.conf import settings

from geodata.clients.http import ExternalServiceError, get_json

log = logging.getLogger("roofiq.pvgis")


def azimuth_to_pvgis_aspect(azimuth_deg):
    a = azimuth_deg - 180.0
    if a > 180:
        a -= 360
    if a <= -180:
        a += 360
    return round(a, 1)


def pv_calc(lat, lon, peak_kwp, tilt_deg, azimuth_deg, loss_pct=14.0, horizon_deg=None):
    if not settings.ROOFIQ["PVGIS_ENABLED"]:
        raise ExternalServiceError("PVGIS", "integrace je vypnuta (PVGIS_ENABLED=0)")
    if peak_kwp <= 0:
        raise ValueError("peak power must be positive")
    params = {
        "lat": round(lat, 5),
        "lon": round(lon, 5),
        "peakpower": round(peak_kwp, 3),
        "loss": round(loss_pct, 1),
        "angle": round(max(0.0, min(90.0, tilt_deg)), 1),
        "aspect": azimuth_to_pvgis_aspect(azimuth_deg),
        "outputformat": "json",
    }
    if horizon_deg:
        params["usehorizon"] = 1
        params["userhorizon"] = ",".join(f"{max(0.0, min(89.0, h)):.1f}" for h in horizon_deg)
    data = get_json("PVGIS", settings.ROOFIQ["PVGIS_URL"], params, cache_seconds=60 * 60 * 24 * 30, timeout=40)
    try:
        out = data["outputs"]
        totals = out["totals"]["fixed"]
        monthly = [round(float(m["E_m"]), 1) for m in out["monthly"]["fixed"]]
        meteo = data.get("inputs", {}).get("meteo_data", {})
    except (KeyError, TypeError) as exc:
        raise ExternalServiceError("PVGIS", "neočekávaný formát odpovědi") from exc
    return {
        "annual_kwh": round(float(totals["E_y"]), 0),
        "monthly_kwh": monthly,
        "daily_avg_kwh": round(float(totals["E_d"]), 2),
        "poa_irradiation_kwh_m2": round(float(totals.get("H(i)_y", 0)), 0),
        "total_loss_pct": float(totals.get("l_total", 0)),
        "year_to_year_sd_kwh": float(totals.get("SD_y", 0)),
        "radiation_db": meteo.get("radiation_db"),
        "years": f"{meteo.get('year_min')}–{meteo.get('year_max')}" if meteo.get("year_min") else None,
        "source": "PVGIS",
    }

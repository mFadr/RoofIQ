"""Orchestration of a complete analysis: roof analysis -> solar evaluation -> stored Analysis."""
import logging
import time

from django.utils import timezone

from geodata import crs
from reports.models import Analysis
from roof_analysis.pipeline import analyze_roof
from solar_analysis.service import evaluate

log = logging.getLogger("roofiq.reports")

SESSION_KEY = "roofiq_analyses"


def remember_in_session(request, analysis):
    ids = request.session.get(SESSION_KEY, [])
    pid = str(analysis.public_id)
    if pid not in ids:
        ids = (ids + [pid])[-50:]
        request.session[SESSION_KEY] = ids


def visible_to(request, analysis):
    if analysis.user_id:
        return request.user.is_authenticated and request.user.pk == analysis.user_id
    return str(analysis.public_id) in request.session.get(SESSION_KEY, [])


def run_analysis(request, building, footprint_sjtsk, params=None):
    t0 = time.monotonic()
    lon, lat = building.centroid_lon, building.centroid_lat
    result = analyze_roof(footprint_sjtsk, lon, lat)
    result = evaluate(result, lat, lon, params)
    result["building"] = {
        "id": building.pk,
        "address": building.address,
        "source": building.get_source_display(),
        "ruian_code": building.ruian_code,
        "attributes": building.attributes,
        "parcel": building.parcel,
        "footprint": building.footprint_geojson,
        "lat": lat,
        "lon": lon,
    }
    result["generated_at"] = timezone.now().isoformat()
    result["duration_s"] = round(time.monotonic() - t0, 1)

    a = Analysis(building=building)
    if request.user.is_authenticated:
        a.user = request.user
    a.update_from_result(result)
    a.save()
    if not a.user_id:
        remember_in_session(request, a)
    log.info("analysis %s done in %.1fs (score %s)", a.public_id, result["duration_s"], a.roof_score)
    return a


def recompute(analysis, params):
    """Re-run the solar evaluation with new panel parameters (roof geometry is reused)."""
    from shapely.geometry import shape

    result = analysis.result
    for s in result["segments"]:
        s["polygon"] = crs.geom_to_sjtsk(shape(s["geometry"]))
    b = result["building"]
    result = evaluate(result, b["lat"], b["lon"], params)
    result["generated_at"] = timezone.now().isoformat()
    analysis.update_from_result(result)
    analysis.save()
    return analysis


def claim_session_analyses(request, user):
    ids = request.session.get(SESSION_KEY, [])
    if ids:
        Analysis.objects.filter(public_id__in=ids, user__isnull=True).update(user=user)

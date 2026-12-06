"""Address / place search.

ČÚZK does not offer a public free-text geocoding REST endpoint on ags.cuzk.gov.cz
(RÚIAN MapServer supports only attribute/spatial queries), so free-text search uses
OpenStreetMap Nominatim (data © OpenStreetMap contributors, ODbL). The found
coordinates are then matched against RÚIAN (official address points and buildings).

Nominatim usage policy: max. 1 request/s, identifying User-Agent, results cached.
"""
import logging
import threading
import time

from django.conf import settings
from django.core.cache import cache

from geodata.clients.http import _cache_key, get_json
from geodata.crs import in_czechia

log = logging.getLogger("roofiq.geocoder")
_lock = threading.Lock()
_last_call = [0.0]


def _throttle():
    with _lock:
        wait = 1.05 - (time.monotonic() - _last_call[0])
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.monotonic()


def search(query, limit=6):
    query = (query or "").strip()
    if len(query) < 2:
        return []
    params = {
        "q": query,
        "format": "jsonv2",
        "countrycodes": "cz",
        "limit": limit,
        "addressdetails": 1,
        "accept-language": "cs",
    }
    if cache.get(_cache_key("json", settings.ROOFIQ["GEOCODER_URL"], params)) is None:
        _throttle()
    data = get_json("Geokódování (Nominatim)", settings.ROOFIQ["GEOCODER_URL"], params,
                    cache_seconds=60 * 60 * 24 * 7)
    results = []
    for item in data or []:
        try:
            lat, lon = float(item["lat"]), float(item["lon"])
        except (KeyError, ValueError):
            continue
        if not in_czechia(lon, lat):
            continue
        bbox = item.get("boundingbox")
        results.append({
            "label": item.get("display_name", ""),
            "lat": lat,
            "lon": lon,
            "type": item.get("addresstype") or item.get("type"),
            "category": item.get("category"),
            "is_building": item.get("addresstype") in {"building", "house"} or item.get("category") == "building"
            or bool((item.get("address") or {}).get("house_number")),
            "bbox": [float(b) for b in bbox] if bbox else None,  # [south, north, west, east]
        })
    return results

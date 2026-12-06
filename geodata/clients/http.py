"""Shared HTTP layer for external services: retries, timeouts, caching and offline mode."""
import hashlib
import json
import logging

import requests
from django.conf import settings
from django.core.cache import cache
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger("roofiq.http")


class ExternalServiceError(Exception):
    """An external service is unavailable or returned an invalid response."""

    def __init__(self, service, message):
        self.service = service
        super().__init__(f"{service}: {message}")


class OfflineModeError(ExternalServiceError):
    pass


_session = None


def get_session():
    global _session
    if _session is None:
        s = requests.Session()
        retry = Retry(total=2, backoff_factor=0.6, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=("GET", "POST"))
        s.mount("https://", HTTPAdapter(max_retries=retry, pool_maxsize=16))
        s.mount("http://", HTTPAdapter(max_retries=retry, pool_maxsize=16))
        s.headers["User-Agent"] = settings.ROOFIQ["GEOCODER_USER_AGENT"]
        _session = s
    return _session


def _cache_key(prefix, url, params):
    raw = url + "?" + json.dumps(params or {}, sort_keys=True, default=str)
    return f"roofiq:{prefix}:" + hashlib.sha256(raw.encode()).hexdigest()


def _check_online(service):
    if settings.ROOFIQ["OFFLINE"]:
        raise OfflineModeError(service, "aplikace běží v režimu ROOFIQ_OFFLINE")


def get_json(service, url, params=None, cache_seconds=None, headers=None, timeout=None):
    """GET a JSON response; optionally cached. Raises ExternalServiceError."""
    key = _cache_key("json", url, params)
    if cache_seconds:
        hit = cache.get(key)
        if hit is not None:
            return hit
    _check_online(service)
    try:
        r = get_session().get(url, params=params, headers=headers,
                              timeout=timeout or settings.ROOFIQ["HTTP_TIMEOUT"])
        r.raise_for_status()
        data = r.json()
    except requests.RequestException as exc:
        log.warning("%s request failed: %s", service, exc)
        raise ExternalServiceError(service, f"služba neodpověděla ({exc.__class__.__name__})") from exc
    except ValueError as exc:
        raise ExternalServiceError(service, "neplatná odpověď (není JSON)") from exc
    if isinstance(data, dict) and "error" in data and isinstance(data["error"], dict):
        msg = data["error"].get("message", "chyba služby")
        raise ExternalServiceError(service, msg)
    if cache_seconds:
        cache.set(key, data, cache_seconds)
    return data


def get_bytes(service, url, params=None, cache_seconds=None, timeout=None):
    key = _cache_key("bytes", url, params)
    if cache_seconds:
        hit = cache.get(key)
        if hit is not None:
            return hit
    _check_online(service)
    try:
        r = get_session().get(url, params=params, timeout=timeout or settings.ROOFIQ["HTTP_TIMEOUT"] * 2)
        r.raise_for_status()
    except requests.RequestException as exc:
        log.warning("%s download failed: %s", service, exc)
        raise ExternalServiceError(service, f"stažení dat selhalo ({exc.__class__.__name__})") from exc
    ctype = r.headers.get("Content-Type", "")
    if "json" in ctype or "html" in ctype:
        raise ExternalServiceError(service, f"služba vrátila chybu místo dat: {r.text[:200]}")
    if cache_seconds:
        cache.set(key, r.content, cache_seconds)
    return r.content

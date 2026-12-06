"""Transparent, simplified solar geometry and plane-of-array irradiation model.

Used for:
  * the relative irradiation factor of a roof plane (orientation + tilt) in the RoofIQ Score,
  * the shading-loss estimate from a horizon profile,
  * the clearly labelled DEMO production estimate when PVGIS is unavailable.

It is NOT a substitute for PVGIS (which uses satellite climate data). Annual sums are
computed for a representative day of each month, every 15 minutes, using:
  * sun position: NOAA general solar position equations,
  * clear-sky beam: Meinel model with Kasten–Young air mass,
  * an empirical split for a Central European climate: only part of the clear-sky beam
    reaches the ground on average (cloudiness), the rest is treated as isotropic diffuse.
"""
from functools import lru_cache

import numpy as np

MONTH_DAYS = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
REP_DOY = np.array([17, 47, 75, 105, 135, 162, 198, 228, 258, 288, 318, 344])  # Klein's representative days

# Empirical climate factors for Czechia (approximation, see module docstring)
BEAM_FACTOR = 0.42      # average fraction of the clear-sky beam that is not blocked by clouds
DIFFUSE_FACTOR = 0.36   # diffuse horizontal as a fraction of clear-sky global horizontal
ALBEDO = 0.2


def sun_positions(lat, lon, doy, hours_utc):
    """Vectorised NOAA solar position. Returns (azimuth_deg_from_north_cw, elevation_deg)."""
    doy = np.asarray(doy, dtype=float)
    h = np.asarray(hours_utc, dtype=float)
    g = 2 * np.pi / 365.0 * (doy - 1 + (h - 12) / 24.0)
    eqt = 229.18 * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g)
                    - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))
    decl = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g)
            + 0.000907 * np.sin(2 * g) - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    tst = h * 60.0 + eqt + 4.0 * lon
    ha = np.radians(tst / 4.0 - 180.0)
    phi = np.radians(lat)
    cos_z = np.sin(phi) * np.sin(decl) + np.cos(phi) * np.cos(decl) * np.cos(ha)
    cos_z = np.clip(cos_z, -1, 1)
    elev = 90.0 - np.degrees(np.arccos(cos_z))
    az = np.degrees(np.arctan2(np.sin(ha), np.cos(ha) * np.sin(phi) - np.tan(decl) * np.cos(phi))) + 180.0
    return az % 360.0, elev


@lru_cache(maxsize=64)
def _sun_sample(lat_r, lon_r):
    """Sun positions + clear-sky irradiance for representative days (cached by rounded location)."""
    hours = np.arange(0, 24, 0.25)
    doy = np.repeat(REP_DOY, hours.size)
    hh = np.tile(hours, REP_DOY.size)
    month = np.repeat(np.arange(12), hours.size)
    az, el = sun_positions(lat_r, lon_r, doy, hh)
    up = el > 0.5
    az, el, month = az[up], el[up], month[up]
    zen = 90.0 - el
    am = 1.0 / (np.cos(np.radians(zen)) + 0.50572 * (96.07995 - zen) ** -1.6364)
    dni_clear = 1353.0 * 0.7 ** (am ** 0.678)
    ghi_clear = 1.1 * dni_clear * np.cos(np.radians(zen))
    # each sample represents 0.25 h of every day in that month -> Wh/m2 per month
    weight = 0.25 * MONTH_DAYS[month]
    return {
        "az": az, "el": el, "month": month, "weight": weight,
        "dni": BEAM_FACTOR * dni_clear, "dhi": DIFFUSE_FACTOR * ghi_clear,
        "ghi": BEAM_FACTOR * dni_clear * np.cos(np.radians(zen)) + DIFFUSE_FACTOR * ghi_clear,
    }


def sun_sample(lat, lon):
    return _sun_sample(round(lat, 1), round(lon, 1))


def horizon_blocked(sample, horizon_deg):
    """Boolean array: is the sun below the horizon profile (36 values, N=0, clockwise, 10° step)?"""
    if horizon_deg is None:
        return np.zeros(sample["az"].shape, dtype=bool)
    hz = np.asarray(horizon_deg, dtype=float)
    n = hz.size
    pos = sample["az"] / (360.0 / n)
    i0 = np.floor(pos).astype(int) % n
    i1 = (i0 + 1) % n
    f = pos - np.floor(pos)
    h = hz[i0] * (1 - f) + hz[i1] * f
    return sample["el"] < h


def poa_monthly(lat, lon, tilt_deg, azimuth_deg, horizon_deg=None):
    """Monthly plane-of-array irradiation (kWh/m2) – 12 values."""
    s = sun_sample(lat, lon)
    b, a = np.radians(tilt_deg), np.radians(azimuth_deg)
    el, az = np.radians(s["el"]), np.radians(s["az"])
    cos_inc = np.sin(el) * np.cos(b) + np.cos(el) * np.sin(b) * np.cos(az - a)
    beam = s["dni"] * np.clip(cos_inc, 0, None)
    if horizon_deg is not None:
        beam = np.where(horizon_blocked(s, horizon_deg), 0.0, beam)
        svf = sky_view_factor(horizon_deg)
    else:
        svf = 1.0
    diffuse = s["dhi"] * (1 + np.cos(b)) / 2 * svf
    reflected = s["ghi"] * ALBEDO * (1 - np.cos(b)) / 2
    total = (beam + diffuse + reflected) * s["weight"] / 1000.0
    return np.bincount(s["month"], weights=total, minlength=12)


def sky_view_factor(horizon_deg):
    hz = np.radians(np.clip(np.asarray(horizon_deg, dtype=float), 0, 90))
    return float(np.mean(np.cos(hz) ** 2))


@lru_cache(maxsize=64)
def _optimum(lat_r, lon_r):
    best = 0.0
    for tilt in range(20, 51, 2):
        best = max(best, poa_monthly(lat_r, lon_r, tilt, 180.0).sum())
    return best


def relative_irradiation(lat, lon, tilt_deg, azimuth_deg):
    """Annual irradiation of the plane relative to the optimal south-facing plane (0–1)."""
    opt = _optimum(round(lat, 1), round(lon, 1))
    return float(poa_monthly(lat, lon, tilt_deg, azimuth_deg).sum() / opt)


def shading_loss(lat, lon, tilt_deg, azimuth_deg, horizon_deg):
    """Return (beam_loss, total_loss) as fractions 0–1 caused by the horizon profile."""
    s = sun_sample(lat, lon)
    b, a = np.radians(tilt_deg), np.radians(azimuth_deg)
    el, az = np.radians(s["el"]), np.radians(s["az"])
    cos_inc = np.clip(np.sin(el) * np.cos(b) + np.cos(el) * np.sin(b) * np.cos(az - a), 0, None)
    beam = s["dni"] * cos_inc * s["weight"]
    blocked = horizon_blocked(s, horizon_deg)
    beam_total = beam.sum()
    beam_lost = beam[blocked].sum()
    free = poa_monthly(lat, lon, tilt_deg, azimuth_deg).sum()
    shaded = poa_monthly(lat, lon, tilt_deg, azimuth_deg, horizon_deg).sum()
    beam_loss = float(beam_lost / beam_total) if beam_total > 0 else 0.0
    total_loss = float(1 - shaded / free) if free > 0 else 0.0
    return beam_loss, max(0.0, total_loss)

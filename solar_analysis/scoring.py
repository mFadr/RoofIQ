"""RoofIQ Score – transparent suitability index 0–100.

Segment score = 100 · Σ wᵢ · fᵢ, weights in settings.ROOFIQ['SCORE_WEIGHTS']:
  irradiation – relative annual irradiation of the panel plane vs. optimal south 35°,
                mapped linearly from 0.55 (→0) to 1.0 (→1),
  shading     – 1 − total shading loss / 40 % (unknown shading → 0.5, flagged),
  area        – usable panel area / SCORE_AREA_REFERENCE_M2 (capped at 1);
                a segment where no panel fits gets 40 % of its score,
  mounting    – suitability of the roof slope for mounting.
Roof score = area-weighted mean of segment scores (true roof area).

The score is an orientation aid, NOT a validated probability or installation efficiency.
"""
from django.conf import settings


def mounting_factor(slope_deg, is_flat):
    if is_flat:
        return 0.8   # needs racking/ballast, but generally feasible
    if slope_deg < 20:
        return 0.85
    if slope_deg <= 50:
        return 1.0
    if slope_deg <= 60:
        return 0.7
    return 0.3


def irradiation_factor(rel):
    return max(0.0, min(1.0, (rel - 0.55) / 0.45))


def shading_factor(total_loss):
    if total_loss is None:
        return 0.5
    return max(0.0, min(1.0, 1 - total_loss / 0.40))


def area_factor(usable_area_m2):
    return max(0.0, min(1.0, usable_area_m2 / settings.ROOFIQ["SCORE_AREA_REFERENCE_M2"]))


def segment_score(rel_irr, total_shading_loss, usable_area_m2, slope_deg, is_flat, weights=None):
    w = weights or settings.ROOFIQ["SCORE_WEIGHTS"]
    factors = {
        "irradiation": irradiation_factor(rel_irr),
        "shading": shading_factor(total_shading_loss),
        "area": area_factor(usable_area_m2),
        "mounting": mounting_factor(slope_deg, is_flat),
    }
    total_w = sum(w.values()) or 1.0
    score = 100.0 * sum(w[k] * factors[k] for k in factors) / total_w
    if usable_area_m2 <= 0:
        # no panel fits on the segment -> it cannot be used regardless of orientation
        score *= 0.4
    return round(score), {k: round(v, 3) for k, v in factors.items()}


def roof_score(segments):
    tot = sum(s["true_area_m2"] for s in segments)
    if not tot:
        return 0
    return round(sum(s["score"] * s["true_area_m2"] for s in segments) / tot)


def score_label(score):
    if score >= 75:
        return "velmi vhodná"
    if score >= 60:
        return "vhodná"
    if score >= 45:
        return "podmíněně vhodná"
    return "málo vhodná"

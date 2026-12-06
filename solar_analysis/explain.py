"""Rule-based, data-driven explanation of the analysis (always available, no LLM needed)."""


def _fmt(v, unit="", dec=0):
    if v is None:
        return "–"
    s = f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")
    if unit == "°":
        return f"{s}°"
    return f"{s} {unit}".strip()


def build_explanation(r):
    s = r["summary"]
    segs = r["segments"]
    positives, negatives, missing = [], [], []

    ranked = sorted(segs, key=lambda x: -x["score"])
    best = [x for x in ranked if x["selected"]][:3]

    for x in best:
        positives.append(
            f"{x['name']} ({x['orientation_name']}, sklon {_fmt(x['slope_deg'], '°')}) má skóre {x['score']}/100 – "
            f"relativní ozáření {x['relative_irradiation']:.0%} optima, vejde se ~{x['panel_count']} panelů."
        )
    south = [x for x in segs if x["sector"] in ("J", "JV", "JZ") and not x["is_flat"]]
    if south:
        positives.append(f"Střecha má {len(south)} segment(y) orientované k jihu (J/JV/JZ).")
    flat = [x for x in segs if x["is_flat"]]
    if flat:
        positives.append(
            f"Plochá část střechy ({_fmt(sum(x['plan_area_m2'] for x in flat), 'm²')}) umožňuje panely na konstrukci "
            "orientované k jihu – je ale nutné počítat s rozestupy řad a zatížením střechy."
        )

    north = [x for x in segs if x["sector"] in ("S", "SV", "SZ") and not x["is_flat"]]
    if north:
        a = sum(x["true_area_m2"] for x in north)
        negatives.append(
            f"{len(north)} segment(y) o ploše {_fmt(a, 'm²')} jsou orientovány k severu – dostávají výrazně méně "
            "přímého záření (typicky 50–70 % optima), proto nejsou do návrhu zahrnuty."
        )
    shaded = [x for x in segs if (x.get("shading") or {}).get("total_loss_pct", 0) >= 15]
    for x in shaded[:3]:
        sh = x["shading"]
        src = "okolní budovy" if sh["obstacle_share"]["budovy"] >= sh["obstacle_share"]["vegetace_a_jine"] \
            else "vegetace nebo jiné objekty"
        negatives.append(
            f"{x['name']}: odhadovaná ztráta zastíněním {_fmt(sh['total_loss_pct'], '%', 0)} "
            f"(hlavní překážky: {src}, max. výška horizontu {_fmt(sh['max_horizon_deg'], '°')})."
        )
    steep = [x for x in segs if x["slope_deg"] > 55 and not x["is_flat"]]
    if steep:
        negatives.append(f"{len(steep)} segment(y) mají sklon nad 55° (např. mansardy, vikýře) – montáž je obtížná.")
    small = [x for x in segs if x["max_panel_count"] == 0]
    if small:
        negatives.append(f"{len(small)} segment(y) jsou po odečtení okrajů příliš malé pro umístění panelu.")
    low_rel = [x for x in segs if x.get("reliability") == "nízká"]
    if low_rel:
        negatives.append(
            f"U {len(low_rel)} segmentu(ů) je nízká rovinnost výškových dat (komíny, vikýře, vegetace nad střechou) – "
            "parametry jsou méně spolehlivé."
        )

    if r.get("demo"):
        missing.append("Výšková data DMP OK nebyla dostupná – geometrie střechy je demonstrační.")
    if not r["roof"].get("shading_evaluated"):
        missing.append("Zastínění nebylo vyhodnoceno (chybí výšková data okolí).")
    if s.get("production_is_demo") and s.get("installed_kwp"):
        missing.append("Výroba nebyla spočtena v PVGIS – zobrazený odhad je demonstrační.")
    for src in r.get("data_sources", []):
        if src["status"] == "unavailable" and "PVGIS" not in src["name"]:
            missing.append(f"{src['name']}: {src['detail']}")
    missing.append(
        "Analýza nezná stav a nosnost střešní konstrukce, krytinu, střešní okna, komíny menší než rozlišení "
        "dat (0,5 m), požárně-bezpečnostní odstupy ani kapacitu připojení k distribuční soustavě."
    )

    headline = (
        f"RoofIQ Score {s['roof_score']}/100 – střecha je {s['roof_score_label']}. "
        f"Na {s['suitable_segments']} vhodných segmentů se vejde přibližně {s['panel_count']} panelů "
        f"({_fmt(s['installed_kwp'], 'kWp', 1)}), orientační roční výroba {_fmt(s['annual_kwh'], 'kWh')}."
    )
    return {"headline": headline, "positives": positives, "negatives": negatives, "missing": missing,
            "best_segment_ids": [x["id"] for x in best]}

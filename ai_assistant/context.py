"""Build a compact, structured context from an analysis result for the assistant."""


def build_context(result):
    s = result.get("summary", {})
    segs = []
    for x in result.get("segments", []):
        sh = x.get("shading") or {}
        segs.append({
            "id": x["id"],
            "orientace": x["orientation_name"],
            "azimut_deg": x["aspect_deg"],
            "sklon_deg": x["slope_deg"],
            "plocha_skutecna_m2": x["true_area_m2"],
            "skore": x.get("score"),
            "faktory_skore": x.get("score_factors"),
            "relativni_ozareni": x.get("relative_irradiation"),
            "ztrata_zastinenim_pct": sh.get("total_loss_pct"),
            "podil_prekazek": sh.get("obstacle_share"),
            "max_panelu": x.get("max_panel_count"),
            "navrzeno_panelu": x.get("panel_count"),
            "kwp": x.get("kwp"),
            "rocni_vyroba_kwh": (x.get("production") or {}).get("annual_kwh"),
            "spolehlivost_geometrie": x.get("reliability"),
            "vybran_do_navrhu": x.get("selected"),
        })
    return {
        "budova": {
            "adresa": result.get("building", {}).get("address"),
            "atributy_ruian": result.get("building", {}).get("attributes"),
        },
        "demonstracni_geometrie": result.get("demo"),
        "metoda": result.get("method"),
        "strecha": result.get("roof"),
        "souhrn": {k: s.get(k) for k in (
            "roof_score", "roof_score_label", "total_area_m2", "usable_area_m2", "suitable_segments",
            "panel_count", "installed_kwp", "annual_kwh", "monthly_kwh", "specific_yield_kwh_kwp",
            "production_source", "production_is_demo", "production_note")},
        "parametry_panelu": result.get("params"),
        "segmenty": segs,
        "zdroje_dat": result.get("data_sources"),
        "varovani": result.get("warnings"),
        "vysvetleni": result.get("explanation"),
    }

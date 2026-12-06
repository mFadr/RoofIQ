"""Rule-based answers generated only from computed values (fallback without an LLM)."""
import unicodedata


def _norm(t):
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _n(v, dec=0):
    if v is None:
        return "–"
    return f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")


def _seg_line(x):
    sh = x.get("shading") or {}
    loss = f", zastínění ~{_n(sh.get('total_loss_pct'))} %" if sh.get("total_loss_pct") is not None else ""
    return (f"• {x['name']} – {x['orientation_name']}, sklon {_n(x['slope_deg'])}°, plocha {_n(x['true_area_m2'])} m², "
            f"skóre {x.get('score')}/100{loss}, panelů {x.get('panel_count', 0)}")


def answer(result, question):
    q = _norm(question)
    s = result["summary"]
    segs = result["segments"]
    exp = result.get("explanation", {})
    ranked = sorted(segs, key=lambda x: -x.get("score", 0))

    if any(k in q for k in ("nejvhodn", "nejlepsi", "ktera cast", "kterou cast", "doporuc")):
        best = [x for x in ranked if x.get("selected")][:3] or ranked[:3]
        lines = ["Nejvyšší skóre mají tyto segmenty:"] + [_seg_line(x) for x in best]
        lines.append("Skóre kombinuje relativní ozáření (orientace + sklon), zastínění, využitelnou plochu "
                     "a vhodnost sklonu pro montáž.")
        return "\n".join(lines)

    if "sever" in q:
        north = [x for x in segs if x["sector"] in ("S", "SV", "SZ") and not x["is_flat"]]
        if not north:
            return "Analýza nenašla žádný segment orientovaný k severu."
        lines = ["Segmenty orientované k severu:"] + [
            f"• {x['name']}: relativní ozáření {x.get('relative_irradiation', 0):.0%} optima, skóre {x.get('score')}/100"
            for x in north]
        lines.append("Optimum = jižně orientovaná plocha se sklonem ~35° (100 %). Severní plochy dostávají přímé sluneční záření hlavně v létě ráno a večer pod malým úhlem; "
                     "čím větší sklon, tím větší ztráta. Proto mají nízký faktor ozáření a do návrhu se nezahrnují.")
        return "\n".join(lines)

    if any(k in q for k in ("kolik panel", "pocet panel", "panelu", "panely", "vejde")):
        p = result.get("params", {})
        lines = [f"Na střechu se podle výpočtu vejde přibližně {s['panel_count']} panelů "
                 f"({_n(p.get('panel_width_m'), 2)} × {_n(p.get('panel_height_m'), 2)} m, {_n(p.get('panel_power_wp'))} Wp), "
                 f"tj. {_n(s['installed_kwp'], 1)} kWp:"]
        lines += [_seg_line(x) for x in segs if x.get("panel_count")]
        lines.append(f"Počítá se s odstupem od okrajů {_n(p.get('edge_setback_m'), 1)} m a mezerou mezi panely "
                     f"{_n(p.get('panel_gap_m'), 2)} m; na plochých částech s řadami skloněnými na "
                     f"{_n(p.get('flat_roof_tilt_deg'))}°. Překážky menší než 0,5 m (střešní okna, menší komíny) "
                     "výšková data nezachytí – skutečný počet bývá nižší.")
        return "\n".join(lines)

    if any(k in q for k in ("negativ", "snizuj", "faktor", "proc je skore", "problem", "nevyhod")):
        neg = exp.get("negatives") or ["Analýza nezjistila výrazné negativní faktory."]
        return "Faktory snižující solární potenciál:\n" + "\n".join(f"• {n}" for n in neg)

    if any(k in q for k in ("dalsi informac", "presnej", "chybi", "presnost", "potrebujeme")):
        return ("Pro přesnější odhad je potřeba:\n" + "\n".join(f"• {m}" for m in exp.get("missing", [])) +
                "\n• Prohlídka střechy (komíny, střešní okna, stav krytiny) a statické posouzení.\n"
                "• Profil spotřeby elektřiny a podmínky připojení k distribuční soustavě.")

    if any(k in q for k in ("vyrob", "kwh", "produkc", "energie")):
        src = "PVGIS" if not s.get("production_is_demo") else "DEMONSTRAČNÍ model"
        months = ["led", "úno", "bře", "dub", "kvě", "čvn", "čvc", "srp", "zář", "říj", "lis", "pro"]
        mk = s.get("monthly_kwh") or []
        peak = months[mk.index(max(mk))] if mk and max(mk) > 0 else "–"
        return (f"Orientační roční výroba je {_n(s['annual_kwh'])} kWh ({src}), průměrně {_n(s['daily_avg_kwh'], 1)} kWh "
                f"denně, měrná výroba {_n(s.get('specific_yield_kwh_kwp'))} kWh/kWp. Nejvíce se vyrobí v měsíci: {peak}. "
                f"{s.get('production_note', '')}")

    if any(k in q for k in ("zastin", "stin", "strom", "okoln")):
        lines = ["Odhad zastínění (analýza horizontu z DMP OK, okruh "
                 f"{_n(result['roof'].get('shading_radius_m'))} m):"]
        for x in segs:
            sh = x.get("shading")
            if sh:
                lines.append(f"• {x['name']}: ztráta ~{_n(sh.get('total_loss_pct'))} % (přímé záření "
                             f"{_n(sh.get('beam_loss_pct'))} %), budovy {sh['obstacle_share']['budovy']:.0%} / "
                             f"vegetace a jiné {sh['obstacle_share']['vegetace_a_jine']:.0%} blokovaných směrů")
        if len(lines) == 1:
            return "Zastínění nebylo vyhodnoceno – chybí výšková data."
        return "\n".join(lines)

    return (exp.get("headline", "") + "\n\nMůžete se zeptat např.: Která část střechy je nejvhodnější? "
            "Kolik panelů se vejde? Proč je severní strana méně vhodná? Jaké faktory snižují potenciál? "
            "Jaké další informace potřebujeme?")

"""PDF export of an analysis (ReportLab)."""
import io
import logging
import os
from pathlib import Path

from django.conf import settings
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from shapely.geometry import shape

from geodata import crs
from geodata.clients import cuzk
from geodata.clients.http import ExternalServiceError

log = logging.getLogger("roofiq.pdf")
GREEN = colors.HexColor("#14532d")
MUTED = colors.HexColor("#64748b")
MONTHS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X", "XI", "XII"]


def _find_font():
    cands = [settings.PDF_FONT_PATH] if settings.PDF_FONT_PATH else []
    try:
        import matplotlib

        cands.append(os.path.join(os.path.dirname(matplotlib.__file__), "mpl-data", "fonts", "ttf", "DejaVuSans.ttf"))
    except ImportError:
        pass
    cands += ["C:/Windows/Fonts/arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
              "/usr/share/fonts/TTF/DejaVuSans.ttf", "/Library/Fonts/Arial.ttf"]
    for c in cands:
        if c and Path(c).exists():
            return c
    return None


def _register_fonts():
    if "RoofIQ" in pdfmetrics.getRegisteredFontNames():
        return "RoofIQ", "RoofIQ-Bold"
    path = _find_font()
    if not path:
        log.warning("No TTF font with Czech glyphs found – diacritics may be missing in the PDF")
        return "Helvetica", "Helvetica-Bold"
    pdfmetrics.registerFont(TTFont("RoofIQ", path))
    bold = path.replace("DejaVuSans.ttf", "DejaVuSans-Bold.ttf").replace("arial.ttf", "arialbd.ttf")
    pdfmetrics.registerFont(TTFont("RoofIQ-Bold", bold if Path(bold).exists() else path))
    return "RoofIQ", "RoofIQ-Bold"


def score_color(score):
    if score >= 75:
        return colors.HexColor("#15803d")
    if score >= 60:
        return colors.HexColor("#65a30d")
    if score >= 45:
        return colors.HexColor("#ca8a04")
    return colors.HexColor("#dc2626")


class RoofMap(Flowable):
    """Orthophoto (if available) with roof segment outlines coloured by score."""

    def __init__(self, result, font="Helvetica", width=170 * mm, height=95 * mm):
        super().__init__()
        self.font = font
        self.width, self.height = width, height
        self.result = result
        fp = crs.geom_to_sjtsk(shape(result["building"]["footprint"]))
        minx, miny, maxx, maxy = fp.buffer(8).bounds
        # fit bbox to the flowable aspect ratio
        cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
        w, h = maxx - minx, maxy - miny
        ar = width / height
        if w / h < ar:
            w = h * ar
        else:
            h = w / ar
        self.bbox = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
        self.image = None
        try:
            self.image = ImageReader(io.BytesIO(cuzk.export_orthophoto_png(self.bbox, px=900)))
        except (ExternalServiceError, OSError) as exc:
            log.info("orthophoto for PDF not available: %s", exc)

    def _xy(self, x, y):
        x0, y0, x1, y1 = self.bbox
        return (x - x0) / (x1 - x0) * self.width, (y - y0) / (y1 - y0) * self.height

    def draw(self):
        c = self.canv
        if self.image:
            c.drawImage(self.image, 0, 0, self.width, self.height)
        else:
            c.setFillColor(colors.HexColor("#f1f5f9"))
            c.rect(0, 0, self.width, self.height, stroke=0, fill=1)
        for s in self.result["segments"]:
            g = crs.geom_to_sjtsk(shape(s["geometry"]))
            polys = [g] if g.geom_type == "Polygon" else list(getattr(g, "geoms", []))
            col = score_color(s.get("score", 0))
            for poly in polys:
                if poly.geom_type != "Polygon":
                    continue
                pts = [self._xy(x, y) for x, y in poly.exterior.coords]
                path = c.beginPath()
                path.moveTo(*pts[0])
                for p in pts[1:]:
                    path.lineTo(*p)
                path.close()
                c.setStrokeColor(col)
                c.setFillColor(col, alpha=0.35)
                c.setLineWidth(1.2)
                c.drawPath(path, stroke=1, fill=1)
            ctr = g.representative_point()
            x, y = self._xy(ctr.x, ctr.y)
            c.setFillColor(colors.white)
            c.circle(x, y, 7, stroke=0, fill=1)
            c.setFillColor(colors.black)
            c.setFont("Helvetica-Bold", 8)
            c.drawCentredString(x, y - 3, str(s["id"]))
        c.setFillColor(colors.white)
        c.setFont(self.font, 6)
        c.drawRightString(self.width - 3, 3, "Ortofoto © ČÚZK" if self.image else "")


def _n(v, dec=0):
    if v is None:
        return "–"
    return f"{v:,.{dec}f}".replace(",", " ").replace(".", ",")


def build_pdf(analysis):
    font, bold = _register_fonts()
    r = analysis.result
    s = r["summary"]
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title="RoofIQ – analýza střechy", author="RoofIQ")
    st = {
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=18, textColor=GREEN, spaceAfter=4, leading=22),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=12, textColor=GREEN, spaceBefore=10, spaceAfter=4),
        "p": ParagraphStyle("p", fontName=font, fontSize=9, leading=12.5, alignment=TA_LEFT),
        "small": ParagraphStyle("small", fontName=font, fontSize=7.5, leading=10, textColor=MUTED),
        "warn": ParagraphStyle("warn", fontName=bold, fontSize=9, leading=12, textColor=colors.HexColor("#b45309")),
    }
    E = []
    E.append(Paragraph("RoofIQ – orientační analýza solárního potenciálu", st["h1"]))
    E.append(Paragraph(f"{r['building'].get('address') or 'Budova'} · vytvořeno "
                       f"{analysis.created_at.strftime('%d. %m. %Y %H:%M')}", st["small"]))
    E.append(Spacer(1, 6))
    if analysis.is_demo:
        E.append(Paragraph("POZOR: Report obsahuje DEMONSTRAČNÍ hodnoty – některá vstupní data nebyla dostupná.",
                           st["warn"]))
    E.append(Paragraph(r["explanation"]["headline"], st["p"]))
    E.append(Spacer(1, 6))
    try:
        E.append(RoofMap(r, font))
    except Exception as exc:  # the map is optional – never fail the whole report
        log.warning("roof map for PDF failed: %s", exc)

    E.append(Paragraph("Souhrn", st["h2"]))
    rows = [
        ["RoofIQ Score", f"{s['roof_score']}/100 ({s['roof_score_label']})"],
        ["Celková plocha střechy", f"{_n(s['total_area_m2'])} m²"],
        ["Využitelná plocha (panely)", f"{_n(s['usable_area_m2'])} m²"],
        ["Vhodné segmenty", f"{s['suitable_segments']} z {len(r['segments'])}"],
        ["Počet panelů / výkon", f"{s['panel_count']} ks / {_n(s['installed_kwp'], 1)} kWp"],
        ["Orientační roční výroba", f"{_n(s['annual_kwh'])} kWh"
                                    + (" (DEMO)" if s.get("production_is_demo") and s["annual_kwh"] else "")],
        ["Měrná výroba", f"{_n(s.get('specific_yield_kwh_kwp'))} kWh/kWp"],
    ]
    t = Table(rows, colWidths=[60 * mm, 110 * mm])
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), font, 9), ("FONT", (0, 0), (0, -1), bold, 9),
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#f0fdf4")]),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), 4),
    ]))
    E.append(t)

    if s["annual_kwh"]:
        E.append(Paragraph("Měsíční výroba [kWh]", st["h2"]))
        d = Drawing(170 * mm, 55 * mm)
        bc = VerticalBarChart()
        bc.x, bc.y, bc.width, bc.height = 30, 18, 170 * mm - 40, 55 * mm - 28
        bc.data = [s["monthly_kwh"]]
        bc.categoryAxis.categoryNames = MONTHS
        bc.categoryAxis.labels.fontName = font
        bc.valueAxis.labels.fontName = font
        bc.valueAxis.valueMin = 0
        bc.bars[0].fillColor = colors.HexColor("#16a34a")
        bc.bars[0].strokeColor = None
        d.add(bc)
        d.add(String(170 * mm - 10, 55 * mm - 8, s.get("production_source", ""), fontName=font, fontSize=7,
                     textAnchor="end", fillColor=MUTED))
        E.append(d)

    E.append(Paragraph("Střešní segmenty", st["h2"]))
    head = ["#", "Orientace", "Azimut", "Sklon", "Plocha m²", "Zastín. %", "Skóre", "Panely", "kWp", "kWh/rok"]
    data = [head]
    for x in r["segments"]:
        sh = x.get("shading") or {}
        data.append([x["id"], x["orientation_name"], f"{_n(x['aspect_deg'])}°", f"{_n(x['slope_deg'])}°",
                     _n(x["true_area_m2"]), _n(sh.get("total_loss_pct")), x.get("score"), x.get("panel_count"),
                     _n(x.get("kwp"), 1), _n((x.get("production") or {}).get("annual_kwh"))])
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), font, 8), ("FONT", (0, 0), (-1, 0), bold, 8),
        ("BACKGROUND", (0, 0), (-1, 0), GREEN), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")), ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
    ]))
    E.append(t)

    exp = r["explanation"]
    for title, items in (("Proč je střecha vhodná", exp["positives"]), ("Co snižuje vhodnost", exp["negatives"]),
                         ("Chybějící data a omezení", exp["missing"] + r.get("warnings", []))):
        if items:
            E.append(Paragraph(title, st["h2"]))
            for it in items:
                E.append(Paragraph("• " + it, st["p"]))

    E.append(Paragraph("Zdroje dat", st["h2"]))
    for d_ in r.get("data_sources", []):
        status = {"ok": "použito", "unavailable": "nedostupné", "not_needed": "nepoužito"}.get(d_["status"], d_["status"])
        E.append(Paragraph(f"• {d_['name']} – {status}. {d_.get('detail', '')}", st["small"]))
    E.append(Spacer(1, 8))
    E.append(Paragraph(
        "Upozornění: Jde o orientační modelový výpočet z veřejných dat (ČÚZK: RÚIAN, DMP OK, DMR 5G, Ortofoto ČR; "
        "PVGIS © Evropská unie). Výsledek není technickým posudkem ani nabídkou. Před instalací je nutná prohlídka "
        "střechy, statické posouzení a projekt odborné firmy. Data ČÚZK jsou poskytována pod licencí CC BY 4.0.",
        st["small"]))
    doc.build(E)
    return buf.getvalue()

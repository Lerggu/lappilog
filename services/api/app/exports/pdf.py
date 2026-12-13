"""PDF-viennit (reportlab): suunnitelmaraportti ja tilausluonnos.

Jokaisella sivulla nimiö: projekti, versio, päiväys, suunnitelman status ja leima
"LUONNOS – ei tuotantoon" (tilausluonnoksessa "LUONNOS – ei lähetetty").
"""
from __future__ import annotations

import io
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from logengine.logs.corners import CORNER_NAMES_FI
from logengine.model import BuildingSpec, GeneratedModel, Library, OpeningKind, WallKind
from reportlab.graphics.shapes import Drawing, Line, Polygon, Rect, String, Wedge
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..i18n import pdf_text

STAMP_DESIGN = "LUONNOS – ei tuotantoon"
STAMP_PO = "LUONNOS – ei lähetetty"
STATUS_FI = {"draft": "luonnos", "preliminary": "alustava", "in_review": "tarkastus kesken",
             "structural_approved": "rakennesuunnittelijan hyväksymä",
             "manufacturing_approved": "valmistusteknisesti hyväksytty", "customer_approved": "asiakkaan hyväksymä",
             "released_to_production": "tuotantoon vapautettu"}
SEV_FI = {"error": "VIRHE", "blocks_production": "ESTÄÄ TUOTANNON", "warning": "varoitus", "info": "tieto"}
SCALES = [20, 25, 50, 75, 100, 150, 200, 250, 500, 1000]


# ------------------------------------------------------------------ fontit

def _fonts() -> tuple[str, str, bool]:
    for d in ("/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu"):
        r, b = Path(d) / "DejaVuSans.ttf", Path(d) / "DejaVuSans-Bold.ttf"
        if r.is_file() and b.is_file():
            try:
                pdfmetrics.registerFont(TTFont("DejaVu", str(r)))
                pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(b)))
                return "DejaVu", "DejaVu-Bold", True
            except Exception:  # pragma: no cover
                break
    return "Helvetica", "Helvetica-Bold", False


FONT, FONT_B, UNICODE = _fonts()
_REPL = {"→": "->", "≥": ">=", "≤": "<=", "≈": "~", "…": "...", "§": "§"}


def T(s: Any) -> str:
    """Teksti valitulle fontille (Helvetica: vain cp1252)."""
    s = "" if s is None else str(s)
    if UNICODE:
        return s
    for k, v in _REPL.items():
        s = s.replace(k, v)
    return s.encode("cp1252", "replace").decode("cp1252")


def P(s: Any, style: ParagraphStyle) -> Paragraph:
    txt = T(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return Paragraph(txt, style)


def _styles() -> dict[str, ParagraphStyle]:
    ss = getSampleStyleSheet()
    base = ParagraphStyle("b", parent=ss["Normal"], fontName=FONT, fontSize=9, leading=11)
    return {
        "body": base,
        "small": ParagraphStyle("s", parent=base, fontSize=7, leading=8.5),
        "h1": ParagraphStyle("h1", parent=base, fontName=FONT_B, fontSize=15, leading=18, spaceAfter=4),
        "h2": ParagraphStyle("h2", parent=base, fontName=FONT_B, fontSize=11.5, leading=14, spaceBefore=8,
                             spaceAfter=4),
        "warn": ParagraphStyle("w", parent=base, fontName=FONT_B, textColor=colors.HexColor("#b00020")),
    }


def fmt(v: Optional[float], d: int = 0) -> str:
    if v is None:
        return "–"
    s = f"{v:,.{d}f}".replace(",", " ")
    return s.replace(".", ",") if d else s


def _table(rows: list[list], widths: list[float], *, font_size: float = 7.5, header: bool = True,
           align_right_from: Optional[int] = None) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
    st = [("FONT", (0, 0), (-1, -1), FONT, font_size), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
          ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
          ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]
    if header:
        st += [("FONT", (0, 0), (-1, 0), FONT_B, font_size), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8"))]
    if align_right_from is not None:
        st.append(("ALIGN", (align_right_from, 1 if header else 0), (-1, -1), "RIGHT"))
    t.setStyle(TableStyle(st))
    return t


# ------------------------------------------------------------------ nimiö

class _Frame:
    def __init__(self, title: str, project: str, version: int, status: str, stamp: str, extra: str = "",
                 lang: str = "fi"):
        self.title, self.project, self.version, self.status, self.stamp, self.extra = \
            title, project, version, status, stamp, extra
        self.L = pdf_text(lang)
        self.date = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    def __call__(self, c, doc):
        W, H = A4
        c.saveState()
        # leima yläreunaan
        c.setFillColor(colors.HexColor("#b00020"))
        c.setFont(FONT_B, 10)
        c.drawRightString(W - 15 * mm, H - 10 * mm, T(self.stamp))
        c.setFillColor(colors.black)
        c.setFont(FONT, 8)
        c.drawString(15 * mm, H - 10 * mm, T(self.title))
        # nimiö alareunaan
        x0, y0, w, h = 15 * mm, 8 * mm, W - 30 * mm, 14 * mm
        c.setLineWidth(0.6)
        c.rect(x0, y0, w, h)
        cols = [0, 0.34, 0.42, 0.64, 0.90, 1.0]
        L = self.L
        labels = [L("frame.project"), L("frame.version"), L("frame.date"), L("frame.status"), L("frame.page")]
        st = L("status." + self.status)
        values = [self.project, str(self.version), self.date, self.status if st == "status." + self.status else st,
                  str(doc.page)]
        for i in range(5):
            cx = x0 + cols[i] * w
            if i:
                c.line(cx, y0, cx, y0 + h)
            c.setFont(FONT, 6)
            c.drawString(cx + 2, y0 + h - 7, T(labels[i]))
            c.setFont(FONT_B, 8)
            c.drawString(cx + 2, y0 + 3, T(values[i])[:48])
        c.setFont(FONT_B, 7)
        c.setFillColor(colors.HexColor("#b00020"))
        c.drawString(x0, y0 + h + 2, T(self.stamp + (" · " + self.extra if self.extra else "")))
        c.restoreState()


def _doc(buf: io.BytesIO, title: str, lang: str = "fi") -> SimpleDocTemplate:
    return SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                             bottomMargin=28 * mm, title=T(title), author="AI Log Designer",
                             subject=T(pdf_text(lang)("stamp.design")))


# ------------------------------------------------------------------ pohjapiirustus

def _wall_thickness(lib: Library) -> dict[str, float]:
    return {p.id: float(p.width_mm) for p in lib.profiles}


def plan_drawing(spec: BuildingSpec, lib: Library, max_w_mm: float = 180, max_h_mm: float = 150,
                 lang: str = "fi") -> tuple[Drawing, int]:
    """2D-pohja speksistä mittakaavassa 1:N. Palauttaa (Drawing, N)."""
    GL = pdf_text(lang)
    th = _wall_thickness(lib)
    floor = spec.floors[0] if spec.floors else None
    walls = floor.walls if floor else []
    xs, ys = [], []
    for w in walls:
        t = th.get(w.profile_id, 200) / 2
        for p in (w.start, w.end):
            xs += [p.x - t, p.x + t]
            ys += [p.y - t, p.y + t]
    for tr in spec.terraces:
        xs += [p.x for p in tr.polygon]
        ys += [p.y for p in tr.polygon]
    if not xs:
        d = Drawing(max_w_mm * mm, 30 * mm)
        d.add(String(5, 40, T(GL("plan.no_walls")), fontName=FONT, fontSize=9))
        return d, 100
    bx0, bx1, by0, by1 = min(xs), max(xs), min(ys), max(ys)
    margin = 26.0  # paperi-mm mitoille ja tunnisteille
    N = next((n for n in SCALES if (bx1 - bx0) / n + 2 * margin <= max_w_mm and (by1 - by0) / n + 2 * margin <= max_h_mm),
             SCALES[-1])
    Wp, Hp = (bx1 - bx0) / N + 2 * margin, (by1 - by0) / N + 2 * margin
    d = Drawing(Wp * mm, Hp * mm)

    def X(x: float) -> float:
        return ((x - bx0) / N + margin) * mm

    def Y(y: float) -> float:
        return ((y - by0) / N + margin) * mm

    # terassit
    for tr in spec.terraces:
        pts = []
        for p in tr.polygon:
            pts += [X(p.x), Y(p.y)]
        d.add(Polygon(pts, strokeColor=colors.HexColor("#8a6d3b"), strokeWidth=0.6, strokeDashArray=[3, 2],
                      fillColor=colors.HexColor("#f6efe2")))
        cx = sum(p.x for p in tr.polygon) / len(tr.polygon)
        cy = sum(p.y for p in tr.polygon) / len(tr.polygon)
        d.add(String(X(cx), Y(cy), T(GL("plan.terrace", id=tr.id)), fontName=FONT, fontSize=6, textAnchor="middle"))

    # seinät
    for w in walls:
        t = th.get(w.profile_id, 200)
        ext = w.kind == WallKind.exterior
        x0, x1 = sorted((w.start.x, w.end.x))
        y0, y1 = sorted((w.start.y, w.end.y))
        horiz = abs(w.end.y - w.start.y) < abs(w.end.x - w.start.x)
        if horiz:
            rx0, rx1, ry0, ry1 = x0 - t / 2, x1 + t / 2, y0 - t / 2, y0 + t / 2
        else:
            rx0, rx1, ry0, ry1 = x0 - t / 2, x0 + t / 2, y0 - t / 2, y1 + t / 2
        d.add(Rect(X(rx0), Y(ry0), X(rx1) - X(rx0), Y(ry1) - Y(ry0), strokeColor=colors.black, strokeWidth=0.4,
                   fillColor=colors.HexColor("#c9a46b" if ext else "#e0c99a")))

    # aukot
    by_id = {w.id: w for w in walls}
    for o in (floor.openings if floor else []):
        w = by_id.get(o.wall_id)
        if w is None:
            continue
        t = th.get(w.profile_id, 200)
        L = math.hypot(w.end.x - w.start.x, w.end.y - w.start.y) or 1
        ux, uy = (w.end.x - w.start.x) / L, (w.end.y - w.start.y) / L
        ax, ay = w.start.x + ux * o.offset_mm, w.start.y + uy * o.offset_mm
        bx, by = ax + ux * o.width_mm, ay + uy * o.width_mm
        nx, ny = -uy, ux
        corners = [(ax + nx * t / 2, ay + ny * t / 2), (bx + nx * t / 2, by + ny * t / 2),
                   (bx - nx * t / 2, by - ny * t / 2), (ax - nx * t / 2, ay - ny * t / 2)]
        pts = []
        for cx, cy in corners:
            pts += [X(cx), Y(cy)]
        d.add(Polygon(pts, fillColor=colors.white, strokeColor=colors.black, strokeWidth=0.4))
        if o.kind == OpeningKind.window:
            d.add(Line(X(ax), Y(ay), X(bx), Y(by), strokeColor=colors.HexColor("#1f5fa8"), strokeWidth=0.8))
        else:
            r = o.width_mm / N * mm
            ang = math.degrees(math.atan2(uy, ux))
            # oven aukeamiskaari sisäpuolelle (vasen normaali)
            d.add(Wedge(X(ax + nx * t / 2), Y(ay + ny * t / 2), r, ang, ang + 90, strokeColor=colors.HexColor("#555"),
                        strokeWidth=0.3, fillColor=None))
        mx, my = (ax + bx) / 2, (ay + by) / 2
        # tunniste seinän ulkopuolelle (rakennuksen keskipisteestä poispäin)
        side = 1.0 if (mx - (bx0 + bx1) / 2) * nx + (my - (by0 + by1) / 2) * ny > 0 else -1.0
        off = t / 2 + 3 * N
        lx, ly = mx + side * nx * off, my + side * ny * off
        vertical = abs(ux) < 0.5
        anchor = "middle" if not vertical else ("end" if lx < (bx0 + bx1) / 2 else "start")
        d.add(String(X(lx), Y(ly) - 2, T(f"{o.id} {fmt(o.width_mm)}×{fmt(o.height_mm)}"), fontName=FONT, fontSize=5.5,
                     textAnchor=anchor, fillColor=colors.HexColor("#1f5fa8")))

    # seinätunnisteet
    cxm, cym = (bx0 + bx1) / 2, (by0 + by1) / 2
    for w in walls:
        mx, my = (w.start.x + w.end.x) / 2, (w.start.y + w.end.y) / 2
        if w.kind == WallKind.exterior:
            dx, dy = mx - cxm, my - cym
            n = math.hypot(dx, dy) or 1
            mx, my = mx + dx / n * 10 * N, my + dy / n * 10 * N
        d.add(String(X(mx), Y(my) - 2, T(w.id), fontName=FONT_B, fontSize=6.5, textAnchor="middle"))

    # huoneet
    for r in (floor.rooms if floor else []):
        if r.polygon:
            cx = sum(p.x for p in r.polygon) / len(r.polygon)
            cy = sum(p.y for p in r.polygon) / len(r.polygon)
            d.add(String(X(cx), Y(cy), T(r.name), fontName=FONT, fontSize=7, textAnchor="middle"))

    # mittaviivat: ulkomitat (seinien ulkopinnat)
    ext = [w for w in walls if w.kind == WallKind.exterior] or walls
    ex0 = min(min(w.start.x, w.end.x) - th.get(w.profile_id, 200) / 2 for w in ext)
    ex1 = max(max(w.start.x, w.end.x) + th.get(w.profile_id, 200) / 2 for w in ext)
    ey0 = min(min(w.start.y, w.end.y) - th.get(w.profile_id, 200) / 2 for w in ext)
    ey1 = max(max(w.start.y, w.end.y) + th.get(w.profile_id, 200) / 2 for w in ext)
    dim_y = Y(by0) - 17 * mm
    dim_x = X(bx0) - 17 * mm
    k = colors.HexColor("#333333")
    d.add(Line(X(ex0), dim_y, X(ex1), dim_y, strokeColor=k, strokeWidth=0.4))
    for x in (ex0, ex1):
        d.add(Line(X(x), dim_y - 1.5 * mm, X(x), dim_y + 1.5 * mm, strokeColor=k, strokeWidth=0.4))
        d.add(Line(X(x), dim_y, X(x), Y(ey0), strokeColor=colors.HexColor("#999999"), strokeWidth=0.2,
                   strokeDashArray=[1, 1]))
    d.add(String((X(ex0) + X(ex1)) / 2, dim_y + 1.2 * mm, T(fmt(ex1 - ex0)), fontName=FONT, fontSize=7,
                 textAnchor="middle"))
    d.add(Line(dim_x, Y(ey0), dim_x, Y(ey1), strokeColor=k, strokeWidth=0.4))
    for y in (ey0, ey1):
        d.add(Line(dim_x - 1.5 * mm, Y(y), dim_x + 1.5 * mm, Y(y), strokeColor=k, strokeWidth=0.4))
        d.add(Line(dim_x, Y(y), X(ex0), Y(y), strokeColor=colors.HexColor("#999999"), strokeWidth=0.2,
                   strokeDashArray=[1, 1]))
    s = String(0, 0, T(fmt(ey1 - ey0)), fontName=FONT, fontSize=7, textAnchor="middle")
    from reportlab.graphics.shapes import Group
    g = Group(s)
    g.translate(dim_x - 1.2 * mm, (Y(ey0) + Y(ey1)) / 2)
    g.rotate(90)
    d.add(g)
    # pohjoisnuoli
    ax, ay = Wp * mm - 8 * mm, Hp * mm - 14 * mm
    d.add(Polygon([ax, ay + 8 * mm, ax - 2 * mm, ay, ax + 2 * mm, ay], fillColor=colors.black, strokeColor=None))
    d.add(String(ax, ay + 9 * mm, "N", fontName=FONT_B, fontSize=8, textAnchor="middle"))
    d.add(String(2 * mm, 2 * mm, T(GL("plan.scale", n=N)),
                 fontName=FONT, fontSize=6.5))
    return d, N


# ------------------------------------------------------------------ suunnitelmaraportti

def report_pdf(*, project_name: str, version: int, spec: BuildingSpec, model: GeneratedModel, lib: Library,
               materials: dict[str, Any], internal: bool = False, lang: str = "fi") -> bytes:
    """`internal=False` (oletus, SEC-038): vain asiakashinta; sisäinen kustannus, rivit ja kate vain valmistajan owner/designer.
    `lang` (vaihe 5): fi/sv/en/de; staattiset tekstit sanastosta (app/i18n/pdf_glossary.json), dynaaminen sisältö sellaisenaan."""
    S = _styles()
    L = pdf_text(lang)
    stamp = L("stamp.design")
    buf = io.BytesIO()
    frame = _Frame(L("report.frame_title"), project_name, version, spec.status.value, stamp,
                   L("report.production_blocked_extra") if model.production_blocked else "", lang=lang)
    doc = _doc(buf, L("report.doc_title", project=project_name, version=version), lang)
    story: list = [P(L("report.h1", project=project_name), S["h1"]),
                   P(L("report.meta", version=version, hash=model.spec_hash[:12], lib=model.library_version,
                       engine=model.engine_version), S["small"]),
                   P(stamp + ". " + L("report.disclaimer"), S["warn"]),
                   P(L("country_note"), S["small"]), Spacer(1, 4)]

    # yhteenveto
    profs = sorted({w.profile_id for f in spec.floors for w in f.walls})
    plan = materials["cutting_plan"]
    nom = sum(l.volume_m3 for l in model.logs)
    summary = [L("report.sum.head"),
               [L("report.sum.wall_height"), f"{fmt(spec.target_wall_height_mm)} mm"],
               [L("report.sum.profiles"), ", ".join(profs) or "–"],
               [L("report.sum.roof"), L("report.sum.roof_value", type=spec.roof.type.value,
                                        pitch=fmt(spec.roof.pitch_deg, 1), axis=spec.roof.ridge_axis)],
               [L("report.sum.corner"), L("report.sum.corner_value", name=CORNER_NAMES_FI[spec.corner_type],
                                          code=spec.corner_type.value)],
               [L("report.sum.logs"), f"{len(model.logs)} / {len(model.joints)}"],
               [L("report.sum.nominal"), f"{fmt(nom, 3)} m³"],
               [L("report.sum.bars"), L("report.sum.bars_value", n=len(plan["bars"]), vol=fmt(plan["purchased_volume_m3"], 3))],
               [L("report.sum.production"), L("report.sum.production_blocked") if model.production_blocked
                else L("report.sum.production_ok")]]
    story += [P(L("report.h_summary"), S["h2"]), _table([[T(c) for c in r] for r in summary], [55 * mm, 125 * mm],
                                                        font_size=8)]

    # pohja
    drawing, N = plan_drawing(spec, lib, lang=lang)
    story += [P(L("report.h_plan"), S["h2"]), drawing]
    walls_rows = [L("report.walls.head")]
    for wr in model.walls:
        w = next((w for f in spec.floors for w in f.walls if w.id == wr.wall_id), None)
        walls_rows.append([wr.wall_id, w.kind.value if w else "", w.profile_id if w else "", f"{fmt(wr.length_mm)} mm",
                           str(wr.courses), f"{fmt(wr.top_z_mm)} mm",
                           f"{fmt(wr.effective_course_height_mm)} mm ({wr.effective_course_height_status.value})"])
    story += [Spacer(1, 4), _table(walls_rows, [14 * mm, 18 * mm, 38 * mm, 28 * mm, 14 * mm, 22 * mm, 46 * mm],
                                   align_right_from=3)]
    op_rows = [L("report.openings.head")]
    for f in spec.floors:
        for o in f.openings:
            op_rows.append([o.id, L("report.opening.window") if o.kind == OpeningKind.window else L("report.opening.door"), o.wall_id,
                            f"{fmt(o.offset_mm)} mm", f"{fmt(o.width_mm)} mm", f"{fmt(o.height_mm)} mm",
                            f"{fmt(o.sill_mm)} mm"])
    if len(op_rows) > 1:
        story += [Spacer(1, 4), _table(op_rows, [16 * mm, 18 * mm, 16 * mm, 30 * mm, 24 * mm, 24 * mm, 24 * mm],
                                       align_right_from=3)]

    # hirsiluettelo
    rows = [L("report.logs.head")]
    for l in model.logs:
        rows.append([str(l.number), l.id, l.wall_id, str(l.course), l.profile_id.replace("vaara-stabil-", ""),
                     fmt(l.length_mm), fmt(l.height_mm), f"{l.volume_m3:.4f}".replace(".", ","),
                     ", ".join(sorted({m.kind.value for m in l.machining}))])
    story += [P(L("report.logs.h", n=len(model.logs)), S["h2"]),
              _table(rows, [10 * mm, 30 * mm, 11 * mm, 10 * mm, 17 * mm, 17 * mm, 17 * mm, 15 * mm, 53 * mm],
                     font_size=6.5, align_right_from=5)]

    # katkaisusuunnitelma
    bal = materials["material_balance"]
    cut = [L("report.cut.head"),
           [L("report.cut.purchased"), f"{plan['purchased_volume_m3']:.3f}"],
           [L("report.cut.pieces_raw"), f"{bal['pieces_raw_m3']:.3f}"],
           [L("report.cut.planing"), f"{bal['planing_loss_m3']:.3f}"],
           [L("report.cut.kerf"), f"{bal['kerf_and_allowances_m3']:.3f}"],
           [L("report.cut.reusable"), f"{bal['reusable_offcuts_m3']:.3f}"],
           [L("report.cut.non_reusable"), f"{bal['non_reusable_offcuts_m3']:.3f}"],
           [L("report.cut.nominal"), f"{plan['nominal_volume_m3']:.3f}"],
           [L("report.cut.residual"), f"{bal['balance_residual_m3']:.2e}"]]
    story += [P(L("report.cut.h"), S["h2"]),
              P(L("report.cut.text", n=len(plan["bars"]), baseline=plan["baseline_bars"],
                  kerf=fmt(plan["params"]["kerf_mm"], 1), end=fmt(plan["params"]["end_allowance_mm"], 1))
                + (L("report.cut.savings", eur=fmt(plan["savings_eur"]), pct=fmt(plan["savings_pct"], 1))
                   if internal and plan.get("savings_eur") is not None else ""), S["body"]),
              _table([[T(c) for c in r] for r in cut], [100 * mm, 30 * mm], font_size=8, align_right_from=1)]
    bar_rows = [L("report.bars.head")]
    for bi, b in enumerate(plan["bars"], start=1):
        used = sum(p["length_mm"] for p in b["pieces"])
        bar_rows.append([str(bi), b["raw_material_id"].replace("vaara-raw-", ""),
                         b["profile_id"].replace("vaara-stabil-", ""), str(len(b["pieces"])), fmt(used),
                         fmt(b["offcut_mm"]), L("yes") if b["offcut_reusable"] else L("no")])
    story += [Spacer(1, 4), _table(bar_rows, [12 * mm, 30 * mm, 30 * mm, 12 * mm, 28 * mm, 26 * mm, 26 * mm],
                                   font_size=6.5, align_right_from=3)]

    # kustannukset
    costs = materials.get("costs")
    story.append(P(L("report.costs.h"), S["h2"]))
    if costs is None:
        story.append(P(materials.get("cost_error") or L("report.costs.failed"), S["warn"]))
    else:
        if costs["contains_example_prices"]:
            story.append(P(L("report.costs.example_warn"), S["warn"]))
        if internal:
            rows = [L("report.costs.head")]
            for l in costs["internal_lines"]:
                rows.append([l["category"], l["description"], fmt(l["quantity"], 2), l["unit"],
                             fmt(l["unit_price_eur"], 2), fmt(l["total_eur"], 2),
                             L("example_note") if l["is_example_price"] else ""])
            rows += [["", L("report.costs.internal_total"), "", "", "", fmt(costs["internal_total_eur"], 2), ""],
                     ["", L("report.costs.customer_excl_margin", margin=fmt(costs["margin_pct"], 1)), "", "", "",
                      fmt(costs["customer_total_excl_vat_eur"], 2), ""],
                     ["", L("report.costs.customer_incl", vat=fmt(costs["vat_pct"], 1)), "", "", "",
                      fmt(costs["customer_total_incl_vat_eur"], 2), ""]]
        else:      # luottamusraja (D-011): vain asiakashinta
            rows = [L("report.costs.head"),
                    ["", L("report.costs.customer_excl"), "", "", "", fmt(costs["customer_total_excl_vat_eur"], 2), ""],
                    ["", L("report.costs.customer_incl", vat=fmt(costs["vat_pct"], 1)), "", "", "",
                     fmt(costs["customer_total_incl_vat_eur"], 2), ""]]
        story.append(_table([[T(c) for c in r] for r in rows],
                            [22 * mm, 58 * mm, 16 * mm, 10 * mm, 18 * mm, 24 * mm, 32 * mm], font_size=6.8,
                            align_right_from=2))

    # asemapiirros (schema 1.5; vain kun projektilla on tontti)
    if model.site is not None:
        from .site_plan import site_story
        story += site_story(spec, model, lang)

    # huomiot
    story.append(P(L("report.issues.h", n=len(model.issues)), S["h2"]))
    order = {"error": 0, "blocks_production": 1, "warning": 2, "info": 3}
    rows = [[P(h, S["small"]) for h in L("report.issues.head")]]
    for i in sorted(model.issues, key=lambda i: (order.get(i.severity.value, 9), i.code)):
        rows.append([P(L("sev." + i.severity.value), S["small"]), P(i.code, S["small"]),
                     P(i.message + (f" [{i.entity_id}]" if i.entity_id else ""), S["small"])])
    story.append(_table(rows, [22 * mm, 52 * mm, 106 * mm], font_size=7))
    story.append(KeepTogether([Spacer(1, 6), P(L("report.status_line", status=L("status." + spec.status.value),
                                                                 stamp=stamp), S["warn"])]))
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()


# ------------------------------------------------------------------ tilausluonnos

def purchase_order_pdf(*, project_name: str, version: int, spec: BuildingSpec, data: dict[str, Any],
                       number: Optional[str], status: str = "draft") -> bytes:
    S = _styles()
    buf = io.BytesIO()
    frame = _Frame("AI Log Designer – tilausluonnos", project_name, version, spec.status.value, STAMP_PO,
                   "ei sitova tilaus")
    doc = _doc(buf, f"{project_name} – tilausluonnos")
    sup = data["supplier"]
    story: list = [P(f"TILAUSLUONNOS{(' ' + number) if number else ''}", S["h1"]),
                   P(STAMP_PO + ". Tätä asiakirjaa ei ole lähetetty valmistajalle. Lähettäminen vaatii erillisen "
                     "hyväksynnän (CLAUDE.md §7).", S["warn"]), Spacer(1, 4)]
    info = [["Toimittaja", f"{sup.get('name') or '–'}" + (f", {sup['address']}" if sup.get("address") else "")],
            ["Projekti", f"{project_name} (versio {version})"],
            ["Tilausnumero", number or "– (luonnosta ei tallennettu)"],
            ["Tila", "luonnos" if status == "draft" else "hyväksytty sisäisesti – ei lähetetty"],
            ["Toimitusosoite", data.get("delivery_address") or "– (täydennettävä)"],
            ["Toivottu toimituspäivä", data.get("requested_delivery_date") or "–"],
            ["Toimitusaika", data.get("delivery_time") or "ei tiedossa (kysyttävä valmistajalta)"],
            ["Minimitilaus", data.get("minimum_order") or "ei tiedossa"],
            ["Kirjasto", f"{data['manufacturer']} {data['library_version']} (mitat alustavia, vahvistettava)"]]
    story.append(_table([[T(a), T(b)] for a, b in info], [45 * mm, 135 * mm], font_size=8, header=False))

    rows = [["Aihio (RAW) mm", "Pituus mm", "Määrä kpl", "m³", "Profiileille", "Puulaji"]]
    for x in data["raw_lines"]:
        rows.append([f"{fmt(x['raw_width_mm'])} × {fmt(x['raw_height_mm'])} ({x['raw_material_id']})",
                     fmt(x["length_mm"]), str(x["quantity"]), f"{x['volume_m3']:.3f}".replace(".", ","),
                     ", ".join(p.replace("vaara-stabil-", "") for p in x["for_profiles"]),
                     x.get("species") or ("valittava: " + " / ".join(x["species_options"]) if x["species_options"] else "–")])
    rows.append(["Yhteensä", "", str(sum(x["quantity"] for x in data["raw_lines"])),
                 f"{data['total_purchased_volume_m3']:.3f}".replace(".", ","), "", ""])
    story += [P("Aihiot (ostettava materiaali)", S["h2"]),
              _table([[T(c) for c in r] for r in rows], [52 * mm, 18 * mm, 18 * mm, 18 * mm, 30 * mm, 44 * mm],
                     font_size=7.5, align_right_from=1)]

    rows = [["Valmis profiili", "Nimellismitat mm", "Hirsiä kpl", "Yhteispituus m", "Nimellinen m³"]]
    for x in data["profile_lines"]:
        rows.append([x["name"] or x["profile_id"], f"{fmt(x['width_mm'])} × {fmt(x['height_mm'])}", str(x["logs"]),
                     fmt(x["total_length_m"], 2), f"{x['nominal_volume_m3']:.3f}".replace(".", ",")])
    rows.append(["Yhteensä", "", str(sum(x["logs"] for x in data["profile_lines"])), "",
                 f"{data['total_nominal_volume_m3']:.3f}".replace(".", ",")])
    story += [P("Valmiit profiloidut hirret (tieto valmistajalle)", S["h2"]),
              _table([[T(c) for c in r] for r in rows], [55 * mm, 35 * mm, 25 * mm, 30 * mm, 35 * mm],
                     font_size=7.5, align_right_from=2)]
    notes = [data.get("species_note"), "Hinnat eivät sisälly luonnokseen (ei vahvistettua hinnastoa).",
             "Tuotanto estetty: tehollinen nousukorkeus ja hirsisäännöt ovat simuloituja." if data.get(
                 "production_blocked") else None, data.get("notes")]
    story.append(P("Huomautukset", S["h2"]))
    for n in notes:
        if n:
            story.append(P("• " + n, S["body"]))
    story += [Spacer(1, 8), P(STAMP_PO.upper(), S["warn"])]
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()

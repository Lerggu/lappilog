"""Asemapiirros (schema 1.5, docs/GEOMETRY_ENGINE.md "Tontti"): SVG ja PDF sekä suunnitelmaraportin osio.

Piirretään moottorin tuloksesta `model.site` (tontin koordinaatisto): tonttiraja, rakennusalat, rakennukset, lyhimmät
etäisyydet tonttirajaan ja rakennusten välillä, pohjoisnuoli ja mittakaava. Jokaisessa tulosteessa leima
"ei määräystenmukaisuustarkastus" (CLAUDE.md §8, §14).
"""
from __future__ import annotations

import io
from typing import Any, Optional
from xml.sax.saxutils import escape

from logengine.model import BuildingSpec, GeneratedModel
from reportlab.graphics.shapes import Drawing, Group, Line, Polygon, String
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.platypus import Spacer

from ..i18n import pdf_text
from .pdf import FONT, FONT_B, SCALES, P, T, _doc, _Frame, _styles, _table, fmt

Pt = tuple[float, float]
SITE_SCALES = SCALES + [2000, 5000]


def _bbox(spec: BuildingSpec, model: GeneratedModel) -> Optional[tuple[float, float, float, float]]:
    site = model.site
    pts: list[Pt] = []
    if spec.site is not None:
        pts += [(p.x, p.y) for p in spec.site.boundary]
        pts += [(p.x, p.y) for a in spec.site.building_areas for p in a.polygon]
    if site is not None:
        pts += [(p.x, p.y) for b in site.buildings for p in b.polygon]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if x1 - x0 < 1000:
        x0, x1 = x0 - 500, x1 + 500
    if y1 - y0 < 1000:
        y0, y1 = y0 - 500, y1 + 500
    return x0, y0, x1, y1


def _scale_bar_m(span_mm: float) -> int:
    """Mittakaavajanan pituus metreinä (1, 2, 5, 10, 20 … ≈ 1/5 piirroksen leveydestä)."""
    target = span_mm / 5000.0
    for v in (1, 2, 5, 10, 20, 50, 100, 200, 500):
        if v >= target:
            return v
    return 1000


def _labels(model: GeneratedModel) -> dict[str, str]:
    return {b.id: b.name for b in (model.site.buildings if model.site else [])}


# ------------------------------------------------------------------ SVG

def site_plan_svg(*, project_name: str, version: int, spec: BuildingSpec, model: GeneratedModel, lang: str = "fi",
                  date: str = "") -> bytes:
    """Deterministinen SVG (sama malli + päiväys → samat tavut). Koordinaatit mm, y ylöspäin → SVG:ssä y = −y."""
    L = pdf_text(lang)
    bb = _bbox(spec, model)
    pad = 4000.0
    if bb is None:
        bb = (0.0, 0.0, 10000.0, 10000.0)
    x0, y0, x1, y1 = bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad
    w, h = x1 - x0, y1 - y0
    font = max(w, h) / 70.0
    head = font * 5
    out: list[str] = []
    a = out.append

    def pts(poly) -> str:
        return " ".join(f"{p.x:.1f},{-p.y:.1f}" for p in poly)

    a(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0:.1f} {-y1 - head:.1f} {w:.1f} {h + head:.1f}" '
      f'width="{w / 50:.0f}mm" height="{(h + head) / 50:.0f}mm" font-family="DejaVu Sans, Arial, sans-serif">')
    a(f'<title>{escape(L("site.doc_title", project=project_name, version=version))}</title>')
    a(f'<rect x="{x0:.1f}" y="{-y1 - head:.1f}" width="{w:.1f}" height="{h + head:.1f}" fill="#ffffff"/>')
    # otsikko ja leima
    ty = -y1 - head + font * 1.4
    a(f'<text x="{x0 + font:.1f}" y="{ty:.1f}" font-size="{font * 1.2:.1f}" font-weight="bold">'
      f'{escape(L("site.h"))} – {escape(project_name)} · v{version}{(" · " + escape(date)) if date else ""}</text>')
    a(f'<text x="{x0 + font:.1f}" y="{ty + font * 1.5:.1f}" font-size="{font * 0.9:.1f}" fill="#b00020" '
      f'font-weight="bold" data-testid="site-disclaimer">{escape(L("site.stamp"))}</text>')
    a(f'<text x="{x0 + font:.1f}" y="{ty + font * 2.8:.1f}" font-size="{font * 0.7:.1f}" fill="#334155">'
      f'{escape(L("site.disclaimer"))}</text>')
    if spec.site is not None and spec.site.boundary:
        a(f'<polygon points="{pts(spec.site.boundary)}" fill="#eef5e6" stroke="#15803d" stroke-width="{font * 0.15:.1f}" '
          f'stroke-dasharray="{font * 0.8:.1f} {font * 0.3:.1f} {font * 0.15:.1f} {font * 0.3:.1f}" data-site="boundary"/>')
    for ar in (spec.site.building_areas if spec.site else []):
        a(f'<polygon points="{pts(ar.polygon)}" fill="none" stroke="#2563eb" stroke-width="{font * 0.1:.1f}" '
          f'stroke-dasharray="{font * 0.5:.1f} {font * 0.3:.1f}" data-site="area-{escape(ar.id)}"/>')
        c = ar.polygon[0]
        a(f'<text x="{c.x + font * 0.3:.1f}" y="{-c.y - font * 0.3:.1f}" font-size="{font * 0.75:.1f}" fill="#2563eb">'
          f'{escape(ar.label or L("site.building_area"))} ({escape(ar.id)})</text>')
    site = model.site
    for b in (site.buildings if site else []):
        fill = "#c9a46b" if b.is_main else "#d6d3d1"
        a(f'<polygon points="{pts(b.polygon)}" fill="{fill}" stroke="#1f2937" stroke-width="{font * 0.12:.1f}" '
          f'data-site="building-{escape(b.id)}"/>')
        cx = sum(p.x for p in b.polygon) / len(b.polygon)
        cy = sum(p.y for p in b.polygon) / len(b.polygon)
        a(f'<text x="{cx:.1f}" y="{-cy:.1f}" font-size="{font:.1f}" text-anchor="middle" font-weight="bold">'
          f'{escape(b.name)}</text>')
        a(f'<text x="{cx:.1f}" y="{-cy + font * 1.2:.1f}" font-size="{font * 0.75:.1f}" text-anchor="middle">'
          f'{b.footprint_area_m2:.1f} m²</text>')
    # etäisyydet
    for d in ([b.boundary_distance for b in site.buildings if b.boundary_distance] + list(site.distances)
              if site else []):
        if d.overlaps or d.distance_mm <= 0:
            continue
        a(f'<line x1="{d.a.x:.1f}" y1="{-d.a.y:.1f}" x2="{d.b.x:.1f}" y2="{-d.b.y:.1f}" stroke="#b45309" '
          f'stroke-width="{font * 0.08:.1f}" data-site="dist"/>')
        mx, my = (d.a.x + d.b.x) / 2, (d.a.y + d.b.y) / 2
        a(f'<text x="{mx:.1f}" y="{-my - font * 0.3:.1f}" font-size="{font * 0.8:.1f}" text-anchor="middle" '
          f'fill="#92400e">{fmt(d.distance_mm)} mm</text>')
    # pohjoisnuoli (todellinen pohjoinen north_deg myötäpäivään +y:stä)
    nd = spec.site.north_deg if spec.site else 0.0
    ax, ay = x1 - font * 3, -y1 + font * 3
    s = font * 2
    a(f'<g transform="translate({ax:.1f} {ay:.1f}) rotate({nd:g})" data-site="north">'
      f'<polygon points="0,{-s:.1f} {-s * 0.4:.1f},{s * 0.6:.1f} 0,{s * 0.3:.1f} {s * 0.4:.1f},{s * 0.6:.1f}" '
      f'fill="#111827"/><text x="0" y="{-s - font * 0.3:.1f}" font-size="{font:.1f}" text-anchor="middle" '
      f'font-weight="bold">N</text></g>')
    # mittakaavajana
    bar = _scale_bar_m(w) * 1000
    bx, by = x0 + font, -y0 - font * 1.5
    a(f'<g data-site="scale"><rect x="{bx:.1f}" y="{by:.1f}" width="{bar / 2:.1f}" height="{font * 0.4:.1f}" '
      f'fill="#111827"/><rect x="{bx + bar / 2:.1f}" y="{by:.1f}" width="{bar / 2:.1f}" height="{font * 0.4:.1f}" '
      f'fill="#ffffff" stroke="#111827" stroke-width="{font * 0.05:.1f}"/>'
      f'<text x="{bx:.1f}" y="{by - font * 0.3:.1f}" font-size="{font * 0.8:.1f}">0</text>'
      f'<text x="{bx + bar:.1f}" y="{by - font * 0.3:.1f}" font-size="{font * 0.8:.1f}" text-anchor="end">'
      f'{bar / 1000:g} m</text></g>')
    a("</svg>")
    return ("\n".join(out) + "\n").encode("utf-8")


# ------------------------------------------------------------------ PDF (reportlab)

def site_plan_drawing(spec: BuildingSpec, model: GeneratedModel, lang: str = "fi", max_w_mm: float = 180,
                      max_h_mm: float = 170, scales: Optional[list[int]] = None,
                      scale_key: str = "plan.scale") -> tuple[Drawing, int]:
    L = pdf_text(lang)
    bb = _bbox(spec, model)
    if bb is None:
        d = Drawing(max_w_mm * mm, 20 * mm)
        d.add(String(5, 30, T(L("site.no_data")), fontName=FONT, fontSize=9))
        return d, 100
    bx0, by0, bx1, by1 = bb
    margin = 14.0
    sc = scales or SITE_SCALES
    N = next((n for n in sc if (bx1 - bx0) / n + 2 * margin <= max_w_mm
              and (by1 - by0) / n + 2 * margin <= max_h_mm), sc[-1])
    Wp, Hp = (bx1 - bx0) / N + 2 * margin, (by1 - by0) / N + 2 * margin
    d = Drawing(Wp * mm, Hp * mm)

    def X(x: float) -> float:
        return ((x - bx0) / N + margin) * mm

    def Y(y: float) -> float:
        return ((y - by0) / N + margin) * mm

    def poly(ps) -> list[float]:
        out: list[float] = []
        for p in ps:
            out += [X(p.x), Y(p.y)]
        return out

    site = model.site
    if spec.site is not None and len(spec.site.boundary) >= 3:
        d.add(Polygon(poly(spec.site.boundary), fillColor=colors.HexColor("#eef5e6"),
                      strokeColor=colors.HexColor("#15803d"), strokeWidth=0.8, strokeDashArray=[4, 1.5, 1, 1.5]))
    for ar in (spec.site.building_areas if spec.site else []):
        d.add(Polygon(poly(ar.polygon), fillColor=None, strokeColor=colors.HexColor("#2563eb"), strokeWidth=0.5,
                      strokeDashArray=[3, 2]))
        d.add(String(X(ar.polygon[0].x) + 2, Y(ar.polygon[0].y) + 2, T(ar.label or L("site.building_area")),
                     fontName=FONT, fontSize=6, fillColor=colors.HexColor("#2563eb")))
    for b in (site.buildings if site else []):
        d.add(Polygon(poly(b.polygon), fillColor=colors.HexColor("#c9a46b" if b.is_main else "#d6d3d1"),
                      strokeColor=colors.black, strokeWidth=0.5))
        cx = sum(p.x for p in b.polygon) / len(b.polygon)
        cy = sum(p.y for p in b.polygon) / len(b.polygon)
        d.add(String(X(cx), Y(cy), T(b.name), fontName=FONT_B, fontSize=6.5, textAnchor="middle"))
    for dist in ([b.boundary_distance for b in site.buildings if b.boundary_distance] + list(site.distances)
                 if site else []):
        if dist.overlaps or dist.distance_mm <= 0:
            continue
        d.add(Line(X(dist.a.x), Y(dist.a.y), X(dist.b.x), Y(dist.b.y), strokeColor=colors.HexColor("#b45309"),
                   strokeWidth=0.4))
        d.add(String((X(dist.a.x) + X(dist.b.x)) / 2, (Y(dist.a.y) + Y(dist.b.y)) / 2 + 1.5, T(fmt(dist.distance_mm)),
                     fontName=FONT, fontSize=5.5, textAnchor="middle", fillColor=colors.HexColor("#92400e")))
    nd = spec.site.north_deg if spec.site else 0.0
    g = Group(Polygon([0, 8 * mm, -2.5 * mm, -3 * mm, 0, -1 * mm, 2.5 * mm, -3 * mm], fillColor=colors.black,
                      strokeColor=None),
              String(0, 9 * mm, "N", fontName=FONT_B, fontSize=8, textAnchor="middle"))
    g.translate(Wp * mm - 8 * mm, Hp * mm - 14 * mm)
    g.rotate(-nd)
    d.add(g)
    bar_m = _scale_bar_m(bx1 - bx0)
    L0 = bar_m * 1000 / N * mm
    d.add(Line(4 * mm, 4 * mm, 4 * mm + L0, 4 * mm, strokeColor=colors.black, strokeWidth=1.2))
    d.add(String(4 * mm + L0 + 2, 3 * mm, T(f"{bar_m} m · " + L(scale_key, n=N)), fontName=FONT, fontSize=6))
    return d, N


def site_story(spec: BuildingSpec, model: GeneratedModel, lang: str = "fi") -> list:
    """Suunnitelmaraportin / asemapiirros-PDF:n osio: piirros, rakennustaulukko, rajat ja leima."""
    S = _styles()
    L = pdf_text(lang)
    site = model.site
    if site is None or spec.site is None:
        return []
    drawing, _n = site_plan_drawing(spec, model, lang)
    story: list[Any] = [P(L("site.h"), S["h2"]), P(L("site.stamp"), S["warn"]), P(L("site.disclaimer"), S["small"]),
                        drawing, Spacer(1, 4)]
    yes, no = L("yes"), L("no")

    def yn(v: Optional[bool]) -> str:
        return "–" if v is None else (yes if v else no)

    rows = [L("site.table.head")]
    for b in site.buildings:
        rows.append([b.name, f"{b.footprint_area_m2:.1f}", str(b.floors), f"{b.floor_area_m2:.1f}",
                     yn(b.inside_boundary), yn(b.inside_building_area),
                     fmt(b.boundary_distance.distance_mm) if b.boundary_distance else "–"])
    story.append(_table([[T(c) for c in r] for r in rows], [46 * mm, 20 * mm, 14 * mm, 24 * mm, 24 * mm, 24 * mm,
                                                           28 * mm], font_size=7, align_right_from=1))
    r = spec.site.rules
    lines = [L("site.floor_area", total=f"{site.floor_area_total_m2:.1f}"),
             L("site.method", method=site.floor_area_method)]
    if r.building_rights_m2 is not None:
        lines.append(L("site.rights", rights=f"{r.building_rights_m2:.1f}",
                       source=r.building_rights_source or r.source or "–",
                       pct=f"{site.building_rights_used_pct:.1f}" if site.building_rights_used_pct is not None else "–"))
    for key, v in (("site.rule.min_boundary", r.min_boundary_distance_mm),
                   ("site.rule.min_building", r.min_building_distance_mm),
                   ("site.rule.fire", r.fire_distance_mm), ("site.rule.max_floors", r.max_floors),
                   ("site.rule.max_height", r.max_height_mm)):
        if v is not None:
            lines.append(L(key, v=fmt(v)))
    if r.notes:
        lines.append(L("site.rule.notes", v=r.notes))
    if spec.site.boundary_source:
        lines.append(L("site.boundary_source", v=spec.site.boundary_source))
    story += [Spacer(1, 3)] + [P(x, S["small"]) for x in lines]
    site_issues = [i for i in model.issues if i.code.startswith("SITE_") and i.severity.value == "warning"]
    for i in site_issues:
        story.append(P(f"{L('sev.warning')}: {i.message}", S["small"]))
    return story


def site_plan_pdf(*, project_name: str, version: int, spec: BuildingSpec, model: GeneratedModel,
                  lang: str = "fi") -> bytes:
    L = pdf_text(lang)
    buf = io.BytesIO()
    frame = _Frame(L("site.doc_title", project=project_name, version=version), project_name, version,
                   spec.status.value, L("stamp.design") + " · " + L("site.stamp"), lang=lang)
    doc = _doc(buf, L("site.doc_title", project=project_name, version=version), lang)
    S = _styles()
    story = [P(L("site.doc_title", project=project_name, version=version), S["h1"])] + site_story(spec, model, lang)
    if model.site is None:
        story.append(P(L("site.no_data"), S["body"]))
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()


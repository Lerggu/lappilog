"""Alustava lupapiirustussarja (`permit-drawings.pdf`, CLAUDE.md §10): monisivuinen A3-vaaka-PDF samasta tietomallista.

Sivut: kansilehti ja tunnusluvut, asemapiirros (jos tontti), pohjapiirros (kerroksittain), julkisivut (4 kpl),
leikkaus A–A. Jokaisella sivulla nimiö (projekti, rakennus, piirustuslaji, mittakaava, päiväys, versio/spec_hash,
tarkastusstatus, sivu) ja leima "ALUSTAVA – EI RAKENNUSLUPA-ASIAKIRJA … ei määräystenmukaisuustarkastusta".
Mittakaava valitaan sivukohtaisesti sarjasta 1:50 / 1:100 / 1:200 (isommille kohteille 1:500 …); piirros ei ylitä sivua.

Tunnusluvut (kerrosala, huoneistoala, kokonaisala, tilavuus) ovat LUONNOSLASKENTAA (status simulated); niitä ei väitetä
RT-ohjeen, rakentamismääräyskokoelman tai kaavan mukaisiksi (§14). Ei hintoja eikä sisäisiä kustannuksia.
"""
from __future__ import annotations

import io
import math
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from logengine.geometry.footprint import polygon_area
from logengine.geometry.site import building_outline, compass_vector, to_local
from logengine.model import BuildingSpec, DataStatus, FootprintShape, GeneratedModel, Library, RoofType, WallKind
from reportlab.graphics import renderPDF
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas

from ..i18n import pdf_text
from .pdf import FONT, FONT_B, T, P, _styles, _table, fmt
from .site_plan import site_plan_drawing

PAGE_W, PAGE_H = 420.0, 297.0          # mm (A3 vaaka)
FRAME = 10.0                           # reunan marginaali
TB_H = 34.0                            # nimiön korkeus
CONTENT = (15.0, FRAME + TB_H + 13.0, PAGE_W - 30.0, PAGE_H - FRAME - 6.0 - (FRAME + TB_H + 13.0))   # x, y, w, h
SCALES_PREF = [50, 100, 200]
SCALES_FALLBACK = [500, 1000, 2000, 5000]
RED = colors.HexColor("#b00020")
WALL_EXT = colors.HexColor("#c9a46b")
WALL_INT = colors.HexColor("#e0c99a")
ROOM_FILL = colors.HexColor("#f6f3ec")
CUT_FILL = colors.HexColor("#8b5a2b")
ROOF_FILL = colors.HexColor("#a7a29a")
GREY = colors.HexColor("#666666")
NOMINAL_ROOF_LINE_MM = 150.0           # leikkauksen kattolinjan nimellinen piirtopaksuus (ei rakennemitoitus)


# ------------------------------------------------------------------ tunnusluvut

def compute_stats(spec: BuildingSpec, model: GeneratedModel, lib: Library) -> dict[str, Any]:
    """Luonnoslaskenta (status simulated); None = ei laskettavissa. Ei RT-ohjeen/kaavan mukainen laskelma."""
    outline, approx = building_outline(spec, lib)
    footprint = polygon_area(outline) / 1e6 if outline else None
    floors = max(1, len(spec.floors))
    floor_area = footprint * floors if footprint is not None else None
    flat = sum(r.area_m2 for r in model.rooms) if model.rooms else None
    terrace = sum(t.area_m2 for t in model.terraces) if model.terraces else 0.0
    gross = (floor_area + terrace) if floor_area is not None else None
    ext_tops = [w.top_z_mm for w in model.walls]
    volume: Optional[float] = None
    roof = model.roof
    simple = (spec.footprint is None or spec.footprint.shape == FootprintShape.rectangle) and not spec.roof.wings
    if footprint is not None and ext_tops:
        base = roof.base_z_mm if roof is not None else max(ext_tops)
        if roof is None or roof.type == RoofType.flat:
            volume = footprint * base / 1000.0
        elif simple and roof.type in (RoofType.gable, RoofType.shed):
            volume = footprint * (base + max(0.0, roof.ridge_z_mm - base) / 2.0) / 1000.0
        # muut kattomuodot: tilavuutta ei lasketa (None)
    r2 = lambda v: None if v is None else round(v, 2)  # noqa: E731
    return {"footprint_m2": r2(footprint), "footprint_approximate": bool(approx), "floors": floors,
            "floor_area_m2": r2(floor_area), "flat_area_m2": r2(flat), "terrace_m2": r2(terrace),
            "gross_area_m2": r2(gross), "volume_m3": r2(volume), "status": "simulated",
            "method": "draft: outer faces of exterior walls x floors; not RT/regulation/zoning compliant"}


def _eff_text(model: GeneratedModel, L: Callable[..., str]) -> str:
    sts = {w.effective_course_height_status.value for w in model.walls}
    if sts <= {"simulated"}:
        return L("permit.eff.simulated")
    return L("permit.eff.other", status=", ".join(sorted(sts)) or "–")


# ------------------------------------------------------------------ piirtoapurit

def fit_scale(w_mm: float, h_mm: float, avail_w: float, avail_h: float) -> int:
    for n in SCALES_PREF + SCALES_FALLBACK:
        if w_mm / n <= avail_w and h_mm / n <= avail_h:
            return n
    return SCALES_FALLBACK[-1]


def _txt(c, x: float, y: float, s: str, size: float = 7, *, bold: bool = False, anchor: str = "l", color=colors.black,
         rot: float = 0.0) -> None:
    """Teksti paperi-mm-koordinaateissa."""
    c.saveState()
    c.setFillColor(color)
    c.setFont(FONT_B if bold else FONT, size)
    c.translate(x * mm, y * mm)
    if rot:
        c.rotate(rot)
    s = T(s)
    if anchor == "c":
        c.drawCentredString(0, 0, s)
    elif anchor == "r":
        c.drawRightString(0, 0, s)
    else:
        c.drawString(0, 0, s)
    c.restoreState()


def _line(c, x0: float, y0: float, x1: float, y1: float, w: float = 0.25, color=colors.black, dash=None) -> None:
    c.saveState()
    c.setStrokeColor(color)
    c.setLineWidth(w)
    if dash:
        c.setDash(*dash)
    c.line(x0 * mm, y0 * mm, x1 * mm, y1 * mm)
    c.restoreState()


def _poly(c, pts: list[tuple[float, float]], *, fill=None, stroke=colors.black, w: float = 0.3, dash=None,
          close: bool = True) -> None:
    if len(pts) < 2:
        return
    c.saveState()
    p = c.beginPath()
    p.moveTo(pts[0][0] * mm, pts[0][1] * mm)
    for x, y in pts[1:]:
        p.lineTo(x * mm, y * mm)
    if close:
        p.close()
    if fill is not None:
        c.setFillColor(fill)
    if stroke is not None:
        c.setStrokeColor(stroke)
        c.setLineWidth(w)
    if dash:
        c.setDash(*dash)
    c.drawPath(p, stroke=1 if stroke is not None else 0, fill=1 if fill is not None else 0)
    c.restoreState()


def _mfmt(z_mm: float) -> str:
    return f"{z_mm / 1000.0:+.3f}".replace(".", ",")


def _north_arrow(c, x: float, y: float, rot_deg: float, size: float = 14.0) -> None:
    """Pohjoisnuoli paperi-mm: kärki osoittaa pohjoiseen; rot_deg = pohjoisen suunta myötäpäivään sivun ylös-suunnasta."""
    c.saveState()
    c.translate(x * mm, y * mm)
    c.rotate(-rot_deg)
    p = c.beginPath()
    s = size * mm
    p.moveTo(0, s)
    p.lineTo(-0.25 * s, -0.3 * s)
    p.lineTo(0, -0.1 * s)
    p.lineTo(0.25 * s, -0.3 * s)
    p.close()
    c.setFillColor(colors.black)
    c.drawPath(p, stroke=0, fill=1)
    c.setFont(FONT_B, 9)
    c.drawCentredString(0, s + 2 * mm, "N")
    c.restoreState()


def _scale_bar(c, x: float, y: float, N: int) -> None:
    """Mittajana (paperi-mm); pituus 1/2/5/10 m niin, että se mahtuu sivupalkkiin (≤ 55 mm)."""
    bar_m = next((m for m in (10, 5, 2, 1) if m * 1000.0 / N <= 55.0), 1)
    L = bar_m * 1000.0 / N
    for i in range(4):
        _poly(c, [(x + i * L / 4, y), (x + (i + 1) * L / 4, y), (x + (i + 1) * L / 4, y + 1.6), (x + i * L / 4, y + 1.6)],
              fill=colors.black if i % 2 == 0 else colors.white, w=0.3)
    _txt(c, x, y + 2.6, "0", 6)
    _txt(c, x + L, y + 2.6, f"{bar_m} m", 6, anchor="c")


# ------------------------------------------------------------------ nimiö ja kehys

class _Sheets:
    def __init__(self, c, spec: BuildingSpec, model: GeneratedModel, project_name: str, version: int, date: str,
                 L: Callable[..., str]):
        self.c, self.spec, self.model, self.pn, self.version, self.date, self.L = c, spec, model, project_name, \
            version, date, L
        self.total = 0
        self.lang = "fi"
        # leimat: oletus lupapiirustussarjan leima; seinäpiirustukset (wall_drawings.py) asettavat omansa
        self.stamp1: Optional[str] = None
        self.stamp2: Optional[str] = None
        self.stamp_color = RED

    def frame(self, kind_title: str, scale_label: str, index: int) -> None:
        c, L = self.c, self.L
        x0, y0, x1, y1 = FRAME, FRAME, PAGE_W - FRAME, PAGE_H - FRAME
        _poly(c, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], w=0.8)
        # nimiö: kaksi riviä
        tb_top = y0 + TB_H
        _line(c, x0, tb_top, x1, tb_top, 0.8)
        mid = y0 + TB_H / 2
        _line(c, x0, mid, x1, mid, 0.4)
        top_cells = [(x0, 120, L("permit.tb.project"), self.pn), (x0 + 120, 100, L("permit.tb.building"), self.spec.name),
                     (x0 + 220, x1 - x0 - 220, L("permit.tb.type"), kind_title)]
        for i, (cx, w, lab, val) in enumerate(top_cells):
            if i:
                _line(c, cx, mid, cx, tb_top, 0.4)
            _txt(c, cx + 1.5, tb_top - 4, lab, 6, color=GREY)
            _txt(c, cx + 1.5, mid + 3, val, 12 if i == 2 else 9.5, bold=True)
        sh = self.spec.status.value
        st = L("status." + sh)
        short = self.model.spec_hash[:8]
        bot = [(x0, 50, L("permit.tb.scale"), scale_label), (x0 + 50, 40, L("permit.tb.date"), self.date),
               (x0 + 90, 70, L("permit.tb.version"), f"v{self.version} · {short}"),
               (x0 + 160, 110, L("permit.tb.status"), f"{st} · {L('permit.unreviewed')}"),
               (x0 + 270, 40, L("permit.tb.sheet"), f"{index} / {self.total}"),
               (x0 + 310, x1 - x0 - 310, L("permit.tb.author"), L("permit.author_value"))]
        for i, (cx, w, lab, val) in enumerate(bot):
            if i:
                _line(c, cx, y0, cx, mid, 0.4)
            _txt(c, cx + 1.5, mid - 4, lab, 6, color=GREY)
            _txt(c, cx + 1.5, y0 + 3, val, 8.5, bold=True)
        # leima nimiön yläpuolella (aina näkyvissä jokaisella sivulla)
        _txt(c, x0 + 3, tb_top + 7.5, self.stamp1 or L("permit.stamp"), 11, bold=True, color=self.stamp_color)
        _txt(c, x0 + 3, tb_top + 2.5, self.stamp2 or L("permit.stamp2"), 7, bold=True, color=self.stamp_color)

    def title(self, text: str, x: float, y: float, N: Optional[int]) -> None:
        _txt(self.c, x, y, text + (f"  {self.L('permit.scale_short', n=N)}" if N else ""), 10, bold=True)


# ------------------------------------------------------------------ pohjapiirros

def _wall_quad(w, t: float, ext: float = 0.0) -> list[tuple[float, float]]:
    dx, dy = w.end.x - w.start.x, w.end.y - w.start.y
    ln = math.hypot(dx, dy) or 1.0
    ux, uy = dx / ln, dy / ln
    nx, ny = -uy, ux
    a = (w.start.x - ux * ext, w.start.y - uy * ext)
    b = (w.end.x + ux * ext, w.end.y + uy * ext)
    return [(a[0] + nx * t / 2, a[1] + ny * t / 2), (b[0] + nx * t / 2, b[1] + ny * t / 2),
            (b[0] - nx * t / 2, b[1] - ny * t / 2), (a[0] - nx * t / 2, a[1] - ny * t / 2)]


def _chain_h(c, X: Callable[[float], float], xs: list[float], y: float, ref_y: float, label: bool = True) -> None:
    xs = sorted({round(v, 1) for v in xs})
    if len(xs) < 2:
        return
    _line(c, X(xs[0]), y, X(xs[-1]), y, 0.3)
    for x in xs:
        _line(c, X(x), ref_y, X(x), y + (1.5 if y > ref_y else -1.5), 0.15, GREY, (1, 1))
        _line(c, X(x) - 1.2, y - 1.2, X(x) + 1.2, y + 1.2, 0.5)
    for a, b in zip(xs, xs[1:]):
        wpx = X(b) - X(a)
        s = fmt(b - a)
        if wpx > len(s) * 2.2 + 1:
            _txt(c, (X(a) + X(b)) / 2, y + 1.2, s, 6.5, anchor="c")
        elif label:
            _txt(c, (X(a) + X(b)) / 2 + 1.0, y + 1.0, s, 6, anchor="l", rot=90)


def _chain_v(c, Y: Callable[[float], float], ys: list[float], x: float, ref_x: float) -> None:
    ys = sorted({round(v, 1) for v in ys})
    if len(ys) < 2:
        return
    _line(c, x, Y(ys[0]), x, Y(ys[-1]), 0.3)
    for y in ys:
        _line(c, ref_x, Y(y), x + (1.5 if x > ref_x else -1.5), Y(y), 0.15, GREY, (1, 1))
        _line(c, x - 1.2, Y(y) - 1.2, x + 1.2, Y(y) + 1.2, 0.5)
    for a, b in zip(ys, ys[1:]):
        hpx = Y(b) - Y(a)
        s = fmt(b - a)
        if hpx > len(s) * 2.2 + 1:
            _txt(c, x - 1.2, (Y(a) + Y(b)) / 2, s, 6.5, anchor="c", rot=90)
        else:
            _txt(c, x - 1.2, (Y(a) + Y(b)) / 2 - 1.0, s, 6, anchor="c", rot=90)


def draw_plan(sh: _Sheets, fl: Any, floor_index: int, lib: Library, th: dict[str, float]) -> Optional[int]:
    c, L, model, spec = sh.c, sh.L, sh.model, sh.spec
    cx0, cy0, cw, ch = CONTENT
    walls = fl.walls
    if not walls:
        _txt(c, cx0, cy0 + ch - 12, L("permit.plan.no_floor"), 10)
        return None
    xs: list[float] = []
    ys: list[float] = []
    for w in walls:
        t = th.get(w.profile_id, 200.0)
        for px, py in _wall_quad(w, t, t / 2):
            xs.append(px)
            ys.append(py)
    for tr in spec.terraces:
        xs += [p.x for p in tr.polygon]
        ys += [p.y for p in tr.polygon]
    bx0, bx1, by0, by1 = min(xs), max(xs), min(ys), max(ys)
    side_w = 92.0                                  # oikea sarake: aukko- ja huoneluettelo, pohjoisnuoli
    margin = 26.0
    N = fit_scale(bx1 - bx0, by1 - by0, cw - side_w - 2 * margin, ch - 12 - 2 * margin)
    ox = cx0 + margin + (cw - side_w - 2 * margin - (bx1 - bx0) / N) / 2
    oy = cy0 + margin + (ch - 12 - 2 * margin - (by1 - by0) / N) / 2

    def X(x: float) -> float:
        return ox + (x - bx0) / N

    def Y(y: float) -> float:
        return oy + (y - by0) / N

    fl_floors = len(spec.floors)
    sh.title(L("permit.d.plan", n=floor_index + 1) if fl_floors > 1 else L("permit.d.plan", n=1), cx0, cy0 + ch - 4, N)
    rooms = {r.room_id: r for r in model.rooms}
    # huoneet
    for r in fl.rooms:
        if len(r.polygon) >= 3:
            _poly(c, [(X(p.x), Y(p.y)) for p in r.polygon], fill=ROOM_FILL, stroke=None)
    # terassit
    tres = {t.terrace_id: t for t in model.terraces}
    for tr in spec.terraces:
        _poly(c, [(X(p.x), Y(p.y)) for p in tr.polygon], fill=colors.HexColor("#f6efe2"),
              stroke=colors.HexColor("#8a6d3b"), w=0.3, dash=(3, 2))
        if tr.id in tres and len(tr.polygon) >= 3:
            mx = sum(p.x for p in tr.polygon) / len(tr.polygon)
            my = sum(p.y for p in tr.polygon) / len(tr.polygon)
            _txt(c, X(mx), Y(my), L("permit.plan.terrace_area", a=fmt(tres[tr.id].area_m2, 1)), 6.5, anchor="c")
    # seinät
    for w in walls:
        t = th.get(w.profile_id, 200.0)
        ext = w.kind == WallKind.exterior
        _poly(c, [(X(px), Y(py)) for px, py in _wall_quad(w, t, t / 2)], fill=WALL_EXT if ext else WALL_INT, w=0.35)
    # aukot
    by_id = {w.id: w for w in walls}
    sched: list[list[str]] = []
    for o in fl.openings:
        w = by_id.get(o.wall_id)
        if w is None:
            continue
        t = th.get(w.profile_id, 200.0)
        ln = math.hypot(w.end.x - w.start.x, w.end.y - w.start.y) or 1.0
        ux, uy = (w.end.x - w.start.x) / ln, (w.end.y - w.start.y) / ln
        nx, ny = -uy, ux
        ax, ay = w.start.x + ux * o.offset_mm, w.start.y + uy * o.offset_mm
        bx, by = ax + ux * o.width_mm, ay + uy * o.width_mm
        gap = [(ax + nx * t / 2, ay + ny * t / 2), (bx + nx * t / 2, by + ny * t / 2),
               (bx - nx * t / 2, by - ny * t / 2), (ax - nx * t / 2, ay - ny * t / 2)]
        _poly(c, [(X(px), Y(py)) for px, py in gap], fill=colors.white, w=0.3)
        if o.kind.value == "window":
            for k in (-0.25, 0.0, 0.25):
                _line(c, X(ax + nx * t * k), Y(ay + ny * t * k), X(bx + nx * t * k), Y(by + ny * t * k), 0.3,
                      colors.HexColor("#1f5fa8"))
        else:
            _line(c, X(ax), Y(ay), X(ax + nx * o.width_mm), Y(ay + ny * o.width_mm), 0.3, GREY)
            ang = math.degrees(math.atan2(uy, ux))
            rr = o.width_mm / N
            c.saveState()
            c.setStrokeColor(GREY)
            c.setLineWidth(0.25)
            c.wedge((X(ax) - rr) * mm, (Y(ay) - rr) * mm, (X(ax) + rr) * mm, (Y(ay) + rr) * mm, ang, 90, stroke=1, fill=0)
            c.restoreState()
        mx, my = (ax + bx) / 2, (ay + by) / 2
        _txt(c, X(mx), Y(my) - 1.0, o.id, 5.5, bold=True, anchor="c", color=colors.HexColor("#1f5fa8"))
        sched.append([o.id, L("permit.kind." + o.kind.value), f"{fmt(o.width_mm)} × {fmt(o.height_mm)}",
                      fmt(o.sill_mm), o.wall_id, o.product_ref or "–"])
    # kalusteet (sauna ym.) ääriviivoina
    for fx in model.fixtures:
        if fx.floor_id == fl.id and len(fx.footprint) >= 3:
            _poly(c, [(X(p.x), Y(p.y)) for p in fx.footprint], fill=colors.HexColor("#e4e4e4"), stroke=GREY, w=0.25)
    # huonetekstit
    for r in fl.rooms:
        if len(r.polygon) < 3:
            continue
        mx = sum(p.x for p in r.polygon) / len(r.polygon)
        my = sum(p.y for p in r.polygon) / len(r.polygon)
        _txt(c, X(mx), Y(my) + 1.5, r.name, 7.5, bold=True, anchor="c")
        res = rooms.get(r.id)
        if res is not None:
            _txt(c, X(mx), Y(my) - 2.5, f"{fmt(res.area_m2, 1)} m²", 7, anchor="c")
    # mittaketjut (suorakulmaiset seinät)
    ext_walls = [w for w in walls if w.kind == WallKind.exterior] or walls
    ex0 = min(min(w.start.x, w.end.x) - th.get(w.profile_id, 200.0) / 2 for w in ext_walls)
    ex1 = max(max(w.start.x, w.end.x) + th.get(w.profile_id, 200.0) / 2 for w in ext_walls)
    ey0 = min(min(w.start.y, w.end.y) - th.get(w.profile_id, 200.0) / 2 for w in ext_walls)
    ey1 = max(max(w.start.y, w.end.y) + th.get(w.profile_id, 200.0) / 2 for w in ext_walls)

    def horiz(w) -> bool:
        return abs(w.start.y - w.end.y) < 1.0

    def vert(w) -> bool:
        return abs(w.start.x - w.end.x) < 1.0

    def open_edges_h(w) -> list[float]:
        out = []
        for o in fl.openings:
            if o.wall_id == w.id:
                sgn = 1.0 if w.end.x >= w.start.x else -1.0
                a = w.start.x + sgn * o.offset_mm
                out += [a, a + sgn * o.width_mm]
        return out

    def open_edges_v(w) -> list[float]:
        out = []
        for o in fl.openings:
            if o.wall_id == w.id:
                sgn = 1.0 if w.end.y >= w.start.y else -1.0
                a = w.start.y + sgn * o.offset_mm
                out += [a, a + sgn * o.width_mm]
        return out

    def side_h(yc: float) -> list[float]:
        pts = [ex0, ex1]
        for w in ext_walls:
            if horiz(w) and abs(w.start.y - yc) < 2.0:
                pts += open_edges_h(w)
        for w in walls:
            if vert(w) and w.kind != WallKind.exterior and (abs(min(w.start.y, w.end.y) - yc) < 3 or
                                                            abs(max(w.start.y, w.end.y) - yc) < 3):
                pts.append(w.start.x)
        return pts

    def side_v(xc: float) -> list[float]:
        pts = [ey0, ey1]
        for w in ext_walls:
            if vert(w) and abs(w.start.x - xc) < 2.0:
                pts += open_edges_v(w)
        for w in walls:
            if horiz(w) and w.kind != WallKind.exterior and (abs(min(w.start.x, w.end.x) - xc) < 3 or
                                                             abs(max(w.start.x, w.end.x) - xc) < 3):
                pts.append(w.start.y)
        return pts

    rect_like = all(horiz(w) or vert(w) for w in walls)
    if rect_like:
        t0 = th.get(ext_walls[0].profile_id, 200.0) / 2
        ys_bottom = min(w.start.y for w in ext_walls if horiz(w)) if any(horiz(w) for w in ext_walls) else None
        ys_top = max(w.start.y for w in ext_walls if horiz(w)) if any(horiz(w) for w in ext_walls) else None
        xs_left = min(w.start.x for w in ext_walls if vert(w)) if any(vert(w) for w in ext_walls) else None
        xs_right = max(w.start.x for w in ext_walls if vert(w)) if any(vert(w) for w in ext_walls) else None
        if ys_bottom is not None:
            _chain_h(c, X, side_h(ys_bottom), Y(by0) - 10, Y(ey0))
            _chain_h(c, X, [ex0, ex1], Y(by0) - 20, Y(ey0))
        if ys_top is not None:
            _chain_h(c, X, side_h(ys_top), Y(by1) + 10, Y(ey1))
        if xs_left is not None:
            _chain_v(c, Y, side_v(xs_left), X(bx0) - 10, X(ex0))
            _chain_v(c, Y, [ey0, ey1], X(bx0) - 20, X(ex0))
        if xs_right is not None:
            _chain_v(c, Y, side_v(xs_right), X(bx1) + 10, X(ex1))
        _ = t0
    else:
        _chain_h(c, X, [ex0, ex1], Y(by0) - 10, Y(ey0))
        _chain_v(c, Y, [ey0, ey1], X(bx0) - 10, X(ex0))
    # pohjoisnuoli, mittajana
    north = spec.site.north_deg if spec.site is not None else 0.0
    rot = spec.site.placement.rotation_deg if spec.site is not None else 0.0
    sx = cx0 + cw - side_w + 8
    _north_arrow(c, sx + 8, cy0 + ch - 24, north + rot if spec.site is not None else 0.0)
    _scale_bar(c, sx + 22, cy0 + ch - 20, N)
    _txt(c, sx + 22, cy0 + ch - 14, L("permit.plan.axis_dims"), 5.5, color=GREY)
    # luettelot
    y_cur = cy0 + ch - 34
    S = _styles()
    if sched:
        rows = [[T(L("permit.col.id")), T(L("permit.col.kind")), T(L("permit.col.size")), T(L("permit.col.sill")),
                 T(L("permit.col.wall")), "ref"]] + [[T(x) for x in r] for r in sched]
        t = _table(rows, [10 * mm, 12 * mm, 24 * mm, 12 * mm, 10 * mm, 20 * mm], font_size=5.5)
        w_, h_ = t.wrap(side_w * mm, 1000)
        t.drawOn(c, (sx - 8) * mm, y_cur * mm - h_)
        y_cur -= h_ / mm + 6
    room_rows = []
    for r in fl.rooms:
        res = rooms.get(r.id)
        room_rows.append([T(r.name), T(r.function or "–"), fmt(res.area_m2, 1) if res else "–"])
    if room_rows:
        tot = sum(rooms[r.id].area_m2 for r in fl.rooms if r.id in rooms)
        room_rows.append([T(L("permit.area.flat")), "", fmt(tot, 1)])
        rows = [[T(L("permit.col.room")), T(L("permit.col.use")), "m²"]] + room_rows
        t = _table(rows, [34 * mm, 24 * mm, 14 * mm], font_size=6.5, align_right_from=2)
        w_, h_ = t.wrap(side_w * mm, 1000)
        t.drawOn(c, (sx - 8) * mm, y_cur * mm - h_)
    return N


# ------------------------------------------------------------------ julkisivut ja leikkaus

class _View:
    """Katsoja pisteessä +n (rakennuksen paikallinen koordinaatisto) katsoo suuntaan −n. u = oikea käsi, z ylös."""

    def __init__(self, n: tuple[float, float]):
        ln = math.hypot(*n) or 1.0
        self.n = (n[0] / ln, n[1] / ln)

    def u(self, x: float, y: float) -> float:
        return -self.n[1] * x + self.n[0] * y

    def d(self, x: float, y: float) -> float:
        return self.n[0] * x + self.n[1] * y


class _Items:
    def __init__(self) -> None:
        self.walls: list[dict[str, Any]] = []
        self.cut: list[tuple[float, float, float, float]] = []       # leikatut hirsipoikkileikkaukset (u0,u1,z0,z1)
        self.roof: list[dict[str, Any]] = []
        self.roof_cut: list[tuple[tuple[float, float], tuple[float, float]]] = []
        self.members: list[dict[str, Any]] = []
        self.terraces: list[dict[str, Any]] = []

    def extent(self) -> tuple[float, float, float]:
        us: list[float] = []
        zm = 0.0
        for w in self.walls:
            for r in w["rects"] + w["openings"]:
                us += [r[0], r[1]]
                zm = max(zm, r[3])
        for r in self.cut:
            us += [r[0], r[1]]
            zm = max(zm, r[3])
        for rp in self.roof:
            for u, z in rp["pts"]:
                us.append(u)
                zm = max(zm, z)
        for a, b in self.roof_cut:
            us += [a[0], b[0]]
            zm = max(zm, a[1], b[1])
        for t in self.terraces:
            us += [t["rect"][0], t["rect"][1]]
        for m in self.members:
            for u, z in m["pts"]:
                us.append(u)
                zm = max(zm, z)
        if not us:
            return 0.0, 1000.0, 1000.0
        return min(us), max(us), zm


def _log_corners(lg: Any, half: float) -> list[tuple[float, float]]:
    d = lg.direction
    nx, ny = -d.y, d.x
    ox, oy = lg.origin.x, lg.origin.y
    ex, ey = ox + d.x * lg.length_mm, oy + d.y * lg.length_mm
    return [(ox + nx * half, oy + ny * half), (ox - nx * half, oy - ny * half),
            (ex + nx * half, ey + ny * half), (ex - nx * half, ey - ny * half)]


def collect_items(spec: BuildingSpec, model: GeneratedModel, lib: Library, view: _View,
                  d_cut: Optional[float] = None) -> _Items:
    """Julkisivu (d_cut None) tai leikkaus (d_cut = leikkaustason syvyyskoordinaatti; näkyvä puoli d < d_cut)."""
    it = _Items()
    th = {p.id: p.width_mm for p in lib.profiles}
    logs_by_wall: dict[tuple[str, str], list[Any]] = {}
    for lg in model.logs:
        logs_by_wall.setdefault((lg.floor_id, lg.wall_id), []).append(lg)
    for fl in spec.floors:
        for w in fl.walls:
            t = th.get(w.profile_id, 200.0)
            logs = logs_by_wall.get((fl.id, w.id), [])
            ds, de = view.d(w.start.x, w.start.y), view.d(w.end.x, w.end.y)
            across = abs(ds - de) > t          # seinä leikkaustasoa vasten kohtisuorassa
            cut_wall = d_cut is not None and across and min(ds, de) - t / 2 < d_cut < max(ds, de) + t / 2
            if d_cut is not None:
                if cut_wall:
                    for lg in logs:
                        a, b = view.d(lg.origin.x, lg.origin.y), view.d(lg.origin.x + lg.direction.x * lg.length_mm,
                                                                         lg.origin.y + lg.direction.y * lg.length_mm)
                        if min(a, b) <= d_cut <= max(a, b):
                            half = (th.get(lg.profile_id, t)) / 2
                            uc = view.u(lg.origin.x, lg.origin.y)
                            it.cut.append((uc - half, uc + half, lg.origin.z, lg.origin.z + lg.height_mm))
                    continue
                if (ds + de) / 2 >= d_cut:      # tason edessä: poistettu
                    continue
            rects = []
            for lg in logs:
                us = [view.u(px, py) for px, py in _log_corners(lg, th.get(lg.profile_id, t) / 2)]
                rects.append((min(us), max(us), lg.origin.z, lg.origin.z + lg.height_mm))
            ops = []
            for o in fl.openings:
                if o.wall_id != w.id:
                    continue
                ln = math.hypot(w.end.x - w.start.x, w.end.y - w.start.y) or 1.0
                ux, uy = (w.end.x - w.start.x) / ln, (w.end.y - w.start.y) / ln
                ax, ay = w.start.x + ux * o.offset_mm, w.start.y + uy * o.offset_mm
                bx, by = ax + ux * o.width_mm, ay + uy * o.width_mm
                us = [view.u(px, py) for px, py in [(ax - uy * t / 2, ay + ux * t / 2), (ax + uy * t / 2, ay - ux * t / 2),
                                                     (bx - uy * t / 2, by + ux * t / 2), (bx + uy * t / 2, by - ux * t / 2)]]
                ops.append((min(us), max(us), o.sill_mm, o.sill_mm + o.height_mm, o.kind.value, o.id))
            if rects:
                it.walls.append({"depth": (ds + de) / 2, "rects": rects, "openings": ops, "id": w.id,
                                 "ext": w.kind == WallKind.exterior})
    for t in model.terraces:
        if d_cut is not None:
            continue
        x0, y0, x1, y1 = t.bbox[0].x, t.bbox[0].y, t.bbox[1].x, t.bbox[1].y
        us = [view.u(x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
        it.terraces.append({"depth": view.d((x0 + x1) / 2, (y0 + y1) / 2), "rect": (min(us), max(us), t.level_mm - 50.0,
                                                                                  t.level_mm)})
    roof = model.roof
    if roof is not None:
        for pl in roof.planes:
            pts3 = [(p.x, p.y, p.z) for p in pl.polygon]
            if d_cut is None:
                cx = sum(p[0] for p in pts3) / len(pts3)
                cy = sum(p[1] for p in pts3) / len(pts3)
                it.roof.append({"depth": view.d(cx, cy), "pts": [(view.u(p[0], p[1]), p[2]) for p in pts3]})
            else:
                hits: list[tuple[float, float]] = []
                for i, p in enumerate(pts3):
                    q = pts3[(i + 1) % len(pts3)]
                    dp, dq = view.d(p[0], p[1]) - d_cut, view.d(q[0], q[1]) - d_cut
                    if dp == 0 and dq == 0:
                        hits += [(view.u(p[0], p[1]), p[2]), (view.u(q[0], q[1]), q[2])]
                    elif dp * dq <= 0 and dp != dq:
                        s = dp / (dp - dq)
                        x, y, z = p[0] + (q[0] - p[0]) * s, p[1] + (q[1] - p[1]) * s, p[2] + (q[2] - p[2]) * s
                        hits.append((view.u(x, y), z))
                if len(hits) >= 2:
                    hits.sort()
                    it.roof_cut.append((hits[0], hits[-1]))
    if d_cut is not None and model.structure is not None:
        beyond: list[tuple[float, dict[str, Any]]] = []
        for m in model.structure.members:
            pts3 = [(p.x, p.y, p.z) for p in (m.outline + list(reversed(m.bottom_chord)) if m.kind == "truss" and m.outline
                                                else [m.start, m.end])]
            ds_ = [view.d(p[0], p[1]) for p in pts3]
            if not ds_ or min(ds_) > d_cut:
                continue
            if m.kind == "truss":
                dm = max(ds_)
                if dm <= d_cut:
                    beyond.append((dm, {"pts": [(view.u(p[0], p[1]), p[2]) for p in pts3], "kind": "truss"}))
            elif m.kind in ("rafter", "joist", "verge_rafter") and max(ds_) <= d_cut:
                beyond.append((max(ds_), {"pts": _member_quad(m, view), "kind": m.kind}))
            elif min(ds_) <= d_cut <= max(ds_) or m.kind in ("column", "beam"):
                if min(ds_) <= d_cut:
                    it.members.append({"pts": _member_quad(m, view), "kind": m.kind, "cut": True})
        if beyond:
            near = max(b[0] for b in beyond)
            for dm, m in beyond:
                if dm >= near - 1.0:
                    m["cut"] = False
                    it.members.append(m)
    it.walls.sort(key=lambda w: w["depth"])
    it.terraces.sort(key=lambda w: w["depth"])
    it.roof.sort(key=lambda r: r["depth"])
    return it


def _member_quad(m: Any, view: _View) -> list[tuple[float, float]]:
    a, b = m.start, m.end
    upz = m.up.z
    upu = view.u(m.up.x, m.up.y)
    h = m.render_height_mm / 2.0
    ua, ub = view.u(a.x, a.y), view.u(b.x, b.y)
    return [(ua - upu * h, a.z - upz * h), (ub - upu * h, b.z - upz * h), (ub + upu * h, b.z + upz * h),
            (ua + upu * h, a.z + upz * h)]


def draw_projection(sh: _Sheets, it: _Items, ox: float, oy: float, N: int, u0: float, *, z_levels: list[tuple[float, str]],
                    section: bool = False) -> None:
    """Piirtää elementit: (ox, oy) = paperi-mm-piste, jossa u = u0 ja z = 0."""
    c = sh.c

    def P_(u: float, z: float) -> tuple[float, float]:
        return ox + (u - u0) / N, oy + z / N

    def rect(r, fill, stroke=colors.black, w=0.2) -> None:
        a, b = P_(r[0], r[2]), P_(r[1], r[3])
        _poly(c, [a, (b[0], a[1]), b, (a[0], b[1])], fill=fill, stroke=stroke, w=w)

    for t in it.terraces:
        rect(t["rect"], colors.HexColor("#d9c7a3"), w=0.2)
    for w in it.walls:
        fill = colors.HexColor("#ead7b0") if w["ext"] else colors.HexColor("#f0e6cf")
        for r in w["rects"]:
            rect(r, fill, w=0.12)
        for r in w["openings"]:
            a, b = P_(r[0], r[2]), P_(r[1], r[3])
            _poly(c, [a, (b[0], a[1]), b, (a[0], b[1])], fill=colors.white, w=0.3)
            if r[4] == "window":
                _line(c, (a[0] + b[0]) / 2, a[1], (a[0] + b[0]) / 2, b[1], 0.25, colors.HexColor("#1f5fa8"))
                _line(c, a[0], (a[1] + b[1]) / 2, b[0], (a[1] + b[1]) / 2, 0.25, colors.HexColor("#1f5fa8"))
            else:
                _line(c, a[0], a[1], b[0], (a[1] + b[1]) / 2 + (b[1] - a[1]) / 2, 0.2, GREY)
                _line(c, b[0], a[1], a[0], b[1], 0.2, GREY)
            if (b[0] - a[0]) > 6:
                _txt(c, (a[0] + b[0]) / 2, b[1] + 0.8, r[5], 5, anchor="c", color=colors.HexColor("#1f5fa8"))
    for r in it.cut:
        rect(r, CUT_FILL, w=0.15)
    for m in it.members:
        pts = [P_(u, z) for u, z in m["pts"]]
        if m["kind"] == "truss":
            _poly(c, pts, fill=None, stroke=colors.HexColor("#5a4630"), w=0.35)
        else:
            _poly(c, pts, fill=CUT_FILL if m.get("cut") else colors.HexColor("#cdb48b"), w=0.2)
    for rp in it.roof:
        pts = [P_(u, z) for u, z in rp["pts"]]
        _poly(c, pts, fill=ROOF_FILL, stroke=colors.HexColor("#333333"), w=0.35)
    for a, b in it.roof_cut:
        pa, pb = P_(*a), P_(*b)
        _line(c, pa[0], pa[1], pb[0], pb[1], max(0.5, NOMINAL_ROOF_LINE_MM / N), colors.HexColor("#333333"))
    # maanpinta z = 0
    us, ue, _zm = it.extent()
    g0, g1 = P_(us - 800, 0), P_(ue + 800, 0)
    _line(c, g0[0], g0[1], g1[0], g1[1], 0.8)
    n = int((g1[0] - g0[0]) / 3)
    for i in range(n):
        gx = g0[0] + i * 3
        _line(c, gx, g0[1], gx - 2, g0[1] - 2, 0.15, GREY)
    # korkomerkit oikealla
    xr = P_(ue + 800, 0)[0] + 3
    for z, lab in z_levels:
        y = oy + z / N
        _line(c, xr - 3, y, xr + 1, y, 0.3)
        _poly(c, [(xr, y), (xr + 2, y + 1.5), (xr - 2, y + 1.5)], fill=colors.black, w=0.2)
        _txt(c, xr + 3, y - 0.8, f"{_mfmt(z)}  {lab}", 6.5)


def _levels(model: GeneratedModel, L: Callable[..., str]) -> list[tuple[float, str]]:
    lv: list[tuple[float, str]] = [(0.0, L("permit.level.base"))]
    if model.walls:
        lv.append((max(w.top_z_mm for w in model.walls), L("permit.level.wall")))
    if model.roof is not None:
        lv.append((model.roof.eave_z_mm, L("permit.level.eave")))
        lv.append((model.roof.ridge_z_mm, L("permit.level.ridge")))
    out: list[tuple[float, str]] = []
    for z, lab in sorted(lv):
        if out and abs(out[-1][0] - z) < 1.0:
            continue
        out.append((z, lab))
    return out


def facade_views(spec: BuildingSpec, L: Callable[..., str]) -> list[tuple[str, _View]]:
    if spec.site is not None:
        pl = spec.site.placement
        out = []
        for az, key in ((0, "north"), (90, "east"), (180, "south"), (270, "west")):
            vx, vy = compass_vector(az, spec.site.north_deg)
            lx, ly = to_local((vx, vy), 0.0, 0.0, pl.rotation_deg)
            out.append((L("permit.f." + key), _View((lx, ly))))
        return out
    return [(L("permit.f.front"), _View((0, -1))), (L("permit.f.back"), _View((0, 1))),
            (L("permit.f.end_left"), _View((-1, 0))), (L("permit.f.end_right"), _View((1, 0)))]


def draw_elevations(sh: _Sheets, lib: Library) -> int:
    c, L, spec, model = sh.c, sh.L, sh.spec, sh.model
    cx0, cy0, cw, ch = CONTENT
    views = facade_views(spec, L)
    gap = 8.0
    cell_w, cell_h = (cw - gap) / 2, (ch - gap) / 2
    data = [(name, v, collect_items(spec, model, lib, v)) for name, v in views]
    # yhteinen mittakaava
    ws = [max(e[1] - e[0], 1.0) for _, _, it in data for e in [it.extent()]]
    hs = [e[2] for _, _, it in data for e in [it.extent()]]
    N = fit_scale(max(ws) + 1600, max(hs), cell_w - 70, cell_h - 24)
    levels = _levels(model, L)
    for i, (name, v, it) in enumerate(data):
        col, row = i % 2, i // 2
        x0 = cx0 + col * (cell_w + gap)
        y0 = cy0 + (1 - row) * (cell_h + gap)
        _poly(c, [(x0, y0), (x0 + cell_w, y0), (x0 + cell_w, y0 + cell_h), (x0, y0 + cell_h)], stroke=colors.HexColor("#cccccc"),
              w=0.2)
        sh.title(name, x0 + 2, y0 + cell_h - 6, N)
        us, ue, _z = it.extent()
        ox = x0 + 10 + (cell_w - 70 - (ue - us) / N) / 2
        oy = y0 + 10
        draw_projection(sh, it, ox, oy, N, us, z_levels=levels)
    return N


def _section_depth(spec: BuildingSpec, model: GeneratedModel, lib: Library, view: _View) -> float:
    """Leikkaustason paikka: kohtisuorien seinien aukkojen läpi, ei samansuuntaisten seinien kohdalle."""
    th = {p.id: p.width_mm for p in lib.profiles}
    fl = spec.floors[0]
    ds = []
    spans: list[tuple[float, float]] = []
    blocked: list[tuple[float, float]] = []
    for w in fl.walls:
        t = th.get(w.profile_id, 200.0)
        a, b = view.d(w.start.x, w.start.y), view.d(w.end.x, w.end.y)
        ds += [a, b]
        if abs(a - b) <= t:
            blocked.append((a - t / 2 - 150, a + t / 2 + 150))
        else:
            ln = math.hypot(w.end.x - w.start.x, w.end.y - w.start.y) or 1.0
            for o in fl.openings:
                if o.wall_id == w.id:
                    s0 = a + (b - a) * (o.offset_mm / ln)
                    s1 = a + (b - a) * ((o.offset_mm + o.width_mm) / ln)
                    spans.append((min(s0, s1), max(s0, s1)))
    lo, hi = min(ds), max(ds)
    mid = (lo + hi) / 2
    best, best_key = mid, None
    k = int((hi - lo) / 100)
    for i in range(1, k):
        d = lo + i * 100.0
        if any(a <= d <= b for a, b in blocked) or d < lo + 400 or d > hi - 400:
            continue
        score = sum(1 for a, b in spans if a <= d <= b)
        key = (-score, abs(d - mid))
        if best_key is None or key < best_key:
            best, best_key = d, key
    if best_key is None:
        return mid
    return best


def section_view(spec: BuildingSpec) -> tuple[_View, str]:
    """Leikkaus kohtisuoraan harjaa vasten: harja y → taso y=vakio (katsoja −y:ssä), harja x → taso x=vakio."""
    if spec.roof.ridge_axis == "y":
        return _View((0, -1)), "y"
    return _View((1, 0)), "x"


def draw_section(sh: _Sheets, lib: Library) -> int:
    c, L, spec, model = sh.c, sh.L, sh.spec, sh.model
    cx0, cy0, cw, ch = CONTENT
    view, axis = section_view(spec)
    d_cut = _section_depth(spec, model, lib, view)
    it = collect_items(spec, model, lib, view, d_cut)
    us, ue, zmax = it.extent()
    note_h = 24.0
    N = fit_scale(ue - us + 1600, zmax, cw - 70, ch - note_h - 20)
    ox = cx0 + 12 + (cw - 70 - (ue - us) / N) / 2
    oy = cy0 + note_h + 8
    sh.title(L("permit.d.section"), cx0, cy0 + ch - 4, N)
    draw_projection(sh, it, ox, oy, N, us, z_levels=_levels(model, L), section=True)
    # mitta: leikattujen seinien ulkopinnat
    cut_us = [r[0] for r in it.cut] + [r[1] for r in it.cut]
    if cut_us:
        a, b = min(cut_us), max(cut_us)
        _chain_h(c, lambda u: ox + (u - us) / N, [a, b], oy - 7, oy)
    # leikkausnuolet A–A: tasoviiva sivun reunassa + huomautus
    _txt(c, cx0, cy0 + 14, L("permit.section.note", pos=fmt(d_cut * (view.n[0] + view.n[1])), axis=axis), 7)
    _txt(c, cx0, cy0 + 9, L("permit.levels", eff=_eff_text(model, L)), 7)
    fd = model.foundation
    _txt(c, cx0, cy0 + 4, L("permit.foundation", name=L(f"foundation.{fd.system.value}"), h=fmt(fd.height_mm)) if fd
         else L("permit.no_foundation"), 7)
    return N


# ------------------------------------------------------------------ kansilehti

def draw_cover(sh: _Sheets, lib: Library, sheets: list[tuple[str, str]], stats: dict[str, Any]) -> None:
    c, L, spec, model = sh.c, sh.L, sh.spec, sh.model
    cx0, cy0, cw, ch = CONTENT
    S = _styles()
    _txt(c, cx0, cy0 + ch - 8, L("permit.cover.h"), 20, bold=True)
    _txt(c, cx0, cy0 + ch - 16, f"{sh.pn} · {spec.name} · v{sh.version} · spec {model.spec_hash[:12]} · {sh.date}", 10)
    y = cy0 + ch - 24

    def put(flow, x: float, w: float) -> float:
        nonlocal y
        _w, h = flow.wrap(w * mm, 2000)
        flow.drawOn(c, x * mm, y * mm - h)
        y -= h / mm + 5
        return h

    left_w = 180.0
    _txt(c, cx0, y - 3, L("permit.cover.sheets"), 11, bold=True)
    y -= 6
    rows = [[T(L("permit.col.sheet")), T(L("permit.col.scale"))]] + [[T(a), T(b)] for a, b in sheets]
    put(_table(rows, [130 * mm, 40 * mm], font_size=8), cx0, left_w)
    _txt(c, cx0, y - 3, L("permit.cover.areas"), 11, bold=True)
    y -= 6
    st = L("permit.status.draft")

    def a(v: Optional[float], unit: str, d: int = 1) -> str:
        return f"{fmt(v, d)} {unit}" if v is not None else "–"

    rows = [[T(L("permit.col.name")), T(L("permit.col.value")), T(L("permit.col.method")), T(L("permit.col.status"))],
            [P(L("permit.area.footprint"), S["small"]), a(stats["footprint_m2"], "m²"), P(L("permit.method.footprint"), S["small"]), P(st, S["small"])],
            [P(L("permit.area.floor"), S["small"]), a(stats["floor_area_m2"], "m²"), P(L("permit.method.floor"), S["small"]), P(st, S["small"])],
            [P(L("permit.area.flat"), S["small"]), a(stats["flat_area_m2"], "m²"), P(L("permit.method.flat"), S["small"]), P(st, S["small"])],
            [P(L("permit.area.gross"), S["small"]), a(stats["gross_area_m2"], "m²"), P(L("permit.method.gross"), S["small"]), P(st, S["small"])],
            [P(L("permit.area.volume"), S["small"]), a(stats["volume_m3"], "m³"), P(L("permit.method.volume"), S["small"]), P(st, S["small"])],
            [P(L("permit.area.terrace"), S["small"]), a(stats["terrace_m2"], "m²"), "–", P(st, S["small"])]]
    put(_table(rows, [48 * mm, 22 * mm, 76 * mm, 24 * mm], font_size=7.5), cx0, left_w)
    put(P(L("permit.rt_note"), S["warn"]), cx0, left_w)
    # oikea sarake: rajoitukset, ilmansuunnat, varoitukset
    rx = cx0 + left_w + 12
    rw = cw - left_w - 12
    y = cy0 + ch - 24
    _txt(c, rx, y - 3, L("permit.cover.limits"), 11, bold=True)
    y -= 6
    put(P(L("permit.limits", eff=_eff_text(model, L)), S["body"]), rx, rw)
    if spec.site is not None:
        put(P(L("permit.north_note", n=f"{spec.site.north_deg:g}"), S["small"]), rx, rw)
    else:
        put(P(L("permit.no_north"), S["small"]), rx, rw)
        put(P(L("permit.no_site"), S["small"]), rx, rw)
    warns = [i for i in model.issues if i.severity.value in ("error", "blocks_production", "warning")]
    if warns:
        _txt(c, rx, y - 3, L("permit.issues"), 11, bold=True)
        y -= 6
        seen: set[str] = set()
        rows = []
        for i in warns:
            if i.code in seen:
                continue
            seen.add(i.code)
            rows.append([T(L("sev." + i.severity.value)), P(f"{i.code}: {i.message}", S["small"])])
            if len(rows) >= 12:
                break
        put(_table(rows, [34 * mm, rw * mm - 34 * mm], font_size=7, header=False), rx, rw)


def draw_site(sh: _Sheets) -> Optional[int]:
    c, L, spec, model = sh.c, sh.L, sh.spec, sh.model
    cx0, cy0, cw, ch = CONTENT
    drawing, N = site_plan_drawing(spec, model, sh.lang, max_w_mm=cw - 20, max_h_mm=ch - 30, scales=[50, 100, 200, 500, 1000,
                                                                                                 2000, 5000],
                                   scale_key="permit.scale")
    sh.title(L("permit.d.site"), cx0, cy0 + ch - 4, N)
    w_mm, h_mm = drawing.width / mm, drawing.height / mm
    renderPDF.draw(drawing, c, (cx0 + (cw - w_mm) / 2) * mm, (cy0 + (ch - 10 - h_mm) / 2) * mm)
    site = model.site
    if site is not None:
        _txt(c, cx0, cy0 + 4, L("site.floor_area", total=f"{site.floor_area_total_m2:.1f}") + " · " +
             L("site.method", method=site.floor_area_method), 6.5)
        _txt(c, cx0, cy0 + 9, L("site.stamp") + ". " + L("site.disclaimer"), 6.5, color=RED)
    return N


# ------------------------------------------------------------------ kokonaisuus

def permit_drawings_pdf(*, project_name: str, version: int, spec: BuildingSpec, model: GeneratedModel, lib: Library,
                        lang: str = "fi", date: str = "") -> bytes:
    L = pdf_text(lang)
    date = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    buf = io.BytesIO()
    title = L("permit.doc_title", project=project_name, version=version)
    c = rl_canvas.Canvas(buf, pagesize=landscape(A3), invariant=1, pageCompression=1)
    c.setTitle(T(title))
    c.setAuthor("AI Log Designer")
    c.setSubject(T(L("permit.stamp") + " – " + L("permit.stamp2")))
    sh = _Sheets(c, spec, model, project_name, version, date, L)
    sh.lang = lang
    th = {p.id: float(p.width_mm) for p in lib.profiles}
    stats = compute_stats(spec, model, lib)

    pages: list[tuple[str, Callable[[], Optional[int]]]] = []
    if spec.site is not None and model.site is not None:
        pages.append((L("permit.d.site"), lambda: draw_site(sh)))
    for i, fl in enumerate(spec.floors):
        pages.append((L("permit.d.plan", n=fl.level + 1), (lambda fl=fl, i=i: draw_plan(sh, fl, i, lib, th))))
    pages.append((L("permit.d.elev"), lambda: draw_elevations(sh, lib)))
    pages.append((L("permit.d.section"), lambda: draw_section(sh, lib)))
    sh.total = len(pages) + 1

    # kansilehden piirustusluettelo tarvitsee mittakaavat → piirrä sisältösivut ensin tyhjälle canvasille
    scales: list[str] = []
    probe = io.BytesIO()
    real_c = sh.c
    sh.c = rl_canvas.Canvas(probe, pagesize=landscape(A3), invariant=1)
    for _name, fn in pages:
        n = fn()
        scales.append(L("permit.scale_short", n=n) if n else "–")
        sh.c.showPage()
    sh.c = real_c
    sheets = [(L("permit.d.cover"), "–")] + [(name, sc) for (name, _), sc in zip(pages, scales)]
    draw_cover(sh, lib, sheets, stats)
    sh.frame(L("permit.d.cover"), "–", 1)
    c.showPage()
    for i, ((name, fn), sc) in enumerate(zip(pages, scales)):
        fn()
        sh.frame(name, sc, i + 2)
        c.showPage()
    c.save()
    return buf.getvalue()

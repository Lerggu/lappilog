"""Seinäpiirustukset ja hirsikaaviot (`wall-drawings.pdf`, CLAUDE.md §5 ja §10): jokaiselle seinälle A3-vaakasivu (tai useampi).

Sivu: seinän julkisivu hirsikerroksineen (jokainen hirsi numeroituna samalla numerolla kuin logs.csv / hirsiluettelo),
aukot, liitokset ja nurkat, työstömerkinnät (punaiset), mittaketjut (aukkojen paikat ja seinän pituus), kerroskorkeudet,
mittakaava sekä seinäkohtainen hirsiluettelo (numero, kerta, profiili, pituus, työstöt). Nimiö kuten lupapiirustussarjassa
(projekti, rakennus, seinä, mittakaava, päiväys, versio + spec_hash-lyhenne, tarkastusstatus, sivu x/y).

SUUNNITTELUVIENTI (ei §9-valmistustiedosto): ei vaadi tuotantovapautusta, mutta leimataan "LUONNOS – ei valmistuspiirustus",
kun tuotanto on estetty tai arvot ovat simuloituja. Geometria on alustava suorakulmainen hirsigeometria (CLAUDE.md §5).
Malli luetaan puolustavasti (getattr/get): moottorin uudet kentät eivät saa kaataa vientiä. Deterministinen (invariant=1).
"""
from __future__ import annotations

import io
import math
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from logengine.model import BuildingSpec, GeneratedModel, Library
from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as rl_canvas

from ..i18n import pdf_text
from .pdf import FONT, FONT_B, T, fmt
from .permit_drawings import CONTENT, GREY, RED, _Sheets, _line, _poly, _scale_bar, _txt

SCALES = [20, 25, 50, 75, 100, 150, 200, 500]
TABLE_W = 128.0                      # seinäkohtaisen hirsiluettelon leveys (mm)
ROW_H = 4.3                          # luettelon rivikorkeus (mm)
COLS = [("wall.col.no", 10.0, "r"), ("wall.col.course", 10.0, "r"), ("wall.col.profile", 18.0, "l"),
        ("wall.col.length", 19.0, "r"), ("wall.col.mach", 71.0, "l")]
LOG_FILL = (colors.HexColor("#ead7b0"), colors.HexColor("#dcc391"))
MACH_RED = colors.HexColor("#c62828")
OPEN_BLUE = colors.HexColor("#1565c0")
MACH_SKIP = {"opening_cut", "gable_cut", "end_cut"}    # näkyvät jo muodossa (aukon reuna, viisto, pää)


def _fit(text: str, width_mm: float, size: float, bold: bool = False) -> str:
    """Katkaisee tekstin leveyteen (mm); lisää … jos katkaistu."""
    f = FONT_B if bold else FONT
    text = T(text)
    if stringWidth(text, f, size) <= width_mm * mm:
        return text
    while text and stringWidth(text + "…", f, size) > width_mm * mm:
        text = text[:-1]
    return text + "…"


def _log_poly(lg: Any) -> list[tuple[float, float]]:
    """Hirren ääriviiva seinän tasossa (x = seinän akselilla mm, z mm)."""
    x0 = float(lg.start_mm)
    x1 = x0 + float(lg.length_mm)
    z0 = float(lg.origin.z)
    h = float(lg.height_mm)
    tc = getattr(lg, "top_cut", None) or {}
    s0 = float(tc.get("start_setback_mm", 0.0) or 0.0)
    s1 = float(tc.get("end_setback_mm", 0.0) or 0.0)
    pts = [(x0, z0), (x1, z0), (x1 - s1, z0 + h), (x0 + s0, z0 + h)]
    out: list[tuple[float, float]] = []
    for p in pts:
        if not out or abs(out[-1][0] - p[0]) > 1e-6 or abs(out[-1][1] - p[1]) > 1e-6:
            out.append(p)
    return out


def _label_x(lg: Any) -> float:
    """Numeron paikka: hirren suurimman työstöistä vapaan välin keskikohta (seinän akselilla mm)."""
    x0, ln = float(lg.start_mm), float(lg.length_mm)
    marks = []
    for m in getattr(lg, "machining", None) or []:
        if m.kind.value in MACH_SKIP:
            continue
        a = float(m.position_mm)
        b = a + float(getattr(m, "length_mm", None) or 0.0)
        marks.append((max(0.0, a - 60.0), min(ln, b + 60.0)))
    best, cur = (0.0, ln), 0.0
    gaps = []
    for a, b in sorted(marks):
        if a > cur:
            gaps.append((cur, a))
        cur = max(cur, b)
    if cur < ln:
        gaps.append((cur, ln))
    if gaps:
        best = max(gaps, key=lambda g: g[1] - g[0])
    return x0 + (best[0] + best[1]) / 2


def _mach_summary(lg: Any, L: Callable[..., str]) -> str:
    cnt = Counter(m.kind.value for m in (getattr(lg, "machining", None) or []))
    parts = []
    for k, n in cnt.items():
        name = L("wall.mach." + k)
        if name == "wall.mach." + k:            # tuntematon (uusi) työstölaji: käytä tunnistetta
            name = k
        parts.append(f"{n}× {name}" if n > 1 else name)
    return ", ".join(parts) if parts else "–"


def _wall_axis_pos(wall: Any, p: Any) -> float:
    dx, dy = wall.end.x - wall.start.x, wall.end.y - wall.start.y
    ln = math.hypot(dx, dy) or 1.0
    return ((p.x - wall.start.x) * dx + (p.y - wall.start.y) * dy) / ln


def _courses(logs: list[Any]) -> list[tuple[Any, float, float]]:
    """[(kerta, z_alku, z_loppu)] nousevassa järjestyksessä; kerran korkeus = korkein hirsi (päätykolmion hirret ovat matalampia)."""
    by: dict[Any, list[Any]] = {}
    for lg in logs:
        by.setdefault(lg.course, []).append(lg)
    res = []
    for c, ls in by.items():
        z0 = min(float(l.origin.z) for l in ls)
        z1 = max(float(l.origin.z) + float(l.height_mm) for l in ls)
        res.append((c, z0, z1))
    return sorted(res, key=lambda r: (r[1], str(r[0])))


def draw_wall(sh: _Sheets, wall: Any, floor_id: str, wr: Any, logs: list[Any], joints: list[Any], openings: list[Any],
              L: Callable[..., str]) -> int:
    """Piirtää seinän julkisivun; palauttaa mittakaavan nimittäjän."""
    c = sh.c
    cx0, cy0, cw, ch = CONTENT
    tx0 = cx0 + cw - TABLE_W
    wlen = float(wr.length_mm) if wr is not None else math.hypot(wall.end.x - wall.start.x, wall.end.y - wall.start.y)
    xmin = min([0.0] + [float(l.start_mm) for l in logs])
    xmax = max([wlen] + [float(l.start_mm) + float(l.length_mm) for l in logs])
    ztop = max([float(wr.top_z_mm) if wr is not None else 0.0] + [float(l.origin.z) + float(l.height_mm) for l in logs])
    left, right = 12.0, 32.0
    area_w = tx0 - 8 - cx0 - left - right
    ground = cy0 + 36.0
    area_h = (cy0 + ch - 16 - 32) - ground
    N = next((n for n in SCALES if (xmax - xmin) / n <= area_w and ztop / n <= area_h), SCALES[-1])
    ground += max(0.0, area_h - ztop / N) / 2          # keskitä pystysuunnassa
    ox = cx0 + left + max(0.0, (area_w - (xmax - xmin) / N) / 2) - xmin / N

    def X(x: float) -> float:
        return ox + x / N

    def Z(z: float) -> float:
        return ground + z / N

    kindname = L("wall.kind." + wall.kind.value)
    sh.title(L("wall.title", wall=wall.id, kind=kindname, floor=floor_id, profile=wall.profile_id.replace("vaara-stabil-", "")),
             cx0, cy0 + ch - 4, N)
    _txt(c, cx0, cy0 + ch - 9.5, L("wall.dir_note", sx=fmt(wall.start.x), sy=fmt(wall.start.y), ex=fmt(wall.end.x),
                                    ey=fmt(wall.end.y)), 6.5, color=GREY)
    # maa
    _line(c, X(xmin) - 6, ground, X(xmax) + 6, ground, 0.6)

    # hirret
    for lg in logs:
        pts = _log_poly(lg)
        _poly(c, [(X(x), Z(z)) for x, z in pts], fill=LOG_FILL[int(getattr(lg, "course", 0) or 0) % 2], w=0.2)
    for lg in logs:
        h_mm = float(lg.height_mm) / N
        w_mm = float(lg.length_mm) / N
        txt = str(lg.number)
        tc = getattr(lg, "top_cut", None)
        zc = float(lg.origin.z) + float(lg.height_mm) * (0.3 if tc else 0.5)
        fs = max(2.8, min(6.0, h_mm * 2.835 * 0.62))
        xc = X(_label_x(lg))
        tw = stringWidth(txt, FONT, fs) / mm
        if tw + 0.6 <= w_mm and (fs / 2.835) * 0.8 <= h_mm * (0.6 if tc else 1.0):
            _txt(c, xc, Z(zc) - fs / 2.835 * 0.35, txt, fs, anchor="c")
        elif tw + 0.6 <= h_mm and fs / 2.835 <= w_mm and not tc:
            _txt(c, xc + fs / 2.835 * 0.35, Z(zc) - tw / 2, txt, fs, anchor="l", rot=90)
    # työstöt
    for lg in logs:
        z0, h = float(lg.origin.z), float(lg.height_mm)
        for m in getattr(lg, "machining", None) or []:
            if m.kind.value in MACH_SKIP:
                continue
            xs = float(lg.start_mm) + float(m.position_mm)
            ln = getattr(m, "length_mm", None)
            if ln:
                xe = min(xs + float(ln), float(lg.start_mm) + float(lg.length_mm))
                _poly(c, [(X(xs), Z(z0)), (X(xe), Z(z0)), (X(xe), Z(z0 + h)), (X(xs), Z(z0 + h))], stroke=MACH_RED, w=0.35)
            else:
                _line(c, X(xs), Z(z0), X(xs), Z(z0 + h), 0.45, MACH_RED)
    # aukot
    for o in openings:
        ox0, ox1 = X(float(o.offset_mm)), X(float(o.offset_mm) + float(o.width_mm))
        oz0, oz1 = Z(float(o.sill_mm)), Z(float(o.sill_mm) + float(o.height_mm))
        _poly(c, [(ox0, oz0), (ox1, oz0), (ox1, oz1), (ox0, oz1)], stroke=OPEN_BLUE, w=0.6, dash=(2, 1))
        lab = L("permit.kind.window") if o.kind.value == "window" else L("permit.kind.door")
        xm, zm = (ox0 + ox1) / 2, (oz0 + oz1) / 2
        _txt(c, xm, zm + 1.2, f"{o.id} {lab}", 6, bold=True, anchor="c", color=OPEN_BLUE)
        sill = f" · z {fmt(o.sill_mm)}" if float(o.sill_mm) > 0 else ""
        _txt(c, xm, zm - 2.6, f"{fmt(o.width_mm)} × {fmt(o.height_mm)}{sill}", 5.2, anchor="c", color=OPEN_BLUE)
    # liitokset ja nurkat
    for j in joints:
        t = _wall_axis_pos(wall, j.position)
        xj = X(t)
        _line(c, xj, ground - 2, xj, Z(ztop) + 3, 0.35, GREY, dash=([4, 1.2, 0.8, 1.2], 0))
        others = [w for w in j.wall_ids if w != wall.id]
        name = L("wall.joint." + j.kind.value)
        if name == "wall.joint." + j.kind.value:
            name = j.kind.value
        _txt(c, xj + 1.2, Z(ztop) + 4.5, T(f"{name} {'/'.join(others)}".strip()), 5.5, rot=90)
    # kerroskorkeudet
    crs = _courses(logs)
    step = max(1, math.ceil(2.4 / max(0.01, (crs[0][2] - crs[0][1]) / N))) if crs else 1
    xl, xr = X(xmin) - 3.0, X(xmax) + 3.0
    fs_c = 5.0
    for i, (cn, z0, z1) in enumerate(crs):
        _line(c, xl - 4, Z(z0), xl, Z(z0), 0.25, GREY)
        if i % step == 0:
            _txt(c, xl - 5, (Z(z0) + Z(z1)) / 2 - 0.7, str(cn), fs_c, anchor="r")
            _line(c, xr, Z(z1), xr + 3, Z(z1), 0.25, GREY)
            _txt(c, xr + 3.5, Z(z1) - 0.7, fmt(z1), fs_c)
    if crs:
        _line(c, xl - 4, Z(crs[-1][2]), xl, Z(crs[-1][2]), 0.25, GREY)
    _txt(c, xl - 5, Z(ztop) + 3, L("wall.col.course"), 5.5, color=GREY, anchor="r")
    # korkeusmitta (seinän korkeus)
    xh = X(xmax) + 25.0
    top_z = float(wr.top_z_mm) if wr is not None else ztop
    _line(c, xh, Z(0), xh, Z(top_z), 0.35)
    for z in (0.0, top_z):
        _line(c, xh - 1.5, Z(z), xh + 1.5, Z(z), 0.35)
    _txt(c, xh + 2.2, Z(top_z / 2), L("wall.dim.height", h=fmt(top_z)), 6.5, rot=90, anchor="c")
    # mittaketjut: aukot ja seinän pituus (keskilinja)
    pts = sorted({0.0, wlen, *[float(o.offset_mm) for o in openings], *[float(o.offset_mm) + float(o.width_mm) for o in openings]})
    pts = [p for p in pts if -1e-6 <= p <= wlen + 1e-6]
    y1, y2 = ground - 8.0, ground - 16.0
    _line(c, X(pts[0]), y1, X(pts[-1]), y1, 0.35)
    for p in pts:
        _line(c, X(p), ground - 1, X(p), y1 - 1.5, 0.2, GREY)
        _line(c, X(p) - 1, y1 - 1, X(p) + 1, y1 + 1, 0.4)
    for a, b in zip(pts, pts[1:]):
        if b - a > 1e-6:
            _txt(c, X((a + b) / 2), y1 + 1.0, fmt(b - a), 5.8, anchor="c")
    _line(c, X(0), y2, X(wlen), y2, 0.35)
    for p in (0.0, wlen):
        _line(c, X(p), y1 - 1.5, X(p), y2 - 1.5, 0.2, GREY)
        _line(c, X(p) - 1, y2 - 1, X(p) + 1, y2 + 1, 0.4)
    _txt(c, X(wlen / 2), y2 + 1.0, f"{L('wall.dim.total')} {fmt(wlen)}", 6.5, bold=True, anchor="c")
    # mittajana ja selite
    _scale_bar(c, cx0, cy0 + 11.0, N)
    lines = simpleSplit(T(L("wall.legend")), FONT, 6, (tx0 - 8 - cx0 - 50) * mm)
    for i, ln in enumerate(lines[:3]):
        _txt(c, cx0 + 50, cy0 + 12.5 - i * 3.4, ln, 6, color=GREY)
    if wr is not None and wr.effective_course_height_status.value != "verified":
        _txt(c, cx0, cy0 + 2.0, L("wall.eff_note", h=fmt(wr.effective_course_height_mm),
                                  status=wr.effective_course_height_status.value), 6.2, bold=True, color=RED)
    return N


def draw_table(sh: _Sheets, wall: Any, chunk: list[Any], part: int, parts: int, n_total: int, L: Callable[..., str]) -> None:
    c = sh.c
    cx0, cy0, cw, ch = CONTENT
    x0 = cx0 + cw - TABLE_W
    top = cy0 + ch - 6.0
    head = L("wall.list.h", wall=wall.id, n=n_total) + (f" ({L('wall.list.cont', a=part, b=parts)})" if parts > 1 else "")
    _txt(c, x0, top - 1, _fit(head, TABLE_W, 8.5, True), 8.5, bold=True)
    y = top - 5.5
    _poly(c, [(x0, y - ROW_H + 1), (x0 + TABLE_W, y - ROW_H + 1), (x0 + TABLE_W, y + 1.0), (x0, y + 1.0)],
          fill=colors.HexColor("#e8e8e8"), w=0.25)

    def row(vals: list[str], yy: float, bold: bool = False) -> None:
        x = x0
        for (key, w, al), v in zip(COLS, vals):
            s = _fit(v, w - 2.0, 6.2, bold)
            if al == "r":
                _txt(c, x + w - 1.0, yy - 2.2, s, 6.2, bold=bold, anchor="r")
            else:
                _txt(c, x + 1.0, yy - 2.2, s, 6.2, bold=bold)
            x += w
        _line(c, x0, yy - ROW_H + 1, x0 + TABLE_W, yy - ROW_H + 1, 0.15, GREY)

    row([L(k) for k, _, _ in COLS], y, bold=True)
    y -= ROW_H
    for lg in chunk:
        row([str(lg.number), str(lg.course), lg.profile_id.replace("vaara-stabil-", ""), fmt(lg.length_mm, 1),
             _mach_summary(lg, L)], y)
        y -= ROW_H
    # pystyviivat
    x = x0
    ytop, ybot = top - 5.5 + 1.0, y + 1.0 - ROW_H + ROW_H
    for _k, w, _a in COLS:
        _line(c, x, ytop, x, ybot, 0.15, GREY)
        x += w
    _line(c, x0 + TABLE_W, ytop, x0 + TABLE_W, ybot, 0.15, GREY)


def rows_per_page() -> int:
    _cx0, cy0, _cw, ch = CONTENT
    return max(10, int((ch - 6.0 - 5.5 - ROW_H - 4.0) / ROW_H))


def is_draft(model: GeneratedModel) -> bool:
    if model.production_blocked:
        return True
    return any(getattr(w, "effective_course_height_status", None) is not None
               and w.effective_course_height_status.value in ("simulated", "missing") for w in model.walls)


def wall_drawings_pdf(*, project_name: str, version: int, spec: BuildingSpec, model: GeneratedModel, lib: Library,
                      lang: str = "fi", date: str = "") -> bytes:
    L = pdf_text(lang)
    date = date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=landscape(A3), invariant=1, pageCompression=1)
    c.setTitle(T(L("wall.doc_title", project=project_name, version=version)))
    c.setAuthor("AI Log Designer")
    draft = is_draft(model)
    stamp1 = L("wall.stamp.draft") if draft else L("wall.stamp.design")
    c.setSubject(T(stamp1))
    sh = _Sheets(c, spec, model, project_name, version, date, L)
    sh.lang = lang
    sh.stamp1, sh.stamp2 = stamp1, L("wall.stamp2")
    sh.stamp_color = RED if draft else colors.HexColor("#333333")

    wres = {w.wall_id: w for w in model.walls}
    per = rows_per_page()
    plan: list[tuple[Any, str, list[Any], int, int, int]] = []     # (wall, floor_id, loki-chunk, osa, osia, yht.)
    for fl in spec.floors:
        for w in fl.walls:
            logs = sorted((l for l in model.logs if l.wall_id == w.id), key=lambda l: l.number)
            parts = max(1, math.ceil(len(logs) / per))
            for i in range(parts):
                plan.append((w, fl.id, logs[i * per:(i + 1) * per], i + 1, parts, len(logs)))
    sh.total = max(1, len(plan))
    if not plan:
        _txt(c, CONTENT[0], CONTENT[1] + CONTENT[3] - 10, L("wall.no_logs"), 12, bold=True)
        sh.frame(L("wall.d.type", wall="–"), "–", 1)
        c.showPage()
    for idx, (w, floor_id, chunk, part, parts, n_total) in enumerate(plan, start=1):
        all_logs = [l for l in model.logs if l.wall_id == w.id]
        openings = [o for f in spec.floors for o in f.openings if o.wall_id == w.id]
        joints = [j for j in model.joints if w.id in j.wall_ids]
        N = draw_wall(sh, w, floor_id, wres.get(w.id), all_logs, joints, openings, L)
        if all_logs:
            draw_table(sh, w, chunk, part, parts, n_total, L)
        else:
            _txt(c, CONTENT[0] + CONTENT[2] - TABLE_W, CONTENT[1] + CONTENT[3] - 10, L("wall.no_logs"), 9, bold=True)
        sh.frame(L("wall.d.type", wall=w.id), L("permit.scale_short", n=N), idx)
        c.showPage()
    c.save()
    return buf.getvalue()

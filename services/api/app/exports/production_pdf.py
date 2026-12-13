"""Tuotannon PDF:t (reportlab + segno): QR-tarrat (A4-arkki tai tarrarulla) ja kokoonpano-ohje.

QR-sisältö on lyhyt URL (`{PUBLIC_BASE_URL}/q/<token>`): ei henkilötietoja, ei mittoja. Luonnostilassa (työ ei ole
vapautettu) jokaisessa tarrassa ja sivulla on leima "LUONNOS – ei valmistukseen".
"""
from __future__ import annotations

import io
from typing import Any

import segno
from logengine.production import label_lines
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas
from reportlab.platypus import Spacer

from ..i18n import pdf_text
from .pdf import FONT, FONT_B, T, P, _Frame, _doc, _styles, _table

STAMP = "LUONNOS – ei valmistukseen"
MAX_LABELS_PER_PDF = 2000      # SEC-040: enimmäismäärä tarroja / PDF (sivutus offset/limit reitillä)


def qr_matrix(content: str) -> list[list[int]]:
    """QR-koodin bittimatriisi (virheenkorjaus M, hiljainen alue piirretään erikseen)."""
    q = segno.make(content, error="m", micro=False)
    return [list(row) for row in q.matrix]


def _draw_qr(c: canvas.Canvas, content: str, x: float, y: float, size: float) -> None:
    """Vektoripiirto: peräkkäiset tummat moduulit samalla rivillä yhdistetään yhdeksi suorakulmioksi ja kaikki
    suorakulmiot täytetään yhtenä polkuna (SEC-040: ~5-10 x nopeampi kuin yksi rect per moduuli)."""
    m = qr_matrix(content)
    n = len(m)
    cell = size / n
    c.setFillColor(colors.black)
    path = c.beginPath()
    for r, row in enumerate(m):
        yy = y + size - (r + 1) * cell
        col = 0
        while col < n:
            if row[col]:
                start = col
                while col < n and row[col]:
                    col += 1
                path.rect(x + start * cell, yy, (col - start) * cell + 0.01, cell + 0.01)
            else:
                col += 1
    c.drawPath(path, stroke=0, fill=1)


def _label(c: canvas.Canvas, x: float, y: float, w: float, h: float, lines: list[str], url: str, draft: bool,
           stamp: str = STAMP) -> None:
    c.setStrokeColor(colors.grey)
    c.setLineWidth(0.3)
    c.rect(x, y, w, h)
    q = min(h - 6 * mm, w * 0.45)
    _draw_qr(c, url, x + 2 * mm, y + (h - q) / 2 + (1.5 * mm if draft else 0), q)
    tx = x + q + 4 * mm
    c.setFillColor(colors.black)
    c.setFont(FONT_B, 10)
    c.drawString(tx, y + h - 7 * mm, T(lines[1]))
    c.setFont(FONT, 6.5)
    avail = x + w - tx - 1.5 * mm
    ty = y + h - 11.5 * mm
    for i, ln in enumerate([lines[0], lines[2], lines[3]]):
        s = T(ln)
        while stringWidth(s, FONT, 6.5) > avail and len(s) > 4:
            s = s[:-2]
        c.drawString(tx, ty - i * 3.4 * mm, s)
    if draft:
        c.setFillColor(colors.HexColor("#b00020"))
        c.setFont(FONT_B, 5.5)
        c.drawString(x + 2 * mm, y + 1.6 * mm, T(stamp))
        c.setFillColor(colors.black)


def labels_pdf(*, job_number: str, project_name: str, version: int, labels: list[dict[str, Any]], base_url: str,
               draft: bool, layout: str = "a4", lang: str = "fi") -> bytes:
    """labels: [{number, log_id, wall_id, floor_id, course, assembly_order, token}]. layout: a4 (3×8 / sivu) | roll (60×35 mm)."""
    if len(labels) > MAX_LABELS_PER_PDF:
        raise ValueError(f"enintään {MAX_LABELS_PER_PDF} tarraa / PDF")
    buf = io.BytesIO()

    class _L:       # label_lines käyttää vain näitä kenttiä
        def __init__(self, d): self.__dict__.update(d)

    L = pdf_text(lang)
    stamp = L("stamp.production_draft")

    def lines(d):
        if lang == "fi":                      # fi: moottorin alkuperäinen rivitys (sama sanasto)
            return label_lines(project_name, version, _L(d))   # type: ignore[arg-type]
        return [f"{project_name[:40]} v{version}", L("label.log", n=f"{d['number']:04d}"),
                L("label.wall", wall=d["wall_id"], floor=d["floor_id"], course=d["course"] + 1),
                L("label.order", n=d["assembly_order"])]

    url = lambda d: f"{base_url.rstrip('/')}/q/{d['token']}"
    if layout == "roll":
        W, H = 60 * mm, 35 * mm
        c = canvas.Canvas(buf, pagesize=(W, H))
        c.setTitle(T(L("label.pdf_title", job=job_number)))
        for d in labels:
            _label(c, 0.5 * mm, 0.5 * mm, W - 1 * mm, H - 1 * mm, lines(d), url(d), draft, stamp)
            c.showPage()
        if not labels:
            c.showPage()
        c.save()
        return buf.getvalue()
    pw, ph = A4
    cols, rows = 3, 8
    mx, my = 7.5 * mm, 10 * mm
    cw, chh = (pw - 2 * mx) / cols, (ph - 2 * my) / rows
    c = canvas.Canvas(buf, pagesize=A4)
    c.setTitle(T(L("label.pdf_title", job=job_number)))
    per = cols * rows
    for i, d in enumerate(labels):
        k = i % per
        if i and k == 0:
            c.showPage()
        r, col = divmod(k, cols)
        _label(c, mx + col * cw, ph - my - (r + 1) * chh, cw, chh, lines(d), url(d), draft, stamp)
    if not labels:
        c.setFont(FONT, 9)
        c.drawString(mx, ph - my, T(L("label.none")))
    c.showPage()
    c.save()
    return buf.getvalue()


def assembly_pdf(*, project_name: str, version: int, status: str, job_number: str, sequence: list[dict[str, Any]],
                 draft: bool, lang: str = "fi") -> bytes:
    """Asennusjärjestys kerroksittain ja hirsikerroittain: hirsinumerot, seinät, kerrat. `lang` (vaihe 5): fi/sv/en/de."""
    S = _styles()
    L = pdf_text(lang)
    stamp = L("stamp.production_draft")
    buf = io.BytesIO()
    frame = _Frame(L("assembly.frame_title"), project_name, version, status, stamp,
                   L("assembly.extra", job=job_number) + ("" if draft else L("assembly.released")), lang=lang)
    doc = _doc(buf, L("assembly.doc_title", project=project_name), lang)
    story: list = [P(L("assembly.h1"), S["h1"]),
                   P(stamp + ". " + L("assembly.warn"), S["warn"]), Spacer(1, 4),
                   P(L("assembly.intro"), S["body"])]
    for fl in sequence:
        story.append(P(L("assembly.floor", id=fl["floor_id"]), S["h2"]))
        for c in fl["courses"]:
            rows = [L("assembly.head")]
            for w in c["walls"]:
                nums = ", ".join(f"{l['number']:04d}" for l in w["logs"])
                rows.append([w["wall_id"], nums, str(len(w["logs"])),
                             f"{sum(l['length_mm'] for l in w['logs']) / 1000:.2f}".replace(".", ",")])
            story.append(P(L("assembly.course", n=c["course"] + 1), S["body"]))
            story.append(_table([[T(x) for x in r] for r in rows], [20 * mm, 115 * mm, 12 * mm, 33 * mm], font_size=7.5))
            story.append(Spacer(1, 3))
    if not sequence:
        story.append(P(L("assembly.no_logs"), S["body"]))
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()

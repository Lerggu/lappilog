"""Excel-työkirja `materials.xlsx` (CLAUDE.md §10): hirsiluettelo, katkaisusuunnitelma, materiaalit, rakenteet, aukot, kustannukset.

Suunnitteluvienti (ei §9-valmistustiedosto). Luottamusraja (D-011 / SEC-038): sisäiset kustannukset, kate, hirsikohtainen
cost_eur ja säästö euroina vain `internal=True` (valmistajaorganisaation owner/designer); muille Kustannukset-välilehdellä on
vain asiakashinta (kuten report.pdf:ssä). Simuloidut ja esimerkkiarvot on merkitty (Tiedot-välilehti, status-sarakkeet,
leima). Malli luetaan puolustavasti (getattr): moottorin uudet kentät eivät kaada vientiä.
Deterministinen: kiinteä luontiaika (päiväyksestä), kiinteä tekijä ja zip-tiedostojen aikaleimat.
"""
from __future__ import annotations

import io
import math
import zipfile
from datetime import datetime
from typing import Any, Callable, Optional

from logengine.model import BuildingSpec, GeneratedModel, Library
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from ..i18n import pdf_text
from .wall_drawings import is_draft

HEAD_FILL = PatternFill("solid", fgColor="E8E8E8")
WARN_FONT = Font(bold=True, color="B00020")
_FIXED_ZIP_TIME = (2000, 1, 1, 0, 0, 0)


def _set(ws, row: int, col: int, v: Any):
    cell = ws.cell(row=row, column=col)
    if isinstance(v, str):
        cell.value = v
        cell.data_type = "s"             # ei koskaan kaavaksi (käyttäjän nimet voivat alkaa '=')
    elif isinstance(v, bool):
        cell.value = "true" if v else "false"
    elif isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        cell.value = None
    else:
        cell.value = v
    return cell


def _table(ws, headers: list[str], rows: list[list[Any]], start_row: int = 1, num_fmt: Optional[dict[int, str]] = None) -> int:
    for ci, h in enumerate(headers, start=1):
        cell = _set(ws, start_row, ci, h)
        cell.font = Font(bold=True)
        cell.fill = HEAD_FILL
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    for ri, r in enumerate(rows, start=start_row + 1):
        for ci, v in enumerate(r, start=1):
            cell = _set(ws, ri, ci, v)
            if num_fmt and ci in num_fmt and isinstance(v, (int, float)) and not isinstance(v, bool):
                cell.number_format = num_fmt[ci]
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    if rows:
        ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(headers))}{start_row + len(rows)}"
    for ci, h in enumerate(headers, start=1):
        width = max([len(str(h))] + [len(str(r[ci - 1])) for r in rows[:300] if ci - 1 < len(r) and r[ci - 1] is not None])
        ws.column_dimensions[get_column_letter(ci)].width = min(60, max(9, width + 2))
    return start_row + len(rows)


def _en(x: Any) -> Any:
    return getattr(x, "value", x)


def _mach_text(lg: Any, L: Callable[..., str]) -> str:
    out = []
    for m in getattr(lg, "machining", None) or []:
        k = m.kind.value
        name = L("wall.mach." + k)
        out.append(f"{k if name == 'wall.mach.' + k else name} @{float(m.position_mm):.1f}")
    return "; ".join(out)


def materials_xlsx(*, project_name: str, version: int, spec: BuildingSpec, model: GeneratedModel, lib: Library,
                   materials: dict[str, Any], internal: bool = False, lang: str = "fi", date: str = "") -> bytes:
    L = pdf_text(lang)
    wb = Workbook()
    try:
        created = datetime.strptime(date, "%Y-%m-%d") if date else datetime(2000, 1, 1)
    except ValueError:
        created = datetime(2000, 1, 1)
    wb.properties.creator = "AI Log Designer"
    wb.properties.lastModifiedBy = "AI Log Designer"
    wb.properties.created = created
    wb.properties.modified = created
    wb.properties.title = f"{project_name} v{version}"
    wb.properties.description = L("xlsx.stamp")

    plan = materials.get("cutting_plan") or {}
    bal = materials.get("material_balance") or {}
    costs = materials.get("costs")
    pricing = materials.get("pricing") or {}

    # ---------------------------------------------------------------- Tiedot
    ws = wb.active
    ws.title = L("xlsx.sheet.info")
    draft = is_draft(model)
    sts = sorted({w.effective_course_height_status.value for w in model.walls}) or ["–"]
    effs = sorted({f"{w.effective_course_height_mm:g}" for w in model.walls})
    info = [(L("xlsx.info.project"), project_name), (L("xlsx.info.building"), spec.name),
            (L("xlsx.info.version"), version), (L("xlsx.info.spec_hash"), model.spec_hash),
            (L("xlsx.info.date"), date), (L("xlsx.info.status"), L("status." + spec.status.value)),
            (L("xlsx.info.production"), L("xlsx.info.blocked") if model.production_blocked else L("xlsx.info.not_blocked")),
            (L("xlsx.info.eff"), f"{', '.join(effs)} mm ({', '.join(sts)})"),
            (L("xlsx.info.pricing"), L("xlsx.info.pricing_example", version=pricing.get("version") or "–")
             if pricing.get("is_example", True) else str(pricing.get("version") or "–")),
            (L("xlsx.info.engine"), f"{model.engine_version} / {model.library_version}"),
            ("", L("xlsx.info.audience_internal") if internal else L("xlsx.info.audience_customer"))]
    c = _set(ws, 1, 1, L("xlsx.stamp"))
    c.font = WARN_FONT if (draft or pricing.get("is_example", True)) else Font(bold=True)
    for i, (k, v) in enumerate(info, start=3):
        _set(ws, i, 1, k).font = Font(bold=True)
        _set(ws, i, 2, v)
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 80

    # ---------------------------------------------------------------- Hirsiluettelo (1 rivi / hirsi)
    ws = wb.create_sheet(L("xlsx.sheet.logs"))
    heads = [L("xlsx.col." + k) for k in ("number", "id", "floor", "wall", "course", "segment", "profile", "length", "start",
                                          "height", "volume", "weight", "mach", "joints", "order", "qr")]
    if internal:
        heads.append(L("xlsx.col.cost"))
    rows = []
    for lg in sorted(model.logs, key=lambda l: l.number):
        r = [lg.number, lg.id, lg.floor_id, lg.wall_id, lg.course, lg.segment, lg.profile_id, round(float(lg.length_mm), 1),
             round(float(lg.start_mm), 1), round(float(lg.height_mm), 1), round(float(lg.volume_m3), 6),
             None if lg.weight_kg is None else round(float(lg.weight_kg), 1), _mach_text(lg, L),
             " ".join(getattr(lg, "joint_ids", None) or []), lg.assembly_order, lg.qr_payload]
        if internal:
            r.append(getattr(lg, "cost_eur", None))
        rows.append(r)
    _table(ws, heads, rows, num_fmt={8: "#,##0.0", 9: "#,##0.0", 10: "#,##0.0", 11: "0.000000", 12: "#,##0.0"})

    # ---------------------------------------------------------------- Katkaisusuunnitelma (1 rivi / pala)
    ws = wb.create_sheet(L("xlsx.sheet.cutting"))
    heads = [L("xlsx.col." + k) for k in ("bar", "raw", "profile", "stock_length", "piece", "log", "piece_length", "offset",
                                          "bar_waste", "offcut", "reusable")]
    rows = []
    for b in plan.get("bars", []):
        for i, p in enumerate(b.get("pieces", []), start=1):
            rows.append([b["id"], b["raw_material_id"], b["profile_id"], b["stock_length_mm"], i, p["log_id"],
                         p["length_mm"], p["offset_mm"], b["waste_mm"], b["offcut_mm"], L("yes") if b["offcut_reusable"] else L("no")])
    _table(ws, heads, rows, num_fmt={4: "#,##0.0", 7: "#,##0.0", 8: "#,##0.00", 9: "#,##0.00", 10: "#,##0.00"})

    # ---------------------------------------------------------------- Materiaalit
    ws = wb.create_sheet(L("xlsx.sheet.materials"))
    mrows: list[list[Any]] = []

    def add(group: str, item: str, desc: str, qty: Any, unit: str, status: str = "", note: str = "") -> None:
        mrows.append([group, item, desc, qty, unit, status, note])

    g = L("xlsx.group.logs")
    by_prof: dict[str, list[float]] = {}
    for lg in model.logs:
        a = by_prof.setdefault(lg.profile_id, [0, 0.0, 0.0, 0.0])
        a[0] += 1
        a[1] += float(lg.length_mm) / 1000.0
        a[2] += float(lg.volume_m3)
    for pid in sorted(by_prof):
        n, jm, v, _ = by_prof[pid]
        add(g, pid, f"{n} {L('xlsx.col.count').lower()}", round(v, 4), "m3", "")
        add(g, pid, L("xlsx.col.length"), round(jm, 2), "jm", "")
    g = L("xlsx.group.balance")
    if plan:
        add(g, L("xlsx.mat.purchased"), "", plan.get("purchased_volume_m3"), "m3")
        add(g, L("xlsx.mat.nominal"), "", plan.get("nominal_volume_m3"), "m3")
        add(g, L("xlsx.mat.actual"), "", plan.get("actual_volume_m3"), "m3")
        add(g, L("xlsx.mat.waste"), "", plan.get("waste_volume_m3"), "m3")
        add(g, L("xlsx.mat.reusable"), "", plan.get("reusable_offcut_volume_m3"), "m3")
        add(g, L("xlsx.mat.bars"), "", len(plan.get("bars", [])), "kpl")
        add(g, L("xlsx.mat.baseline"), "", plan.get("baseline_bars"), "kpl")
        prm = plan.get("params") or {}
        add(g, L("xlsx.mat.kerf"), "", prm.get("kerf_mm"), "mm")
        add(g, L("xlsx.mat.end"), "", prm.get("end_allowance_mm"), "mm")
        if prm.get("stock_length_mm"):
            add(g, L("xlsx.mat.stock_len"), "", prm.get("stock_length_mm"), "mm")
        if internal and plan.get("savings_eur") is not None:
            add(g, L("xlsx.mat.savings"), "", plan.get("savings_eur"), "EUR", "", f"{plan.get('savings_pct')} %")
    for key, lab in (("pieces_raw_m3", "report.cut.pieces_raw"), ("planing_loss_m3", "report.cut.planing"),
                     ("kerf_and_allowances_m3", "report.cut.kerf"), ("reusable_offcuts_m3", "report.cut.reusable"),
                     ("non_reusable_offcuts_m3", "report.cut.non_reusable"), ("balance_residual_m3", "report.cut.residual")):
        if key in bal:
            add(g, L(lab), "", bal[key], "m3")
    for t in model.terraces:
        for tm in getattr(t, "materials", None) or []:
            add(L("xlsx.group.terrace"), t.terrace_id, tm.description, tm.quantity, tm.unit, _en(tm.status), tm.note)
    st = getattr(model, "structure", None)
    if st is not None:
        for sm in getattr(st, "materials", None) or []:
            add(L("xlsx.group.structure"), sm.key, sm.description, sm.quantity, sm.unit, _en(sm.status), sm.note)
    fin = getattr(model, "finish", None)
    if fin is not None:
        for s in getattr(fin, "surfaces", None) or []:
            add(L("xlsx.group.finish"), s.product_ref, L("xlsx.mat.finish_surface", side=_en(s.side)),
                s.liters, "l", _en(s.status), "; ".join(getattr(s, "notes", None) or []))
        rf = getattr(fin, "roofing", None)
        if rf is not None:
            add(L("xlsx.group.finish"), rf.product_ref, L("xlsx.mat.roofing"), rf.area_m2, "m2", _en(rf.status))
    _table(ws, [L("xlsx.col.group"), L("xlsx.col.item"), L("xlsx.col.desc"), L("xlsx.col.qty"), L("xlsx.col.unit"),
                L("xlsx.col.status"), L("xlsx.col.note")], mrows)

    # ---------------------------------------------------------------- Rakenteet
    ws = wb.create_sheet(L("xlsx.sheet.structures"))
    srows: list[list[Any]] = []
    kinds = {w.id: w.kind.value for f in spec.floors for w in f.walls}
    profs = {w.id: w.profile_id for f in spec.floors for w in f.walls}
    for w in model.walls:
        srows.append([L("xlsx.type.wall"), w.wall_id, L("wall.kind." + kinds[w.wall_id]) if w.wall_id in kinds else "",
                      profs.get(w.wall_id, ""), w.length_mm, w.courses, None, w.top_z_mm, w.effective_course_height_mm,
                      _en(w.effective_course_height_status), ""])
    ro = getattr(model, "roof", None)
    if ro is not None:
        srows.append([L("xlsx.type.roof"), "roof", _en(ro.type), "", None, None, None, ro.ridge_z_mm, None, _en(ro.status),
                      f"pitch {ro.pitch_deg:g}°; area {ro.area_m2:g} m²; overhang {ro.overhang_mm:g} mm"])
    if st is not None:
        for m in getattr(st, "members", None) or []:
            srows.append([L("xlsx.type.member"), m.id, _en(m.kind), m.section_id or m.material or "", m.length_mm, None,
                          m.volume_m3, None, None, _en(m.status), ""])
        for tr in getattr(st, "trusses", None) or []:
            srows.append([L("xlsx.type.truss"), tr.wing_id, _en(tr.truss_type), "", tr.span_mm, tr.count, None, None, None,
                          _en(tr.status), tr.note])
    for r in model.rooms:
        srows.append([L("xlsx.type.room"), r.room_id, r.name, r.function or "", None, None, None, None, None, "", f"{r.area_m2:g} m²"])
    for t in model.terraces:
        srows.append([L("xlsx.type.terrace"), t.terrace_id, "", "", None, None, None, None, None, "", f"{t.area_m2:g} m²"])
    _table(ws, [L("xlsx.col.type"), L("xlsx.col.id"), L("xlsx.col.kind"), L("xlsx.col.section"), L("xlsx.col.length"),
                L("xlsx.col.courses"), L("xlsx.col.volume"), L("xlsx.col.top_z"), L("xlsx.col.eff"), L("xlsx.col.status"),
                L("xlsx.col.note")], srows)

    # ---------------------------------------------------------------- Aukot
    ws = wb.create_sheet(L("xlsx.sheet.openings"))
    orows = []
    for f in spec.floors:
        for o in f.openings:
            orows.append([o.id, L("permit.kind.window") if o.kind.value == "window" else L("permit.kind.door"), f.id, o.wall_id,
                          o.offset_mm, o.width_mm, o.height_mm, o.sill_mm, round(o.width_mm * o.height_mm / 1e6, 3),
                          getattr(o, "product_ref", None) or "", L("yes") if o.locked else L("no")])
    _table(ws, [L("xlsx.col.id"), L("xlsx.col.kind"), L("xlsx.col.floor"), L("xlsx.col.wall"), L("xlsx.col.start"),
                L("xlsx.col.width"), L("xlsx.col.height"), L("xlsx.col.sill"), L("xlsx.col.area"), L("xlsx.col.product"),
                L("xlsx.col.locked")], orows)

    # ---------------------------------------------------------------- Kustannukset
    ws = wb.create_sheet(L("xlsx.sheet.costs"))
    if costs is None:
        _table(ws, [L("xlsx.col.note")], [[materials.get("cost_error") or L("xlsx.cost.failed")]])
    else:
        crow: list[list[Any]] = []
        if internal:
            for l in costs["internal_lines"]:
                crow.append([l["category"], l["description"], l["quantity"], l["unit"], l["unit_price_eur"], l["total_eur"],
                             L("example_note") if l["is_example_price"] else ""])
            crow.append(["", L("xlsx.cost.internal"), None, "", None, costs["internal_total_eur"], ""])
            crow.append(["", L("xlsx.cost.margin"), None, "", None, costs["margin_pct"], ""])
        crow.append(["", L("xlsx.cost.excl"), None, "", None, costs["customer_total_excl_vat_eur"],
                     L("example_note") if costs.get("contains_example_prices") else ""])
        crow.append(["", L("xlsx.cost.incl", vat=f"{costs['vat_pct']:g}"), None, "", None, costs["customer_total_incl_vat_eur"],
                     L("example_note") if costs.get("contains_example_prices") else ""])
        last = _table(ws, [L("xlsx.col.category"), L("xlsx.col.desc"), L("xlsx.col.qty"), L("xlsx.col.unit"), L("xlsx.col.price"),
                           L("xlsx.col.total"), L("xlsx.col.example")], crow,
                      num_fmt={3: "#,##0.00", 5: "#,##0.00", 6: "#,##0.00"})
        if costs.get("contains_example_prices"):
            _set(ws, last + 2, 1, L("xlsx.cost.example_warn")).font = WARN_FONT

    buf = io.BytesIO()
    wb.save(buf)
    return _normalize_zip(buf.getvalue(), created)


def _normalize_zip(data: bytes, created: datetime) -> bytes:
    """openpyxl kirjoittaa zip-jäsenten aikaleimaksi nykyhetken ja ylikirjoittaa tallennuksessa docProps/core.xml:n
    dcterms:modified-arvon nykyhetkeksi → kirjoitetaan uudelleen kiinteillä arvoilla (deterministinen)."""
    import re
    stamp = created.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for name in sorted(src.namelist()):
            zi = zipfile.ZipInfo(name, date_time=_FIXED_ZIP_TIME)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o600 << 16
            body = src.read(name)
            if name == "docProps/core.xml":
                body = re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:(?:created|modified)>)", rb"\g<1>" + stamp + rb"\g<2>", body)
            dst.writestr(zi, body)
    return out.getvalue()

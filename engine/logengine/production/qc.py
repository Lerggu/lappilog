"""Laadunvalvonnan tarkistuslistat työvaiheittain ja toleranssit (toleranssit null kunnes valmistaja vahvistaa)."""
from __future__ import annotations

import json
from typing import Any, Optional

from pydantic import BaseModel

from ..library import DEFAULT_DIR

STEP_KINDS = ("cutting", "planing", "machining", "quality", "packing", "loading")
STEP_FI = {"cutting": "Katkaisu", "planing": "Höyläys", "machining": "Työstö", "quality": "Laadunvalvonta",
           "packing": "Pakkaus", "loading": "Lastaus"}


class Tolerances(BaseModel):
    """Vahvistetut toleranssit (mm). `confirmed` vain, jos valmistaja on vahvistanut ja lähde on tiedossa."""
    confirmed: bool = False
    length_mm: Optional[float] = None
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    position_mm: Optional[float] = None
    source: Optional[str] = None


def load_tolerances(manufacturer: str = "vaara") -> Optional[Tolerances]:
    """Lukee vahvistetut toleranssit manufacturers/<id>/technical_rules.json:sta (rules[] -> id 'tolerances',
    status 'verified', value {length_mm,width_mm,height_mm,position_mm}). Nyt: ei vahvistettuja → None (OQ-V-006)."""
    try:
        data = json.loads((DEFAULT_DIR / manufacturer / "technical_rules.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for r in data.get("rules", []) or []:
        if isinstance(r, dict) and r.get("id") == "tolerances" and r.get("status") == "verified" and r.get("value"):
            v = r["value"]
            return Tolerances(confirmed=True, source=r.get("source"), length_mm=v.get("length_mm"),
                              width_mm=v.get("width_mm"), height_mm=v.get("height_mm"),
                              position_mm=v.get("position_mm"))
    return None


# mittaus: measure=<tolerances-kenttä>; check: kyllä/ei
CHECKLISTS: dict[str, list[dict[str, Any]]] = {
    "cutting": [
        {"code": "LENGTH", "label": "Hirren pituus", "type": "measure", "tolerance_field": "length_mm"},
        {"code": "END_SQUARE", "label": "Päädyt suorat", "type": "check"},
        {"code": "LABEL_PRESENT", "label": "QR-tarra kiinnitetty", "type": "check"},
    ],
    "planing": [
        {"code": "WIDTH", "label": "Profiilin leveys", "type": "measure", "tolerance_field": "width_mm"},
        {"code": "HEIGHT", "label": "Profiilin korkeus", "type": "measure", "tolerance_field": "height_mm"},
        {"code": "SURFACE", "label": "Pinnanlaatu", "type": "check"},
    ],
    "machining": [
        {"code": "LENGTH", "label": "Hirren pituus työstön jälkeen", "type": "measure", "tolerance_field": "length_mm"},
        {"code": "NOTCH_POSITION", "label": "Salvosten paikat", "type": "measure", "tolerance_field": "position_mm"},
        {"code": "OPENING_CUTS", "label": "Aukkokatkaisut oikein", "type": "check"},
    ],
    "quality": [
        {"code": "LENGTH", "label": "Hirren pituus", "type": "measure", "tolerance_field": "length_mm"},
        {"code": "PROFILE", "label": "Profiili vastaa tilausta", "type": "check"},
        {"code": "MACHINING_OK", "label": "Työstöt vastaavat piirustusta", "type": "check"},
        {"code": "LABEL_READABLE", "label": "QR-tarra luettavissa", "type": "check"},
    ],
    "packing": [
        {"code": "BUNDLE_LIST", "label": "Nippu vastaa pakkauslistaa", "type": "check"},
        {"code": "PROTECTION", "label": "Suojaus ja tuenta kunnossa", "type": "check"},
    ],
    "loading": [
        {"code": "LOAD_LIST", "label": "Kuorma vastaa kuormalistaa", "type": "check"},
        {"code": "SECURING", "label": "Kuorman sidonta kunnossa", "type": "check"},
    ],
}


def evaluate_inspection(step: str, items: list[dict[str, Any]], tolerances: Optional[Tolerances]) -> tuple[str, list[dict[str, Any]]]:
    """Arvioi tarkastuksen. Syöte-item: {code, expected_mm?, measured_mm?, ok?, note?}.
    Tulos per item: pass | fail | tolerance_missing | not_measured. Kokonaistila:
    failed > tolerance_missing > passed. Toleranssia ei koskaan keksitä: puuttuva → "tolerance_missing" ("toleranssi puuttuu")."""
    tpl = {i["code"]: i for i in CHECKLISTS[step]}
    given = {str(i.get("code")): i for i in items}
    out: list[dict[str, Any]] = []
    for code, t in tpl.items():
        g = given.get(code)
        row: dict[str, Any] = {"code": code, "label": t["label"], "type": t["type"]}
        if g is None:
            row.update(result="not_measured", note="Ei tarkastettu")
        elif t["type"] == "check":
            row.update(result="pass" if g.get("ok") is True else "fail", note=g.get("note"))
        else:
            exp, mea = g.get("expected_mm"), g.get("measured_mm")
            tol = getattr(tolerances, t["tolerance_field"], None) if tolerances and tolerances.confirmed else None
            row.update(expected_mm=exp, measured_mm=mea, tolerance_mm=tol, note=g.get("note"))
            if exp is None or mea is None:
                row["result"] = "not_measured"
            elif tol is None:
                row["result"] = "tolerance_missing"
                row["message"] = "toleranssi puuttuu"
            else:
                row["result"] = "pass" if abs(float(mea) - float(exp)) <= float(tol) + 1e-9 else "fail"
                row["deviation_mm"] = round(float(mea) - float(exp), 3)
        out.append(row)
    res = [r["result"] for r in out]
    if "fail" in res:
        return "failed", out
    if "tolerance_missing" in res or "not_measured" in res:
        return "tolerance_missing" if "tolerance_missing" in res else "incomplete", out
    return "passed", out

"""Tilausluonnos valmistajalle (CLAUDE.md §7). Luonnosta EI lähetetä: ei sähköpostia, ei API-kutsua."""
from __future__ import annotations

import json
from functools import lru_cache
from typing import Any

from logengine.library import DEFAULT_DIR
from logengine.model import BuildingSpec, GeneratedModel, Library

MM3_TO_M3 = 1e-9


@lru_cache(maxsize=8)
def supplier(manufacturer: str) -> dict[str, Any]:
    p = DEFAULT_DIR / manufacturer / "suppliers.json"
    if p.is_file():
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("suppliers"):
            s = d["suppliers"][0]
            return {"id": s.get("id", manufacturer), "name": s.get("name"), "address": s.get("visiting_address"),
                    "quote_request": s.get("quote_request"), "status": s.get("status")}
    return {"id": manufacturer, "name": manufacturer, "address": None, "quote_request": None, "status": "missing"}


def purchase_order_data(spec: BuildingSpec, model: GeneratedModel, plan: dict, lib: Library) -> dict[str, Any]:
    """Rivit katkaisusuunnitelmasta: aihiot (raw) määrineen ja valmiit profiilit vertailutietona."""
    raws = {r.id: r for r in lib.raw_materials}
    profs = {p.id: p for p in lib.profiles}
    raw_lines: dict[tuple, dict] = {}
    for b in plan["bars"]:
        r = raws[b["raw_material_id"]]
        key = (r.id, b["stock_length_mm"])
        ln = raw_lines.setdefault(key, {
            "raw_material_id": r.id, "raw_width_mm": r.width_mm, "raw_height_mm": r.height_mm,
            "length_mm": b["stock_length_mm"], "quantity": 0, "volume_m3": 0.0, "for_profiles": [],
            "species": None, "species_options": [], "data_status": r.status.value})
        ln["quantity"] += 1
        ln["volume_m3"] += r.width_mm * r.height_mm * b["stock_length_mm"] * MM3_TO_M3
        if b["profile_id"] not in ln["for_profiles"]:
            ln["for_profiles"].append(b["profile_id"])
            ln["species_options"] = sorted(set(ln["species_options"]) | set(profs[b["profile_id"]].species))
    prof_lines: dict[str, dict] = {}
    for lg in model.logs:
        p = profs.get(lg.profile_id)
        ln = prof_lines.setdefault(lg.profile_id, {
            "profile_id": lg.profile_id, "product_code": p.product_code if p else None,
            "name": p.name if p else lg.profile_id, "width_mm": p.width_mm if p else None,
            "height_mm": p.height_mm if p else None, "logs": 0, "total_length_m": 0.0, "nominal_volume_m3": 0.0})
        ln["logs"] += 1
        ln["total_length_m"] += lg.length_mm / 1000
        ln["nominal_volume_m3"] += lg.volume_m3
    rl = sorted(raw_lines.values(), key=lambda x: (x["raw_material_id"], x["length_mm"]))
    for x in rl:
        x["volume_m3"] = round(x["volume_m3"], 6)
    pl = [dict(v, total_length_m=round(v["total_length_m"], 3), nominal_volume_m3=round(v["nominal_volume_m3"], 6))
          for _, v in sorted(prof_lines.items())]
    out = {
        "supplier": supplier(spec.manufacturer),
        "manufacturer": spec.manufacturer,
        "library_version": lib.version,
        "spec_hash": model.spec_hash,
        "raw_lines": rl,
        "profile_lines": pl,
        "total_purchased_volume_m3": round(sum(x["volume_m3"] for x in rl), 6),
        "total_nominal_volume_m3": round(sum(x["nominal_volume_m3"] for x in pl), 6),
        "delivery_time": None,          # ei tiedossa (OPEN_QUESTIONS: toimitusaika)
        "minimum_order": None,          # ei tiedossa
        "species_note": "Pintapuulaji (mänty/kuusi) valittava ennen tilausta.",
        "production_blocked": model.production_blocked,
        "status_note": "LUONNOS – ei lähetetty. Lähettäminen vaatii erillisen hyväksynnän (CLAUDE.md §7).",
    }
    st = model.structure
    if st is not None and (st.materials or st.trusses):
        # schema 1.4: kantavat rakenteet EIVÄT kuulu Vaaran hirsitoimitukseen → erillinen toimittaja / ristikkovalmistaja.
        out["structural_lines"] = [
            {"key": m.key, "group": m.group, "category": m.category, "ref": m.ref, "description": m.description,
             "quantity": m.quantity, "unit": m.unit, "count": m.count, "volume_m3": m.volume_m3, "pieces": m.pieces,
             "status": m.status.value} for m in st.materials if m.category != "truss"]
        rsl = st.roof_snow_load
        out["truss_order"] = [
            {"wing_id": t.wing_id, "truss_type": t.truss_type, "type_name_fi": t.type_name_fi, "count": t.count,
             "span_mm": t.span_mm, "pitch_deg": t.pitch_deg, "spacing_mm": t.spacing_mm, "overhang_mm": t.overhang_mm,
             "top_chord_length_mm": t.top_chord_length_mm, "height_mm": t.height_mm, "two_part": t.two_part,
             "min_thickness_mm": t.min_thickness_mm, "min_chord_height_mm": t.min_chord_height_mm,
             "min_web_height_mm": t.min_web_height_mm,
             # lumikuorma ristikkovalmistajalle: s_k (käyttäjän syöttämä) ja katon s (alustava, ei mitoitus)
             "ground_snow_load_kn_m2": t.ground_snow_load_kn_m2, "roof_snow_load_kn_m2": t.roof_snow_load_kn_m2,
             "status": t.status.value} for t in st.trusses]
        out["snow_load"] = {
            "ground_kn_m2": st.snow_load_kn_m2, "ground_status": st.snow_load_status.value,
            "ground_source": st.snow_load_source, "country": rsl.country if rsl is not None else None,
            "roof_kn_m2": rsl.roof_kn_m2 if rsl is not None else None, "mu1": rsl.mu1 if rsl is not None else None,
            "ce": rsl.ce if rsl is not None else None, "ct": rsl.ct if rsl is not None else None,
            "roof_status": rsl.status.value if rsl is not None else "missing",
            "note": ("Alustava tieto ristikkovalmistajalle (SFS-EN 1991-1-3 taulukko 5.2, kinostumaton tapaus); ei "
                     "mitoitus." if rsl is not None else "Lumikuorma puuttuu: ristikkovalmistaja/rakennesuunnittelija "
                     "tarvitsee rakennuspaikan s_k:n.")}
        out["structural_note"] = ("Kantavat rakenteet (sahatavara, liimapuu, kiinnikkeet, aluslaudoitus, aluskate) ja "
                                  "kattoristikot tilataan erikseen, ei Vaaran hirsitoimituksena. Ristikkovalmistaja "
                                  "mitoittaa ristikot; muut osat vaativat rakennesuunnittelijan mitoituksen. LUONNOS.")
    return out

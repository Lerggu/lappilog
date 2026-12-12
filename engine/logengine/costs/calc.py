"""Kustannuslaskenta (CLAUDE.md §7). Kaikki hinnat tulevat pricing-sanakirjasta; esimerkkihinnat merkitään.

Järjestys: sisäiset rivit -> yleiskulut (% sisäisistä suorista kuluista, oma rivi)
-> sisäinen yhteensä -> kate (% sisäisestä kustannuksesta, markup) -> asiakashinta ilman ALV -> ALV.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..library import DEFAULT_DIR, load_library
from ..validate import prepare
from ..model import BuildingSpec, CostBreakdown, CostLine, CuttingPlan, GeneratedModel, Library, Log

MM3_TO_M3 = 1e-9
ITEM_ORDER = ["roof", "terrace", "floor", "foundation", "insulation", "accessories", "hvac_electrical",
              "labour", "packaging", "transport"]
ITEM_LABEL = {
    "roof": "Katto", "terrace": "Terassi", "floor": "Lattia", "foundation": "Perustus", "insulation": "Eristeet",
    "accessories": "Tarvikkeet", "hvac_electrical": "LVI-/sähkövaraukset", "labour": "Työ",
    "packaging": "Pakkaus", "transport": "Kuljetus",
}

# Vaihe 2: katon ja terassin €/m²-oletukset, joita käytetään VAIN, jos hinnastossa ei ole riviä items.roof /
# items.terrace. ESIMERKKIHINTOJA (eivät Vaaran tai minkään toimittajan hintoja); rivi merkitään aina is_example_price.
EXAMPLE_ITEM_DEFAULTS = {
    "roof": {"price": 95.0, "unit": "m2", "is_example": True},
    "terrace": {"price": 120.0, "unit": "m2", "is_example": True},
}


# Uudet salvoslajit (D-007), joille vanhassa hinnastossa ei ole omaa riviä → nurkkasalvoksen hinta.
CNC_PRICE_FALLBACK = {"dovetail_notch": "corner_notch", "city_notch": "corner_notch",
                      "cross_notch": "corner_notch"}   # vaihe 2: väliseinien X-liitos


class MissingPriceError(ValueError):
    """Tarvittavalle hinnalle ei ole hinnastoriviä."""


def load_pricing(manufacturer: str = "vaara", base_dir: Path | None = None) -> dict:
    p = (base_dir or DEFAULT_DIR) / manufacturer / "pricing.json"
    return json.loads(p.read_text(encoding="utf-8"))


def bar_prices(pricing: dict, library: Library, stock_length_mm: float | None = None) -> dict[str, float]:
    """Aihion (tangon) hinta raw_material_id -> € = €/m³ × aihion tilavuus. Syöte optimize_cutting:lle."""
    out = {}
    for r in library.raw_materials:
        e = pricing.get("raw_material", {}).get(r.id)
        if not e:
            continue
        L = stock_length_mm or max(r.standard_lengths_mm)
        out[r.id] = e["price"] * r.width_mm * r.height_mm * L * MM3_TO_M3
    return out


def _line(category, desc, qty, entry, pricing, override=None) -> CostLine:
    price = entry["price"]
    is_ex = entry.get("is_example", pricing.get("is_example", True))
    if isinstance(override, dict):
        price = override.get("unit_price_eur", price)
        is_ex = override.get("is_example_price", is_ex)
    return CostLine(category=category, description=desc, quantity=qty, unit=entry["unit"],
                    unit_price_eur=price, total_eur=qty * price, is_example_price=bool(is_ex))


def model_openings_count(spec: BuildingSpec, library: Library) -> dict[str, int]:
    """Mallissa OLEVAT aukot lajeittain ({"window": n, "door": m}) – BUG-009.

    Lasketaan samasta esikäsittelystä (validate.prepare) kuin generate_model, joten mukana ovat vain
    kelvolliset aukot: error-issuen saaneet (OPENING_AT_JOINT, OPENING_OVERLAP, OPENING_OUTSIDE_WALL,
    OPENING_ABOVE_WALL_TOP, DUPLICATE_ID, virheellisellä/päällekkäisellä seinällä olevat …) jäävät pois,
    kuten ne jäävät pois hirsimallista."""
    out = {"window": 0, "door": 0}
    for fp in prepare(spec, library).floors:
        for ops in fp.openings.values():
            for o in ops:
                out[o.kind.value] = out.get(o.kind.value, 0) + 1
    return out


def calculate_costs(
    logs: list[Log], plan: CuttingPlan, pricing: dict, *,
    openings_count: dict[str, int] | None = None,
    extras: dict[str, Any] | None = None,
    library: Library | None = None,
    spec: BuildingSpec | None = None,
    model: GeneratedModel | None = None,
) -> CostBreakdown:
    """extras: avain (roof/terrace/floor/foundation/insulation/accessories/hvac_electrical/labour/packaging/transport)
    -> määrä (luku) tai {"quantity":..,"unit_price_eur":..,"is_example_price":..}. Puuttuva avain = rivi ohitetaan.

    `model` (vaihe 2, valinnainen): katon lappeiden pinta-ala (model.roof.area_m2) ja terassien pinta-ala
    (model.terraces) lisätään riveiksi kategorioihin "roof" ja "terrace" (€/m²), ellei extras anna samaa avainta
    (extras ohittaa). Jos hinnastossa ei ole items.roof / items.terrace -riviä, käytetään koodin ESIMERKKI-oletusta
    (EXAMPLE_ITEM_DEFAULTS) ja rivi on is_example_price = True.

    Aukot (ikkunat/ovet): anna joko `openings_count` (taaksepäin yhteensopiva, kutsuja vastaa luvuista) TAI
    `spec`, jolloin luvut johdetaan mallissa olevista kelvollisista aukoista (`model_openings_count`, BUG-009).
    Molempia ei saa antaa."""
    lib = library or load_library(pricing.get("manufacturer", "vaara"))
    if spec is not None:
        if openings_count is not None:
            raise ValueError("Anna joko openings_count tai spec, ei molempia.")
        openings_count = model_openings_count(spec, lib)
    lines: list[CostLine] = []

    # raaka-aine: ostettu tilavuus aihioittain
    vol: dict[str, float] = {}
    raws = {r.id: r for r in lib.raw_materials}
    for b in plan.bars:
        r = raws[b.raw_material_id]
        vol[r.id] = vol.get(r.id, 0.0) + r.width_mm * r.height_mm * b.stock_length_mm * MM3_TO_M3
    for rid in sorted(vol):
        e = pricing.get("raw_material", {}).get(rid)
        if not e:
            raise MissingPriceError(f"Aihiolle {rid} ei ole hintaa.")
        lines.append(_line("raw_material", f"Aihio {rid}", vol[rid], e, pricing))

    # höyläys: valmis jm profiileittain (ja hinnastossa joko profiilikohtainen tai default)
    jm: dict[str, float] = {}
    fin: dict[str, float] = {}
    for lg in logs:
        jm[lg.profile_id] = jm.get(lg.profile_id, 0.0) + lg.length_mm / 1000.0
        fin[lg.profile_id] = fin.get(lg.profile_id, 0.0) + lg.volume_m3
    pl = pricing.get("planing", {})
    for pid in sorted(jm):
        e = pl.get(pid) or pl.get("default")
        if not e:
            raise MissingPriceError(f"Höyläyshinta puuttuu profiililta {pid}.")
        qty = jm[pid] if e["unit"] == "jm" else fin[pid]
        lines.append(_line("planing", f"Höyläys {pid}", qty, e, pricing))

    # katkaisu: yksi katkaisu per kappale
    cuts = sum(len(b.pieces) for b in plan.bars)
    if cuts and pricing.get("cross_cutting"):
        lines.append(_line("cross_cutting", "Katkaisu", float(cuts), pricing["cross_cutting"], pricing))

    # CNC: työstöt lajeittain
    ops: dict[str, int] = {}
    for lg in logs:
        for m in lg.machining:
            ops[m.kind.value] = ops.get(m.kind.value, 0) + 1
    for k in sorted(ops):
        e = pricing.get("cnc", {}).get(k)
        desc = f"CNC {k}"
        if not e and k in CNC_PRICE_FALLBACK:
            # Vanhat (organisaation) hinnastot eivät tunne D-007:n uusia salvoslajeja: käytetään nurkkasalvoksen
            # hintaa ja kerrotaan se rivillä. Ei koske muita puuttuvia hintoja (virhe kuten ennenkin).
            fb = CNC_PRICE_FALLBACK[k]
            e = pricing.get("cnc", {}).get(fb)
            desc = f"CNC {k} (hinta: {fb}, oma hinta puuttuu hinnastosta)"
        if not e:
            raise MissingPriceError(f"CNC-työstöhinta puuttuu: {k}.")
        lines.append(_line("cnc", desc, float(ops[k]), e, pricing))

    # ikkunat ja ovet
    for k in sorted(openings_count or {}):
        n = (openings_count or {})[k]
        if not n:
            continue
        e = pricing.get("openings", {}).get(k)
        if not e:
            raise MissingPriceError(f"Aukkotuotteen hinta puuttuu: {k}.")
        lines.append(_line("windows_doors", f"Aukko {k}", float(n), e, pricing))

    # muut: extras-parametrin määrät; katto ja terassi myös mallista (vaihe 2)
    ex = extras or {}
    auto: dict[str, tuple[float, str]] = {}
    if model is not None:
        if model.roof is not None and model.roof.area_m2 > 0:
            auto["roof"] = (model.roof.area_m2, f"Katto, lappeiden pinta-ala ({model.roof.type.value}, mallista)")
        t_area = round(sum(t.area_m2 for t in model.terraces), 3)
        if t_area > 0:
            auto["terrace"] = (t_area, f"Terassit ({len(model.terraces)} kpl, mallista)")
    for k in ITEM_ORDER:
        from_extras = k in ex and ex[k] is not None
        if not from_extras and k not in auto:
            continue
        e = pricing.get("items", {}).get(k)
        label = ITEM_LABEL[k] if from_extras else auto[k][1]
        if not e and k in EXAMPLE_ITEM_DEFAULTS:
            e = EXAMPLE_ITEM_DEFAULTS[k]
            label += " (ESIMERKKI-oletushinta, hinnastossa ei riviä)"
        if not e:
            raise MissingPriceError(f"Hinta puuttuu: {k}.")
        if from_extras:
            o = ex[k]
            qty = float(o["quantity"]) if isinstance(o, dict) else float(o)
            if qty:
                lines.append(_line(k, label, qty, e, pricing, o if isinstance(o, dict) else None))
        else:
            lines.append(_line(k, label, auto[k][0], e, pricing))

    direct = sum(l.total_eur for l in lines)
    oh = float(pricing.get("overhead_pct", 0.0))
    if oh:
        lines.append(CostLine(category="overhead", description=f"Yleiskulut {oh:g} %", quantity=1.0, unit="erä",
                              unit_price_eur=direct * oh / 100.0, total_eur=direct * oh / 100.0,
                              is_example_price=bool(pricing.get("is_example", True))))
    internal = sum(l.total_eur for l in lines)
    margin = float(pricing.get("margin_pct", 0.0))
    vat = float(pricing.get("vat_pct", 25.5))
    excl = internal * (1 + margin / 100.0)
    incl = excl * (1 + vat / 100.0)
    return CostBreakdown(
        internal_lines=lines, internal_total_eur=internal, margin_pct=margin, vat_pct=vat,
        customer_total_excl_vat_eur=excl, customer_total_incl_vat_eur=incl,
        contains_example_prices=any(l.is_example_price for l in lines))

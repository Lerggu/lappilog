"""Kustannuslaskenta (CLAUDE.md §7). Kaikki hinnat tulevat pricing-sanakirjasta; esimerkkihinnat merkitään.

Järjestys: sisäiset rivit -> yleiskulut (% sisäisistä suorista kuluista, oma rivi)
-> sisäinen yhteensä -> kate (% sisäisestä kustannuksesta, markup) -> asiakashinta ilman ALV -> ALV.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Optional

from ..library import DEFAULT_DIR, load_library
from ..validate import prepare
from ..components import find_component
from ..model import (BuildingSpec, ComponentBase, CostBreakdown, CostLine, CuttingPlan, FinishProduct, GeneratedModel,
                     Issue, Library, Log, RoofingProduct, Severity, TrimProduct)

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


# Komponenttirivien kategoriat (CostLine.category)
COMPONENT_COST_CATEGORY = {"windows": "windows", "doors": "doors", "trims": "trims", "chimneys": "chimney",
                           "sauna_heaters": "sauna", "sauna_benches": "sauna",
                           "finishes": "finishes", "roofing": "roofing"}   # schema 1.3
# price_status-alut, joita EI merkitä esimerkkihinnaksi (muut ja puuttuva → is_example_price = True). Julkinen
# vähittäishinta (esim. "public_retail_price_k-rauta_2026") on todellinen hinta, ei esimerkki; se ei silti ole tarjous.
FIRM_PRICE_PREFIXES = ("verified", "list_price", "public_list_price", "public_retail_price", "quoted")
_JM_UNITS = ("jm", "m", "eur/jm", "€/jm", "eur/m", "€/m")
_L_UNITS = ("l", "eur/l", "€/l", "litra")
_M2_UNITS = ("m2", "m²", "eur/m2", "€/m2", "eur/m²", "€/m²")
_PACK_UNITS = ("kpl", "pack", "tlk", "purkki", "astia")


def _component_line(cat: str, item: ComponentBase, qty: float, unit: str, what: str,
                    issues: list[Issue]) -> CostLine:
    """Tuoterivi kirjaston price_eur-hinnalla; puuttuva hinta → summa 0 + COMPONENT_PRICE_MISSING (ei keksitä)."""
    name = f"{item.manufacturer or ''} {item.model or ''}".strip() or item.id
    category = COMPONENT_COST_CATEGORY[cat]
    unit_ok = True
    pu = (item.price_unit or "").lower()
    if cat == "trims":
        unit_ok = pu in (_JM_UNITS if unit == "jm" else ("kpl",))
    elif cat == "finishes":
        unit_ok = pu in (_L_UNITS if unit == "l" else _PACK_UNITS)
    elif cat == "roofing":
        unit_ok = pu in _M2_UNITS
    if item.price_eur is None or not unit_ok:
        why = "hinta puuttuu" if item.price_eur is None else \
            f"hinnan yksikkö '{item.price_unit}' ei vastaa määrän yksikköä {unit}"
        issues.append(Issue(code="COMPONENT_PRICE_MISSING", severity=Severity.warning,
                            message=f"{what}: tuotteen {item.id} {why}; rivin summa 0 € (hinta pyydettävä "
                                    "toimittajalta).", entity_id=item.id))
        return CostLine(category=category, description=f"{what}: {name} ({item.id}) – hinta puuttuu", quantity=qty,
                        unit=unit, unit_price_eur=0.0, total_eur=0.0, is_example_price=False)
    firm = (item.price_status or "").lower().startswith(FIRM_PRICE_PREFIXES)
    return CostLine(category=category, description=f"{what}: {name} ({item.id}), hinta "
                                                   f"{item.price_status or 'tila tuntematon'}",
                    quantity=qty, unit=unit, unit_price_eur=float(item.price_eur), total_eur=qty * float(item.price_eur),
                    is_example_price=not firm)


def component_cost_lines(model: GeneratedModel, lib: Library) -> tuple[list[CostLine], list[Issue], dict[str, int]]:
    """Mallin komponenttituotteet riveiksi (järjestys: kategoria, tuotteen id). Palauttaa myös tuotteella
    hinnoiteltujen aukkojen määrät lajeittain ({"window": n, "door": m}) – niitä ei hinnoitella yleisellä aukkohinnalla.
    Rivi syntyy myös, jos hinta puuttuu (määrä mukana, summa 0)."""
    count: dict[tuple[str, str], float] = {}
    labels = {"windows": "Ikkuna", "doors": "Ovi", "trims": "Vuorilauta", "chimneys": "Savupiippu",
              "sauna_heaters": "Kiuas", "sauna_benches": "Laude", "finishes": "Kuullote", "roofing": "Kate"}
    priced = {"window": 0, "door": 0}
    kpl_trims: set[str] = set()
    for d in model.opening_details:
        if d.product_ref:
            cat, item = find_component(lib, d.product_ref)
            if item is not None and cat in ("windows", "doors"):
                count[(cat, item.id)] = count.get((cat, item.id), 0) + 1
                priced[d.kind.value] += 1
        for t in d.trims:
            if t.total_length_mm <= 0:
                continue
            _, tp = find_component(lib, t.trim_ref)
            if isinstance(tp, TrimProduct) and (tp.price_unit or "").lower() == "kpl" and (tp.length_mm or 0) > 0:
                # kappalehinta: jokainen vuorilaudan osa omista kappaleistaan (ei jatkosten optimointia, luonnos)
                n = sum(math.ceil(p.length_mm / tp.length_mm - 1e-9) for p in t.pieces)
                kpl_trims.add(t.trim_ref)
                count[("trims", t.trim_ref)] = count.get(("trims", t.trim_ref), 0) + n
            else:
                count[("trims", t.trim_ref)] = count.get(("trims", t.trim_ref), 0) + t.total_length_mm / 1000.0
    for f in model.fixtures:
        if f.product_ref:
            cat, item = find_component(lib, f.product_ref)
            if item is not None:
                count[(cat, item.id)] = count.get((cat, item.id), 0) + 1
    # schema 1.3: kuullotteet (litrat tai pakkaukset) ja kate (m² hukan kanssa); määrät luonnosarvoja
    units: dict[tuple[str, str], str] = {}
    if model.finish is not None:
        for sfc in model.finish.surfaces:
            _, it = find_component(lib, sfc.product_ref)
            if not isinstance(it, FinishProduct):
                continue
            key = ("finishes", it.id)
            pu = (it.price_unit or "").lower()
            if pu in _PACK_UNITS and it.pack_sizes_l and len(it.pack_sizes_l) == 1 and sfc.liters is not None:
                q, u = float(math.ceil(sfc.liters / it.pack_sizes_l[0] - 1e-9)), "kpl"
            else:
                q, u = (sfc.liters or 0.0), "l"
            if key in units and units[key] != u:   # pragma: no cover - sama tuote samalla yksiköllä
                continue
            units[key] = u
            count[key] = count.get(key, 0) + q
        rf = model.finish.roofing
        if rf is not None and rf.area_m2 is not None:
            _, it = find_component(lib, rf.product_ref)
            if isinstance(it, RoofingProduct):
                count[("roofing", it.id)] = count.get(("roofing", it.id), 0) + rf.area_m2
                units[("roofing", it.id)] = "m2"
    lines: list[CostLine] = []
    issues: list[Issue] = []
    order = list(COMPONENT_COST_CATEGORY)
    for cat, pid in sorted(count, key=lambda k: (order.index(k[0]), k[1])):
        _, item = find_component(lib, pid)
        qty = round(count[(cat, pid)], 3)
        unit = units.get((cat, pid)) or ("jm" if cat == "trims" and pid not in kpl_trims else "kpl")
        lines.append(_component_line(cat, item, qty, unit, labels[cat], issues))
    return lines, issues, priced


# ------------------------------------------------------------------ kantavat rakenteet (schema 1.4)

STRUCTURE_COST_CATEGORY = {"roof": "roof_structure", "columns_beams": "structural_members",
                           "loft": "loft_structure", "terrace_roof": "terrace_roof"}   # schema 1.6
STRUCTURE_GROUP_LABEL = {"roof": "Kattorakenne", "columns_beams": "Pilarit ja palkit", "loft": "Parvi / välipohja",
                         "terrace_roof": "Terassin katos"}
# Katon €/m²-rivi, kun kantava rakenne hinnoitellaan omina riveinään (ei tuplalaskentaa). ESIMERKKI-oletus vain, jos
# hinnastossa ei ole riviä items.roof_excl_structure (rivi merkitään aina is_example_price).
EXAMPLE_ROOF_EXCL_STRUCTURE = {"price": 57.0, "unit": "m2", "is_example": True}


def _structure_prices(pricing: dict, manufacturer: str) -> tuple[dict, bool]:
    """Hinnaston structure-osio; puuttuessa tiedostohinnaston esimerkkiosio (palauttaa (osio, käytettiinkö oletusta))."""
    st = pricing.get("structure")
    if isinstance(st, dict) and st:
        return st, False
    try:
        return load_pricing(manufacturer).get("structure") or {}, True
    except (OSError, ValueError):     # pragma: no cover - tiedosto puuttuu
        return {}, True


def _truss_entry(bands: Any, span: Optional[float]) -> Optional[dict]:
    if not isinstance(bands, list) or span is None:
        return None
    for b in bands:
        if isinstance(b, dict) and (b.get("max_span_mm") is None or span <= float(b["max_span_mm"]) + 1e-6):
            return b
    return None


def structure_cost_lines(model: GeneratedModel, pricing: dict, lib: Library) -> tuple[list[CostLine], list[Issue]]:
    """Kantavien rakenteiden rivit (StructureResult.materials). Puuttuva hinta → summa 0 + STRUCTURE_PRICE_MISSING
    (entity_id = materiaalin key; konfiguraattori näyttää osan "tarjouksella"). Hinnat: pricing.structure
    (sawn_jm[poikkileikkaus], glulam_m3[materiaali], trusses[tyyppi][jännevälikaista], connectors, sheathing, underlay)."""
    st = model.structure
    if st is None or not st.materials:
        return [], []
    prices, fallback = _structure_prices(pricing, pricing.get("manufacturer", lib.manufacturer))
    from ..structure import find_section
    lines: list[CostLine] = []
    issues: list[Issue] = []
    for m in st.materials:
        e: Optional[dict] = None
        qty = m.quantity
        if m.category == "sawn":
            e = (prices.get("sawn_jm") or {}).get(m.ref)
        elif m.category == "glulam":
            sec = find_section(lib, m.ref)
            e = (prices.get("glulam_m3") or {}).get(sec.material if sec else "")
        elif m.category == "truss":
            e = _truss_entry((prices.get("trusses") or {}).get(m.ref), m.span_mm)
        elif m.category == "connector":
            e = (prices.get("connectors") or {}).get(m.ref)
        elif m.category == "sheathing":
            e = (prices.get("sheathing") or {}).get(m.ref)
        elif m.category == "underlay":
            e = (prices.get("underlay") or {}).get(m.ref)
        misc_fallback = False
        if m.category == "misc":
            # schema 1.6: parven lattia ja kaide, katoksen kate. Organisaation hinnastosta puuttuva rivi → tiedoston
            # ESIMERKKIrivi (merkitään), ei nollaa.
            e = (prices.get("misc") or {}).get(m.ref)
            if not isinstance(e, dict) and not fallback:
                try:
                    e = ((load_pricing(pricing.get("manufacturer", lib.manufacturer)).get("structure") or {})
                         .get("misc") or {}).get(m.ref)
                    misc_fallback = isinstance(e, dict)
                except (OSError, ValueError):     # pragma: no cover
                    e = None
        cat = STRUCTURE_COST_CATEGORY[m.group]
        desc = f"{STRUCTURE_GROUP_LABEL[m.group]}: {m.description}"
        if not isinstance(e, dict) or e.get("price") is None or e.get("unit") != m.unit:
            why = "hinta puuttuu (tarjouksella)" if not isinstance(e, dict) or e.get("price") is None else \
                f"hinnan yksikkö {e.get('unit')} ei vastaa määrän yksikköä {m.unit}"
            issues.append(Issue(code="STRUCTURE_PRICE_MISSING", severity=Severity.warning, entity_id=m.key,
                                message=f"{desc}: {why}; rivin summa 0 € (hinta pyydettävä toimittajalta)."))
            lines.append(CostLine(category=cat, description=f"{desc} – hinta puuttuu", quantity=qty, unit=m.unit,
                                  unit_price_eur=0.0, total_eur=0.0, is_example_price=False))
            continue
        if fallback or misc_fallback:
            desc += " (ESIMERKKI-oletushinta, hinnastossa ei riviä)"
        price = float(e["price"])
        lines.append(CostLine(category=cat, description=desc, quantity=qty, unit=m.unit, unit_price_eur=price,
                              total_eur=qty * price,
                              is_example_price=bool(e.get("is_example", pricing.get("is_example", True)) or fallback
                                                    or misc_fallback)))
    return lines, issues


def foundation_cost_lines(model: GeneratedModel, pricing: dict, lib: Library) -> tuple[list[CostLine], list[Issue]]:
    """Valitun perustuksen rivit (model.foundation.quantities × pricing.foundation_types.<system>.<key>). Organisaation
    hinnastosta puuttuva perustustapa → tiedostohinnaston ESIMERKKIrivit; puuttuva hinta → summa 0 +
    FOUNDATION_PRICE_MISSING (ei keksitä)."""
    fd = model.foundation
    if fd is None:
        return [], []
    prices = (pricing.get("foundation_types") or {}).get(fd.system.value)
    fallback = not isinstance(prices, dict)
    if fallback:
        try:
            prices = (load_pricing(pricing.get("manufacturer", lib.manufacturer)).get("foundation_types") or {}) \
                .get(fd.system.value)
        except (OSError, ValueError):     # pragma: no cover - tiedosto puuttuu
            prices = None
    lines: list[CostLine] = []
    issues: list[Issue] = []
    for q in fd.quantities:
        e = (prices or {}).get(q.key)
        desc = f"{fd.name}: {q.description}"
        if not isinstance(e, dict) or e.get("price") is None or e.get("unit") != q.unit:
            issues.append(Issue(code="FOUNDATION_PRICE_MISSING", severity=Severity.warning, entity_id=f"foundation:{q.key}",
                                message=f"{desc}: hinta puuttuu; rivin summa 0 € (tarjouksella)."))
            lines.append(CostLine(category="foundation", description=f"{desc} – hinta puuttuu", quantity=q.quantity,
                                  unit=q.unit, unit_price_eur=0.0, total_eur=0.0, is_example_price=False))
            continue
        ln = _line("foundation", desc, q.quantity, e, pricing)
        lines.append(ln.model_copy(update={"is_example_price": True}) if fallback else ln)
    return lines, issues


def roof_structure_priced(model: Optional[GeneratedModel]) -> bool:
    """Hinnoitellaanko katon kantava rakenne omina riveinään (→ katon €/m²-rivi ilman rakennetta)."""
    st = model.structure if model is not None else None
    return st is not None and st.system is not None and st.system.value != "none" and \
        any(m.source == "roof" for m in st.members)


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

    # schema 1.2: komponenttikirjaston tuotteet (aukkotuotteet, vuorilaudat, savupiiput, kiukaat, lauteet)
    comp_lines: list[CostLine] = []
    comp_issues: list[Issue] = []
    if model is not None:
        comp_lines, comp_issues, priced = component_cost_lines(model, lib)
        if openings_count and any(priced.values()):
            # tuotteella hinnoitellut aukot eivät saa yleistä aukkohintaa (ei tuplalaskentaa)
            openings_count = {k: max(0, n - priced.get(k, 0)) for k, n in openings_count.items()}

    # ikkunat ja ovet
    for k in sorted(openings_count or {}):
        n = (openings_count or {})[k]
        if not n:
            continue
        e = pricing.get("openings", {}).get(k)
        if not e:
            raise MissingPriceError(f"Aukkotuotteen hinta puuttuu: {k}.")
        lines.append(_line("windows_doors", f"Aukko {k}", float(n), e, pricing))
    lines += comp_lines
    # schema 1.4: kantavat rakenteet (kattorakenne, pilarit ja palkit)
    str_lines, str_issues = structure_cost_lines(model, pricing, lib) if model is not None else ([], [])
    lines += str_lines
    comp_issues = comp_issues + str_issues
    # valittu perustus; extras.foundation (käsin annettu määrä) ohittaa mallin rivit (ei tuplalaskentaa)
    if model is not None and (extras or {}).get("foundation") is None:
        fd_lines, fd_issues = foundation_cost_lines(model, pricing, lib)
        lines += fd_lines
        comp_issues = comp_issues + fd_issues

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
        if k == "roof" and not from_extras and roof_structure_priced(model):
            # kantava rakenne, aluslaudoitus ja aluskate ovat omina riveinään → katon muut osat (ei tuplalaskentaa)
            e = pricing.get("items", {}).get("roof_excl_structure")
            label = (f"Katto ilman kantavaa rakennetta (kate, eristys, tarvikkeet), lappeiden pinta-ala "
                     f"({model.roof.type.value}, mallista)")
            if not e:
                e = EXAMPLE_ROOF_EXCL_STRUCTURE
                label += " (ESIMERKKI-oletushinta, hinnastossa ei riviä)"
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
        contains_example_prices=any(l.is_example_price for l in lines), issues=comp_issues)

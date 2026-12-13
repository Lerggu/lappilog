"""Tarjouksen rahalaskenta: Decimal ja kokonaislukusentit, ei float-pyöristysvirheitä (CLAUDE.md §7).

Sisäinen kustannus (cost_cents) → kate (margin_pct, rivikohtainen tai yleinen) → asiakashinta ilman ALV
(price_cents) → ALV (rivin tai tarjouksen vat_pct, ryhmiteltynä verokannoittain) → yhteensä.
Pyöristys: ROUND_HALF_UP täysiin senteihin, rivi kerrallaan; summat ovat rivien summia, joten
rivit täsmäävät aina summaan. Laskenta on deterministinen.
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Optional

CENT = Decimal("0.01")
QTY_Q = Decimal("0.0001")
PCT_Q = Decimal("0.01")

CATEGORY_LABELS = {
    "raw_material": "Raaka-aine", "planing": "Höyläys", "cross_cutting": "Katkaisu", "cnc": "CNC / työstöt",
    "openings": "Aukot", "windows": "Ikkunat", "doors": "Ovet", "roof": "Katto", "floor": "Lattia",
    "foundation": "Perustukset", "insulation": "Eristeet", "accessories": "Tarvikkeet",
    "hvac_electrical": "LVI- ja sähkövaraukset", "labour": "Työ", "packaging": "Pakkaus", "transport": "Kuljetus",
    "terrace": "Terassi", "overhead": "Yleiskulut", "other": "Muut",
}
CATEGORY_ORDER = list(CATEGORY_LABELS)
CATEGORIES = tuple(CATEGORY_LABELS)

# moottorin CostLine.category -> tarjouskategoria. Tuntematon -> "other" (joustava; uudet kategoriat eivät kaada).
ENGINE_CATEGORY_MAP = {
    "raw_material": "raw_material", "planing": "planing", "cross_cutting": "cross_cutting", "cnc": "cnc",
    "roof": "roof", "floor": "floor", "foundation": "foundation", "insulation": "insulation",
    "accessories": "accessories", "hvac_electrical": "hvac_electrical", "labour": "labour",
    "packaging": "packaging", "transport": "transport", "terrace": "terrace", "overhead": "overhead",
    "openings": "openings", "windows": "windows", "doors": "doors",
}


def D(v: Any) -> Decimal:
    """Luku Decimaliksi ilman float-binäärivirhettä (float → lyhin desimaaliesitys)."""
    if isinstance(v, Decimal):
        return v
    if isinstance(v, float):
        return Decimal(repr(v))
    return Decimal(str(v))


def to_cents(amount_eur: Decimal) -> int:
    return int((amount_eur * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def pct_str(p: Decimal) -> str:
    return format(p.quantize(PCT_Q, rounding=ROUND_HALF_UP), "f")


def engine_category(line: dict) -> str:
    """Moottoririvin kategoria. 'windows_doors' jaetaan kuvauksen perusteella ikkunoihin ja oviin."""
    cat = line.get("category", "")
    if cat == "windows_doors":
        desc = str(line.get("description", "")).lower()
        return "windows" if desc.endswith("window") else "doors" if desc.endswith("door") else "openings"
    return ENGINE_CATEGORY_MAP.get(cat, "other")


_PAREN = re.compile(r"\s*\((?:hinta|oma hinta)[^)]*\)", re.I)


def customer_description(line: dict) -> str:
    """Asiakasversion kuvaus: ei sisäisiä hinnoitteluhuomautuksia eikä prosenttiosuuksia (yleiskulut)."""
    if line["category"] == "overhead":
        return "Yleiskulut"
    return _PAREN.sub("", str(line["description"])).strip()


def engine_lines(costs: dict) -> list[dict]:
    """CostBreakdown.internal_lines -> tarjousrivit (kate asetetaan myöhemmin)."""
    out = []
    for i, l in enumerate(costs["internal_lines"], start=1):
        qty = D(l["quantity"]).quantize(QTY_Q, rounding=ROUND_HALF_UP)
        unit_price = D(l["unit_price_eur"])
        out.append({
            "id": f"E{i}", "source": "engine", "category": engine_category(l), "source_category": l["category"],
            "description": str(l["description"]), "quantity": format(qty, "f"), "unit": str(l["unit"]),
            "unit_cost_eur": format(unit_price, "f"), "cost_cents": to_cents(qty * unit_price),
            "margin_pct": None, "vat_pct": None, "is_example_price": bool(l.get("is_example_price", True)),
        })
    return out


def manual_line(idx: int, m: dict) -> dict:
    qty = D(m["quantity"]).quantize(QTY_Q, rounding=ROUND_HALF_UP)
    unit_cost = D(m["unit_cost_eur"])
    return {
        "id": f"M{idx}", "source": "manual", "category": m["category"], "source_category": None,
        "description": str(m["description"]).strip(), "quantity": format(qty, "f"), "unit": str(m["unit"]).strip(),
        "unit_cost_eur": format(unit_cost, "f"), "cost_cents": to_cents(qty * unit_cost),
        "margin_pct": None if m.get("margin_pct") is None else pct_str(D(m["margin_pct"])),
        "vat_pct": None if m.get("vat_pct") is None else pct_str(D(m["vat_pct"])),
        "is_example_price": bool(m.get("is_example_price", False)),
    }


def price_lines(lines: list[dict], general_margin_pct: Decimal, vat_pct: Decimal) -> list[dict]:
    """Täydentää rivit: effective margin, price_cents (ilman ALV), vat_pct. Palauttaa uudet dictit."""
    out = []
    for l in lines:
        l = dict(l)
        own = l.get("margin_pct")
        margin = D(own) if own is not None else general_margin_pct
        l["margin_overridden"] = own is not None
        l["effective_margin_pct"] = pct_str(margin)
        l["price_cents"] = to_cents(Decimal(l["cost_cents"]) / 100 * (1 + margin / 100))
        l["effective_vat_pct"] = pct_str(D(l["vat_pct"]) if l.get("vat_pct") is not None else vat_pct)
        out.append(l)
    return out


def totals(lines: Iterable[dict]) -> dict[str, Any]:
    """Summat riveistä (lines täydennetty price_lines:llä)."""
    lines = list(lines)
    cost = sum(l["cost_cents"] for l in lines)
    net = sum(l["price_cents"] for l in lines)
    by_rate: dict[str, int] = {}
    for l in lines:
        by_rate[l["effective_vat_pct"]] = by_rate.get(l["effective_vat_pct"], 0) + l["price_cents"]
    breakdown = []
    for rate in sorted(by_rate, key=Decimal):
        n = by_rate[rate]
        v = to_cents(Decimal(n) / 100 * D(rate) / 100)
        breakdown.append({"vat_pct": rate, "net_cents": n, "vat_cents": v, "gross_cents": n + v})
    vat = sum(b["vat_cents"] for b in breakdown)
    cats: dict[str, dict[str, int]] = {}
    for l in lines:
        c = cats.setdefault(l["category"], {"cost_cents": 0, "net_cents": 0})
        c["cost_cents"] += l["cost_cents"]
        c["net_cents"] += l["price_cents"]
    by_category = [{"category": k, "label": CATEGORY_LABELS.get(k, k), **cats[k]}
                   for k in sorted(cats, key=lambda k: CATEGORY_ORDER.index(k) if k in CATEGORY_ORDER else 999)]
    return {"cost_cents": cost, "margin_cents": net - cost, "net_cents": net, "vat_cents": vat,
            "gross_cents": net + vat, "vat_breakdown": breakdown, "by_category": by_category}


def recompute(lines: list[dict], general_margin_pct: Decimal, vat_pct: Decimal) -> tuple[list[dict], dict]:
    priced = price_lines(lines, general_margin_pct, vat_pct)
    return priced, totals(priced)


def eur(cents: Optional[int]) -> Optional[float]:
    return None if cents is None else float(Decimal(cents) / 100)


# ------------------------------------------------------------------ näyttövaluutta (vaihe 5)

FX_RATE_Q = Decimal("0.000001")


def fx_convert(cents: int, rate: Decimal) -> int:
    """FX_ROUND_HALF_UP: EUR-sentit × käsin syötetty kurssi (näyttövaluutan yksikköä / 1 EUR), pyöristys
    ROUND_HALF_UP kokonaisiin pienimpiin yksiköihin (2 desimaalia kaikilla tuetuilla valuutoilla EUR/SEK/NOK)."""
    return int((Decimal(cents) * rate).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def display_totals(t: dict[str, Any], currency: str, rate: Decimal, source: Optional[str]) -> dict[str, Any]:
    """Informatiivinen muunnos tarjouksen summista. EUR on tarjouksen valuutta; kurssi on aina käsin syötetty
    (ei ulkoista kurssirajapintaa). Brutto = netto + ALV muunnettuina, jotta yhteenlasku täsmää."""
    vb = [{"vat_pct": b["vat_pct"], "net_minor": fx_convert(b["net_cents"], rate),
           "vat_minor": fx_convert(b["vat_cents"], rate)} for b in t["vat_breakdown"]]
    net = fx_convert(t["net_cents"], rate)
    vat = sum(b["vat_minor"] for b in vb)
    return {"currency": currency, "fx_rate": format(rate.quantize(FX_RATE_Q).normalize(), "f"), "fx_source": source,
            "fx_rate_entered_manually": True, "rounding": "FX_ROUND_HALF_UP", "indicative": True,
            "totals": {"net_minor": net, "vat_minor": vat, "gross_minor": net + vat, "vat_breakdown": vb}}

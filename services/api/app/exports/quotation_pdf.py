"""Tarjouksen PDF (reportlab): asiakasversio ja sisäinen versio.

Syötteenä on `services.quotations.view_json`-tulos samalle variantille, joten asiakasversio ei voi sisältää
sisäisiä kustannuksia tai katteita (niitä ei ole datassa). Sisäinen versio leimataan "SISÄINEN – EI ASIAKKAALLE".
"""
from __future__ import annotations

import io
from decimal import Decimal
from typing import Any

from reportlab.lib.units import mm
from reportlab.platypus import Spacer

from .pdf import STATUS_FI as DESIGN_STATUS_FI
from .pdf import P, T, _doc, _Frame, _styles, _table, fmt

EXAMPLE_STAMP = "ESIMERKKIHINTA – EI SITOVA"


def _eur(cents: int) -> str:
    return fmt(float(Decimal(cents) / 100), 2) + " €"


def _qty(s: str) -> str:
    d = Decimal(s)
    return fmt(float(d), 0 if d == d.to_integral() else 2)


def quotation_pdf(*, view: dict[str, Any], project_name: str, customer_label: str | None = None) -> bytes:
    variant = view["variant"]
    d = view["data"]
    internal = variant == "internal"
    S = _styles()
    buf = io.BytesIO()
    example = view["contains_example_prices"]
    stamp = ("SISÄINEN – EI ASIAKKAALLE" if internal else (EXAMPLE_STAMP if example else f"TARJOUS {view['number']}"))
    extra = (EXAMPLE_STAMP + " · " if internal and example else "") + f"tila: {view['status_label']}"
    frame = _Frame(f"AI Log Designer – tarjous {view['number']}", project_name, view["version"],
                   d.get("design_status") or "draft", stamp, extra)
    doc = _doc(buf, f"{project_name} – tarjous {view['number']}")
    story: list = [P(f"Tarjous {view['number']}" + (" (sisäinen laskelma)" if internal else ""), S["h1"]),
                   P(f"Revisio {view['revision']} · suunnitelman versio {view['version']} · spec-hash "
                     f"{(view.get('spec_hash') or '')[:12] or '–'}", S["small"])]
    if example:
        story.append(P(EXAMPLE_STAMP + ". Hinnat ovat esimerkkejä, eivät valmistajan hinnastoa.", S["warn"]))
    if view["status"] in ("stale", "expired", "superseded"):
        story.append(P(f"HUOM: tarjous on {view['status_label']} – ei voimassa.", S["warn"]))
    story.append(Spacer(1, 4))

    info = [["Projekti", project_name], ["Asiakas", d.get("customer_name") or customer_label or "– (täydennettävä)"],
            ["Suunnitelman versio", str(d.get("project_version") or view["version"])],
            ["Suunnitelman tarkastusstatus", DESIGN_STATUS_FI.get(d.get("design_status") or "draft",
                                                                  d.get("design_status") or "luonnos")],
            ["Tarjouksen tila", view["status_label"]], ["Voimassa asti", view.get("valid_until") or "–"],
            ["Laadittu", (view.get("created_at") or "")[:10] or "–"], ["Valuutta / ALV", f"EUR / {d['vat_pct']} %"]]
    if internal:
        info.append(["Yleinen kate", f"{d['general_margin_pct']} %"])
    story.append(_table([[T(a), T(b)] for a, b in info], [55 * mm, 125 * mm], font_size=8, header=False))

    scope = d.get("delivery_scope")
    story.append(P("Toimitussisältö", S["h2"]))
    if scope:
        story.append(P(f"{scope['label']} ({scope['code']})" + (f" – {scope['description']}" if scope.get("description")
                                                                 else ""), S["body"]))
        for x in scope.get("includes", []):
            story.append(P("+ " + x, S["body"]))
        for x in scope.get("excludes", []):
            story.append(P("– ei sisälly: " + x, S["body"]))
    else:
        story.append(P("Toimitussisältöä ei ole määritelty (täydennettävä ennen tarjouksen lähettämistä).", S["warn"]))

    # rivit kategorioittain
    story.append(P("Tarjouksen rivit", S["h2"]))
    if internal:
        head = ["Nro", "Kuvaus", "Määrä", "Yks.", "Kustannus €", "Kate %", "Hinta €", "ALV %", "Huom."]
        widths = [10, 56, 15, 10, 21, 12, 21, 11, 24]
    else:
        head = ["Nro", "Kuvaus", "Määrä", "Yks.", "Hinta (alv 0 %) €", "ALV %", "Huom."]
        widths = [10, 70, 18, 13, 35, 14, 20]
    rows = [head]
    cats = []
    for l in d["lines"]:
        if l["category"] not in cats:
            cats.append(l["category"])
    order = [c["category"] for c in d["category_totals"]]
    for cat in order:
        ls = [l for l in d["lines"] if l["category"] == cat]
        label = ls[0]["category_label"]
        rows.append(["", label.upper()] + [""] * (len(head) - 2))
        for l in ls:
            note = "ESIMERKKIHINTA" if l["is_example_price"] else ""
            if internal:
                rows.append([l["id"], l["description"], _qty(l["quantity"]), l["unit"],
                             fmt(l["cost_cents"] / 100, 2), l["margin_pct"], fmt(l["net_cents"] / 100, 2),
                             l["vat_pct"], note])
            else:
                rows.append([l["id"], l["description"], _qty(l["quantity"]), l["unit"],
                             fmt(l["net_cents"] / 100, 2), l["vat_pct"], note])
        ct = next(c for c in d["category_totals"] if c["category"] == cat)
        if internal:
            rows.append(["", f"Yhteensä: {label}", "", "", fmt(ct["cost_cents"] / 100, 2), "",
                         fmt(ct["net_cents"] / 100, 2), "", ""])
        else:
            rows.append(["", f"Yhteensä: {label}", "", "", fmt(ct["net_cents"] / 100, 2), "", ""])
    story.append(_table([[T(c) for c in r] for r in rows], [w * mm for w in widths], font_size=6.5,
                        align_right_from=2))

    # summat ja ALV-erittely
    t = d["totals"]
    story.append(P("Yhteenveto ja ALV-erittely", S["h2"]))
    srows = [["Erä", "€"]]
    if internal:
        srows += [["Sisäinen kustannus yhteensä", fmt(t["cost_cents"] / 100, 2)],
                  ["Kate yhteensä", fmt(t["margin_cents"] / 100, 2)]]
    srows.append(["Hinta yhteensä (alv 0 %)", fmt(t["net_cents"] / 100, 2)])
    for b in t["vat_breakdown"]:
        srows.append([f"ALV {b['vat_pct']} % (veron peruste {fmt(b['net_cents'] / 100, 2)} €)",
                      fmt(b["vat_cents"] / 100, 2)])
    srows += [["ALV yhteensä", fmt(t["vat_cents"] / 100, 2)], ["Yhteensä sis. ALV", fmt(t["gross_cents"] / 100, 2)]]
    story.append(_table([[T(c) for c in r] for r in srows], [120 * mm, 40 * mm], font_size=8, align_right_from=1))

    story.append(P("Ehdot", S["h2"]))
    story.append(P(d.get("terms") or "Ehtoja ei ole määritelty (täydennettävä ennen tarjouksen lähettämistä).",
                   S["body"]))
    if d.get("notes"):
        story += [P("Huomautukset", S["h2"]), P(d["notes"], S["body"])]
    if internal and d.get("internal_notes"):
        story += [P("Sisäiset huomautukset", S["h2"]), P(d["internal_notes"], S["body"])]
    if internal and d.get("warnings"):
        story += [P("Tarkistettavaa: " + ", ".join(d["warnings"]), S["warn"])]
    story.append(P("Varaumat", S["h2"]))
    for x in d.get("disclaimers", []):
        story.append(P("• " + x, S["body"]))
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()

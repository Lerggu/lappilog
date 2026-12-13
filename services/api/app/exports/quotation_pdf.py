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

from ..i18n import pdf_text
from .pdf import P, T, _doc, _Frame, _styles, _table, fmt

EXAMPLE_STAMP = "ESIMERKKIHINTA – EI SITOVA"
CURRENCY_SYMBOL = {"EUR": "€"}


def _vat_disclaimers(d: dict, view: dict, L) -> list[str]:
    """Varaumat valitulla kielellä (fi: tallennetut tekstit sellaisenaan, ks. kutsuja)."""
    out = []
    if d.get("contains_example_prices"):
        out.append(L("q.d.example"))
    out.append(L("q.d.structural"))
    st = L("status." + (d.get("design_status") or "draft"))
    out.append(L("q.d.status_blocked", status=st) if d.get("production_blocked") else L("q.d.status", status=st))
    out.append(L("q.d.version", version=d.get("project_version") or view["version"]))
    if d.get("vat_source") == "country_profile" and d.get("vat_status") != "verified":
        out.append(L("q.d.vat_provisional", pct=d["vat_pct"]))
    return out


def _eur(cents: int) -> str:
    return fmt(float(Decimal(cents) / 100), 2) + " €"


def _qty(s: str) -> str:
    d = Decimal(s)
    return fmt(float(d), 0 if d == d.to_integral() else 2)


def quotation_pdf(*, view: dict[str, Any], project_name: str, customer_label: str | None = None,
                  lang: str = "fi") -> bytes:
    """`lang` (vaihe 5): fi/sv/en/de. Staattiset tekstit sanastosta; rivien kuvaukset, ehdot ja huomautukset sellaisenaan."""
    L = pdf_text(lang)
    variant = view["variant"]
    d = view["data"]
    internal = variant == "internal"
    S = _styles()
    buf = io.BytesIO()
    example = view["contains_example_prices"]
    status_label = L("qstatus." + view["status"])
    if status_label == "qstatus." + view["status"]:
        status_label = view["status_label"]
    stamp = (L("stamp.internal") if internal else (L("stamp.example") if example else L("stamp.offer", number=view["number"])))
    extra = (L("stamp.example") + " · " if internal and example else "") + L("q.extra_status", status=status_label)
    frame = _Frame(L("q.frame_title", number=view["number"]), project_name, view["version"],
                   d.get("design_status") or "draft", stamp, extra, lang=lang)
    doc = _doc(buf, L("q.doc_title", project=project_name, number=view["number"]), lang)
    story: list = [P(L("q.h1", number=view["number"]) + (L("q.internal_suffix") if internal else ""), S["h1"]),
                   P(L("q.meta", revision=view["revision"], version=view["version"],
                       hash=(view.get("spec_hash") or "")[:12] or "–"), S["small"])]
    if example:
        story.append(P(L("stamp.example") + ". " + L("q.example_text"), S["warn"]))
    if view["status"] in ("stale", "expired", "superseded"):
        story.append(P(L("q.not_valid", status=status_label), S["warn"]))
    story.append(Spacer(1, 4))

    from logengine.countries import get_country
    country = d.get("country")
    cprof = get_country(country)
    country_name = (cprof["name"].get(lang) or cprof["name"]["en"]) if cprof else (country or "–")
    design_st = L("status." + (d.get("design_status") or "draft"))
    info = [[L("q.info.project"), project_name],
            [L("q.info.customer"), d.get("customer_name") or customer_label or L("q.info.customer_missing")],
            [L("q.info.version"), str(d.get("project_version") or view["version"])],
            [L("q.info.design_status"), (d.get("design_status") or "luonnos") if design_st.startswith("status.") else design_st],
            [L("q.info.status"), status_label], [L("q.info.valid_until"), view.get("valid_until") or "–"],
            [L("q.info.created"), (view.get("created_at") or "")[:10] or "–"],
            [L("q.info.currency_vat"), f"{d.get('currency', 'EUR')} / {d['vat_pct']} %"]]
    if country:
        info.append([L("q.info.country"), country_name])
    if internal:
        info.append([L("q.info.margin"), f"{d['general_margin_pct']} %"])
    story.append(_table([[T(a), T(b)] for a, b in info], [55 * mm, 125 * mm], font_size=8, header=False))

    scope = d.get("delivery_scope")
    story.append(P(L("q.h_scope"), S["h2"]))
    if scope:
        story.append(P(f"{scope['label']} ({scope['code']})" + (f" – {scope['description']}" if scope.get("description")
                                                                 else ""), S["body"]))
        for x in scope.get("includes", []):
            story.append(P("+ " + x, S["body"]))
        for x in scope.get("excludes", []):
            story.append(P(L("q.excludes") + x, S["body"]))
    else:
        story.append(P(L("q.no_scope"), S["warn"]))

    # rivit kategorioittain
    story.append(P(L("q.h_lines"), S["h2"]))
    if internal:
        head = L("q.head_internal")
        widths = [10, 56, 15, 10, 21, 12, 21, 11, 24]
    else:
        head = L("q.head_customer")
        widths = [10, 70, 18, 13, 35, 14, 20]
    rows = [head]
    cats = []
    for l in d["lines"]:
        if l["category"] not in cats:
            cats.append(l["category"])
    order = [c["category"] for c in d["category_totals"]]
    for cat in order:
        ls = [l for l in d["lines"] if l["category"] == cat]
        label = L("cat." + cat)
        if label == "cat." + cat:
            label = ls[0]["category_label"]
        rows.append(["", label.upper()] + [""] * (len(head) - 2))
        for l in ls:
            note = L("example_note") if l["is_example_price"] else ""
            if internal:
                rows.append([l["id"], l["description"], _qty(l["quantity"]), l["unit"],
                             fmt(l["cost_cents"] / 100, 2), l["margin_pct"], fmt(l["net_cents"] / 100, 2),
                             l["vat_pct"], note])
            else:
                rows.append([l["id"], l["description"], _qty(l["quantity"]), l["unit"],
                             fmt(l["net_cents"] / 100, 2), l["vat_pct"], note])
        ct = next(c for c in d["category_totals"] if c["category"] == cat)
        if internal:
            rows.append(["", L("q.cat_total", label=label), "", "", fmt(ct["cost_cents"] / 100, 2), "",
                         fmt(ct["net_cents"] / 100, 2), "", ""])
        else:
            rows.append(["", L("q.cat_total", label=label), "", "", fmt(ct["net_cents"] / 100, 2), "", ""])
    story.append(_table([[T(c) for c in r] for r in rows], [w * mm for w in widths], font_size=6.5,
                        align_right_from=2))

    # summat ja ALV-erittely
    t = d["totals"]
    story.append(P(L("q.h_totals"), S["h2"]))
    srows = [L("q.sum.head")]
    if internal:
        srows += [[L("q.sum.cost"), fmt(t["cost_cents"] / 100, 2)],
                  [L("q.sum.margin"), fmt(t["margin_cents"] / 100, 2)]]
    srows.append([L("q.sum.net"), fmt(t["net_cents"] / 100, 2)])
    for b in t["vat_breakdown"]:
        srows.append([L("q.sum.vat_row", pct=b["vat_pct"], base=fmt(b["net_cents"] / 100, 2)),
                      fmt(b["vat_cents"] / 100, 2)])
    srows += [[L("q.sum.vat_total"), fmt(t["vat_cents"] / 100, 2)], [L("q.sum.gross"), fmt(t["gross_cents"] / 100, 2)]]
    story.append(_table([[T(c) for c in r] for r in srows], [120 * mm, 40 * mm], font_size=8, align_right_from=1))

    disp = d.get("display")
    if disp:      # vaihe 5: viitteellinen näyttövaluutta käsin syötetyllä kurssilla; EUR on sitova
        dt = disp["totals"]
        cur = disp["currency"]
        src = f", {disp['fx_source']}" if disp.get("fx_source") else ""
        story.append(P(L("q.display.h"), S["h2"]))
        story.append(P(L("q.display.note", rate=disp["fx_rate"], cur=cur, source=src), S["small"]))
        drows = [[h.format(cur=cur) for h in L("q.display.head")],
                 [L("q.sum.net"), fmt(dt["net_minor"] / 100, 2)], [L("q.sum.vat_total"), fmt(dt["vat_minor"] / 100, 2)],
                 [L("q.sum.gross"), fmt(dt["gross_minor"] / 100, 2)]]
        story.append(_table([[T(c) for c in r] for r in drows], [120 * mm, 40 * mm], font_size=8, align_right_from=1))

    story.append(P(L("q.h_terms"), S["h2"]))
    story.append(P(d.get("terms") or L("q.no_terms"), S["body"]))
    if d.get("notes"):
        story += [P(L("q.h_notes"), S["h2"]), P(d["notes"], S["body"])]
    if internal and d.get("internal_notes"):
        story += [P(L("q.h_internal_notes"), S["h2"]), P(d["internal_notes"], S["body"])]
    if internal and d.get("warnings"):
        story += [P(L("q.to_check") + ", ".join(d["warnings"]), S["warn"])]
    story.append(P(L("q.h_disclaimers"), S["h2"]))
    for x in (d.get("disclaimers", []) if lang == "fi" else _vat_disclaimers(d, view, L)):
        story.append(P("• " + x, S["body"]))
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buf.getvalue()

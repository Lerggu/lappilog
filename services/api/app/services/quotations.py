"""Tarjoukset (kehitysvaihe 2; CLAUDE.md §7, §8, §10, §14).

Tilakone: draft → reviewed (omistaja) → sent (vain tila, ei sähköpostia) → accepted | rejected;
expired (voimassaolo päättynyt) ja stale (suunnitelma muuttui tarjouksen jälkeen) ovat päättäviä tiloja,
superseded = korvattu uudemmalla revisiolla. Hyväksyntä vain reviewed/sent-tilasta.
Asiakasversio (`variant="customer"`) muodostetaan erillisellä serialisoinnilla, joka ei sisällä kustannuksia,
katteita eikä sisäisiä huomautuksia. Sisäinen versio vaatii owner/designer-roolin.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from logengine.model import BuildingSpec, GeneratedModel
from logengine.ops import ToolError
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..db.models import Project, ProjectVersion, Quotation
from ..errors import ApiError, forbidden, not_found
from . import engine as eng
from . import quotation_calc as qc
from .audit import audit

OPEN_STATUSES = ("draft", "reviewed", "sent")
FINAL_STATUSES = ("accepted", "rejected", "expired", "stale", "superseded")
STATUS_FI = {"draft": "luonnos", "reviewed": "tarkastettu", "sent": "lähetetty", "accepted": "hyväksytty",
             "rejected": "hylätty", "expired": "vanhentunut (voimassaolo päättynyt)",
             "stale": "vanhentunut (suunnitelma muuttui)", "superseded": "korvattu uudemmalla"}
TRANSITIONS = {"review": ("draft",), "send": ("reviewed",), "accept": ("reviewed", "sent"),
               "reject": ("reviewed", "sent")}
TARGET = {"review": "reviewed", "send": "sent", "accept": "accepted", "reject": "rejected"}
EXAMPLE_NOTICE = "ESIMERKKIHINTA – EI SITOVA"
STRUCTURAL_NOTICE = ("AI ei korvaa pätevää suunnittelijaa. Rakennesuunnittelu ja rakennelaskenta tehdään erikseen; "
                     "tämä tarjous ei sisällä rakennesuunnittelijan hyväksyntää.")


def _now() -> datetime:
    return datetime.now(timezone.utc)


MAX_QUOTATIONS_PER_PROJECT = 200
MAX_VALID_DAYS = 365
MAX_TOTAL_CENTS = 99_999_999_999_900          # Numeric(14,2): ylin sallittu summa senteissä
VIEWER_STATUSES = ("reviewed", "sent", "accepted", "rejected", "expired")   # P2: asiakas näkee vain tarkastetut
AI_TEXT_WARNING = "AI:n kirjoittama teksti – tarkasta"


def can_see_internal(ctx: Ctx) -> bool:
    """P1: vain valmistajaorganisaation owner/designer (Ctx.can_see_internal)."""
    return ctx.can_see_internal


def is_viewer(ctx: Ctx) -> bool:
    return ctx.role in ("viewer", "production")


def effective_status(q: Quotation, cur_hash: Optional[str] = None) -> str:
    """Tila lukua varten: päättynyt voimassaolo näkyy expired-tilana ja muuttunut malli stale-tilana ilman
    kirjoitusta (GET ei kirjoita, SEC-030; stale vain spec_hashin muutoksesta, BUG-020)."""
    if q.status in OPEN_STATUSES and q.valid_until is not None and _now().date() > q.valid_until:
        return "expired"
    if q.status in OPEN_STATUSES and cur_hash and q.spec_hash and q.spec_hash != cur_hash:
        return "stale"
    return q.status


def current_hash(db: Session, project: Project) -> Optional[str]:
    from .projects import version_row
    return version_row(db, project).spec_hash


def visible_to(ctx: Ctx, q: Quotation) -> bool:
    return not is_viewer(ctx) or q.status in VIEWER_STATUSES


# ------------------------------------------------------------------ haku

def load(db: Session, ctx: Ctx, project: Project, quotation_id: str, *, for_update: bool = False) -> Quotation:
    try:
        qid = uuid.UUID(str(quotation_id))
    except ValueError:
        raise not_found("Tarjousta") from None
    stmt = select(Quotation).where(Quotation.id == qid, Quotation.project_id == project.id,
                                   Quotation.organization_id == ctx.org_id)
    if for_update:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    q = db.scalar(stmt)
    if q is None:
        raise not_found("Tarjousta")
    return q


def refresh_expiry(db: Session, ctx: Ctx, q: Quotation) -> bool:
    """Avoin tarjous, jonka voimassaolo on päättynyt, merkitään expired. Palauttaa True, jos tila muuttui."""
    if q.status in OPEN_STATUSES and q.valid_until is not None and _now().date() > q.valid_until:
        q.status = "expired"
        q.updated_at = _now()
        audit(db, ctx, "quotation.expire", "quotation", str(q.id), {"number": q.number,
                                                                   "valid_until": q.valid_until.isoformat()})
        return True
    return False


def _ensure_current(db: Session, ctx: Ctx, project: Project, q: Quotation) -> None:
    """Tarjous sidottu versioon + spec_hashiin; muuttunut malli → stale (409 STALE)."""
    from .projects import version_row
    cur = version_row(db, project)
    # BUG-020: stale vain jos sisältö (spec_hash) muuttui; pelkkä versionumero ei riitä (esim. kumoa/palauta).
    # Vanhat rivit ilman spec_hashia: versiovertailu.
    changed = (q.spec_hash != cur.spec_hash) if q.spec_hash else (q.version != cur.version)
    if changed:
        q.status = "stale"
        q.updated_at = _now()
        audit(db, ctx, "quotation.stale", "quotation", str(q.id), {"quotation_version": q.version,
                                                                   "current_version": cur.version})
        db.commit()
        raise ApiError(409, "STALE", "Tarjous on vanhentunut: suunnitelma on muuttunut tarjouksen jälkeen. "
                                     "Luo uusi tarjous nykyisestä versiosta.",
                       details={"quotation_version": q.version, "current_version": cur.version})


# ------------------------------------------------------------------ datan rakennus

def _warnings(data: dict) -> list[str]:
    w = []
    if data["contains_example_prices"]:
        w.append("EXAMPLE_PRICES")
    if data["production_blocked"]:
        w.append("PRODUCTION_BLOCKED")
    if not data.get("terms"):
        w.append("NO_TERMS")
    if not data.get("delivery_scope"):
        w.append("NO_DELIVERY_SCOPE")
    if not data.get("customer_name"):
        w.append("NO_CUSTOMER_NAME")
    if data.get("ai_authored_fields"):
        w.append("AI_AUTHORED_TEXT")
    if data.get("vat_source") == "country_profile" and data.get("vat_status") != "verified":
        w.append("VAT_RATE_PROVISIONAL")        # maaprofiilin ALV-kantaa ei ole tarkistettu lähteestä (vaihe 5)
    return w


def _disclaimers(data: dict, spec_status: str) -> list[str]:
    out = []
    if data["contains_example_prices"]:
        out.append(f"{EXAMPLE_NOTICE}. Hinnat ovat esimerkkejä (ei valmistajan hinnasto) eikä tarjous ole sitova "
                   "ennen todellisten hintojen vahvistamista.")
    out.append(STRUCTURAL_NOTICE)
    out.append(f"Suunnitelman status tarjouksen laatimishetkellä: {spec_status}. Tuotantoon vapautus vaatii "
               "valmistusteknisen validoinnin ja hyväksynnät; hirsisäännöt ja tehollinen nousukorkeus voivat olla "
               "vahvistamattomia." if data["production_blocked"] else
               f"Suunnitelman status tarjouksen laatimishetkellä: {spec_status}.")
    out.append("Tarjous koskee suunnitelman versiota " + str(data["project_version"]) + "; suunnitelman muutos "
               "mitätöi tarjouksen.")
    if data.get("vat_source") == "country_profile" and data.get("vat_status") != "verified":
        out.append(f"ALV-kanta ({data['vat_pct']} %) on maaprofiilin esiasetus, jota ei ole tarkistettu lähteestä; "
                   "verokohtelu vahvistetaan ennen sitovaa tarjousta.")
    return out


def _recalc(data: dict) -> None:
    """Laskee rivit ja summat uudelleen datan sisällä (yksi totuuden lähde: rivit)."""
    lines, tot = qc.recompute(data["lines"], qc.D(data["general_margin_pct"]), qc.D(data["vat_pct"]))
    data["lines"], data["totals"] = lines, tot
    fx = data.get("fx")
    data["display"] = (qc.display_totals(tot, fx["currency"], qc.D(fx["rate"]), fx.get("source")) if fx else None)
    data["contains_example_prices"] = any(l["is_example_price"] for l in lines)
    data["warnings"] = _warnings(data)
    data["disclaimers"] = _disclaimers(data, data["design_status"])
    data["disclaimer"] = ("Tarjous. " + (f"{EXAMPLE_NOTICE}. " if data["contains_example_prices"] else "") +
                          "Ei sitova ennen tarkastusta ja hyväksyntää."
                          + (" Hinnat ovat esimerkkejä." if data["contains_example_prices"] else ""))


def _check_totals(data: dict) -> None:
    t = data["totals"]
    if abs(t["net_cents"]) > MAX_TOTAL_CENTS or abs(t["gross_cents"]) > MAX_TOTAL_CENTS:
        raise ToolError("VALIDATION_ERROR", "Tarjouksen loppusumma on liian suuri (enintään 999 999 999 999 €).")


def _check_valid_until(vu: date) -> None:
    today = _now().date()
    if vu < today:
        raise ToolError("VALIDATION_ERROR", "valid_until ei voi olla menneisyydessä.")
    if vu > today + timedelta(days=MAX_VALID_DAYS):
        raise ToolError("VALIDATION_ERROR", f"valid_until saa olla enintään {MAX_VALID_DAYS} päivän päässä.")


def _columns(q: Quotation, data: dict) -> None:
    t = data["totals"]
    q.data = data
    q.total_excl_vat_eur = Decimal(t["net_cents"]) / 100
    q.total_incl_vat_eur = Decimal(t["gross_cents"]) / 100
    q.contains_example_prices = data["contains_example_prices"]
    q.valid_until = date.fromisoformat(data["valid_until"])
    q.updated_at = _now()


def resolve_vat(country: Optional[str], explicit: Optional[Decimal], price_list_vat: Any) -> tuple[Decimal, str, Optional[str]]:
    """Tarjouksen ALV-kanta (vaihe 5): annettu arvo > maaprofiilin vakiokanta > hinnaston ALV.
    Palauttaa (kanta, lähde `request|country_profile|price_list`, profiilin status). Maaprofiilin kanta on
    `provisional`, kunnes se on tarkistettu lähteestä (manufacturers/countries/country_profiles.json)."""
    from logengine.countries import get_country, standard_vat_pct
    if explicit is not None:
        return explicit, "request", None
    prof = standard_vat_pct(country)
    if prof is not None:
        return prof, "country_profile", (get_country(country) or {}).get("vat", {}).get("status")
    return qc.D(price_list_vat), "price_list", None


def resolve_fx(display_currency: Optional[str], fx_rate: Optional[Decimal], fx_source: Optional[str]) -> Optional[dict]:
    """Näyttövaluutta vain käsin syötetyllä kurssilla (ei ulkoista kurssirajapintaa). EUR/ei valintaa → ei muunnosta."""
    if display_currency in (None, "EUR"):
        if fx_rate is not None:
            raise ApiError(422, "VALIDATION_ERROR", "fx_rate vaatii näyttövaluutan (SEK tai NOK).")
        return None
    if fx_rate is None:
        raise ApiError(422, "FX_RATE_REQUIRED", f"Näyttövaluutta {display_currency} vaatii käsin syötetyn kurssin (fx_rate): "
                                                "järjestelmä ei hae valuuttakursseja.")
    return {"currency": display_currency, "rate": format(fx_rate, "f"), "source": fx_source}


def _scope(v) -> Optional[dict]:
    return None if v is None else (v.model_dump(mode="json") if hasattr(v, "model_dump") else dict(v))


def create_quotation(db: Session, ctx: Ctx, project: Project, pv: ProjectVersion, spec: BuildingSpec,
                     model: GeneratedModel, *, customer_name: Optional[str] = None, notes: Optional[str] = None,
                     internal_notes: Optional[str] = None, valid_days: int = 30, terms: Optional[str] = None,
                     delivery_scope=None, vat_pct: Optional[Decimal] = None, margin_pct: Optional[Decimal] = None,
                     extras: Optional[dict] = None, manual_lines: Optional[list] = None,
                     supersedes_id: Optional[uuid.UUID] = None,
                     ai_authored_fields: Optional[list[str]] = None,
                     customer_org_id: Optional[uuid.UUID] = None, display_currency: Optional[str] = None,
                     fx_rate: Optional[Decimal] = None, fx_source: Optional[str] = None) -> Quotation:
    from sqlalchemy import func
    from .portal import resolve_customer_org
    from .projects import _insert_numbered
    n_existing = db.scalar(select(func.count()).select_from(Quotation).where(
        Quotation.project_id == project.id, Quotation.organization_id == ctx.org_id)) or 0
    if n_existing >= MAX_QUOTATIONS_PER_PROJECT:
        raise ApiError(409, "LIMIT", f"Projektilla voi olla enintään {MAX_QUOTATIONS_PER_PROJECT} tarjousta.")
    price = eng.pricing(db, ctx.org_id, spec.manufacturer)
    m = eng.materials_for(spec, model, price, extras=extras)
    if m["costs"] is None:
        raise ToolError("VALIDATION_ERROR", m["cost_error"] or "Kustannuksia ei voitu laskea.")
    costs = m["costs"]
    prev = None
    if supersedes_id is not None:
        prev = db.scalar(select(Quotation).where(Quotation.id == supersedes_id, Quotation.project_id == project.id,
                                                 Quotation.organization_id == ctx.org_id).with_for_update().execution_options(populate_existing=True))
        if prev is None:
            raise not_found("Korvattavaa tarjousta")
        if prev.status in ("accepted", "rejected", "superseded"):
            raise ApiError(409, "INVALID_STATE", f"Tarjousta {prev.number} ei voi korvata (tila {prev.status}).")
    # BUG-023: vastaanottaja (annettu / projektin ainoa aktiivinen jako); usean jaon projektilla valitaan viimeistään lähetyksessä
    cust_org = resolve_customer_org(db, project, customer_org_id)
    lines = qc.engine_lines(costs)
    for i, ml in enumerate(manual_lines or [], start=1):
        lines.append(qc.manual_line(i, ml.model_dump(mode="python") if hasattr(ml, "model_dump") else ml))
    valid_until = (_now() + timedelta(days=valid_days)).date().isoformat()
    country = project.country or ctx.org.country
    vat, vat_source, vat_status = resolve_vat(country, vat_pct, costs["vat_pct"])
    fx = resolve_fx(display_currency, fx_rate, fx_source)
    data: dict[str, Any] = {
        "schema_version": 2, "currency": "EUR", "country": country, "vat_source": vat_source, "vat_status": vat_status,
        "fx": fx, "language": ctx.lang, "customer_name": customer_name, "notes": notes,
        "internal_notes": internal_notes, "terms": terms, "delivery_scope": _scope(delivery_scope),
        "valid_until": valid_until, "valid_days": valid_days,
        "vat_pct": qc.pct_str(vat),
        "general_margin_pct": qc.pct_str(margin_pct if margin_pct is not None else qc.D(costs["margin_pct"])),
        "lines": lines, "spec_hash": model.spec_hash, "project_version": pv.version,
        "design_status": spec.status.value, "production_blocked": model.production_blocked,
        "pricing": {"version": price.get("pricing_version"), "is_example": bool(price.get("is_example", True))},
        "costs": costs,    # moottorin CostBreakdown (taaksepäin yhteensopivuus; vain sisäinen)
        "extras": extras or {}, "ai_authored_fields": sorted(set(ai_authored_fields or [])),
    }
    _recalc(data)
    _check_totals(data)
    q = _insert_numbered(db, ctx, Quotation, "TAR", lambda number: Quotation(
        organization_id=ctx.org_id, project_id=project.id, version=pv.version, spec_hash=model.spec_hash,
        number=number, status="draft", revision=(prev.revision + 1) if prev else 1,
        supersedes_id=prev.id if prev else None, data=data, customer_org_id=cust_org,
        total_excl_vat_eur=Decimal(data["totals"]["net_cents"]) / 100,
        total_incl_vat_eur=Decimal(data["totals"]["gross_cents"]) / 100,
        contains_example_prices=data["contains_example_prices"], valid_until=date.fromisoformat(valid_until),
        created_by=ctx.user_id, updated_at=_now()))
    if prev is not None:
        prev.status = "superseded"
        prev.updated_at = _now()
        audit(db, ctx, "quotation.supersede", "quotation", str(prev.id), {"by": str(q.id), "number": prev.number})
    audit(db, ctx, "quotation.create", "quotation", str(q.id),
          {"number": q.number, "version": pv.version, "spec_hash": model.spec_hash,
           "net_cents": data["totals"]["net_cents"], "gross_cents": data["totals"]["gross_cents"],
           "revision": q.revision})
    return q


# ------------------------------------------------------------------ muokkaus (draft)

def update_quotation(db: Session, ctx: Ctx, project: Project, q: Quotation, upd: dict[str, Any]) -> Quotation:
    if refresh_expiry(db, ctx, q):
        db.commit()
    if q.status != "draft":
        raise ApiError(409, "INVALID_STATE", f"Vain luonnostilaista tarjousta voi muokata (tila: {q.status}).",
                       details={"status": q.status})
    _ensure_current(db, ctx, project, q)
    data = dict(q.data)
    for k in ("customer_name", "notes", "internal_notes", "terms"):
        if k in upd:
            data[k] = upd[k]
    if any(k in upd for k in ("customer_name", "notes", "terms")):     # ihminen on muokannut tekstiä (SEC-031)
        data["ai_authored_fields"] = [f for f in data.get("ai_authored_fields") or [] if f not in upd]
    if "delivery_scope" in upd:
        data["delivery_scope"] = _scope(upd["delivery_scope"])
    if "vat_pct" in upd and upd["vat_pct"] is not None:
        data["vat_pct"] = qc.pct_str(upd["vat_pct"])
        data["vat_source"], data["vat_status"] = "request", None
    if "display_currency" in upd or "fx_rate" in upd or "fx_source" in upd:
        cur_fx = data.get("fx") or {}
        dc = upd["display_currency"] if "display_currency" in upd else cur_fx.get("currency")
        rate = upd["fx_rate"] if "fx_rate" in upd else (Decimal(cur_fx["rate"]) if cur_fx.get("rate") else None)
        src = upd["fx_source"] if "fx_source" in upd else cur_fx.get("source")
        if dc in (None, "EUR"):
            rate = None if "display_currency" in upd else rate     # display_currency null/EUR tyhjentää muunnoksen
        data["fx"] = resolve_fx(dc, rate, src)
    if "margin_pct" in upd and upd["margin_pct"] is not None:
        data["general_margin_pct"] = qc.pct_str(upd["margin_pct"])
    if upd.get("valid_until") is not None:
        vu = upd["valid_until"]
        _check_valid_until(vu)
        data["valid_until"] = vu.isoformat()
    elif upd.get("valid_days") is not None:
        data["valid_until"] = (_now() + timedelta(days=upd["valid_days"])).date().isoformat()
        data["valid_days"] = upd["valid_days"]
    lines = [dict(l) for l in data["lines"]]
    if upd.get("manual_lines") is not None:
        lines = [l for l in lines if l["source"] != "manual"]
        for i, ml in enumerate(upd["manual_lines"], start=1):
            lines.append(qc.manual_line(i, ml.model_dump(mode="python") if hasattr(ml, "model_dump") else ml))
    if upd.get("line_margins"):
        by_id = {l["id"]: l for l in lines}
        unknown = [k for k in upd["line_margins"] if k not in by_id]
        if unknown:
            raise ToolError("VALIDATION_ERROR", f"Tuntemattomat rivitunnisteet: {', '.join(sorted(unknown))}.")
        for k, v in upd["line_margins"].items():
            by_id[k]["margin_pct"] = None if v is None else qc.pct_str(v)
    data["lines"] = lines
    _recalc(data)
    _check_totals(data)
    _columns(q, data)
    audit(db, ctx, "quotation.update", "quotation", str(q.id),
          {"number": q.number, "fields": sorted(k for k in upd), "net_cents": data["totals"]["net_cents"],
           "gross_cents": data["totals"]["gross_cents"]})
    return q


# ------------------------------------------------------------------ tilasiirtymät

def transition(db: Session, ctx: Ctx, project: Project, q: Quotation, action: str,
               note: Optional[str] = None, acknowledge_example_prices: bool = False,
               via: str = "staff") -> Quotation:
    """via (vaihe 3): kuka päätöksen teki – staff (valmistajan henkilö asiakkaan puolesta), customer (portaali), reseller."""
    if refresh_expiry(db, ctx, q):
        db.commit()
    if q.status in OPEN_STATUSES:
        _ensure_current(db, ctx, project, q)      # muuttunut malli → stale (409 STALE) tilasta riippumatta
    if q.status not in TRANSITIONS[action]:
        code = {"stale": "STALE", "expired": "EXPIRED"}.get(q.status, "INVALID_STATE")
        raise ApiError(409, code, f"Toiminto '{action}' ei ole sallittu tilassa '{q.status}' "
                                  f"(sallitut: {', '.join(TRANSITIONS[action])}).",
                       details={"status": q.status, "allowed_from": list(TRANSITIONS[action])})
    _ensure_current(db, ctx, project, q)
    if action == "accept" and q.contains_example_prices and not acknowledge_example_prices:
        raise ApiError(409, "EXAMPLE_PRICES", "Tarjous sisältää esimerkkihintoja (ESIMERKKIHINTA – EI SITOVA). "
                       "Hyväksyntä vaatii kuittauksen: acknowledge_example_prices=true.",
                       details={"contains_example_prices": True})
    if action == "send" and q.customer_org_id is None:
        from .portal import resolve_customer_org
        q.customer_org_id = resolve_customer_org(db, project, None, required=True, what="tarjouksen vastaanottaja")
    before = q.status
    now = _now()
    q.status = TARGET[action]
    q.updated_at = now
    if action == "review":
        q.reviewed_by, q.reviewed_at = ctx.user_id, now
    elif action == "send":
        q.sent_by, q.sent_at = ctx.user_id, now      # vain tila: mitään ei lähetetä
    else:
        q.decided_by, q.decided_at, q.decision_note = ctx.user_id, now, note
        q.decided_via = via
    audit(db, ctx, f"quotation.{action}", "quotation", str(q.id),
          {"number": q.number, "from": before, "to": q.status, "version": q.version,
           "spec_hash": q.spec_hash, "contains_example_prices": q.contains_example_prices,
           **({"acknowledged_example_prices": bool(acknowledge_example_prices)} if action == "accept" else {}),
           **({"via": via} if action in ("accept", "reject") else {}),
           **({"note": note} if note else {})})
    return q


# ------------------------------------------------------------------ serialisointi

def _line_internal(l: dict) -> dict:
    return {"id": l["id"], "source": l["source"], "category": l["category"],
            "category_label": qc.CATEGORY_LABELS.get(l["category"], l["category"]),
            "description": l["description"], "quantity": l["quantity"], "unit": l["unit"],
            "unit_cost_eur": l["unit_cost_eur"], "cost_cents": l["cost_cents"],
            "margin_pct": l["effective_margin_pct"], "margin_overridden": l["margin_overridden"],
            "net_cents": l["price_cents"], "vat_pct": l["effective_vat_pct"],
            "is_example_price": l["is_example_price"]}


def _line_customer(l: dict) -> dict:
    return {"id": l["id"], "category": l["category"],
            "category_label": qc.CATEGORY_LABELS.get(l["category"], l["category"]),
            "description": qc.customer_description(l), "quantity": l["quantity"], "unit": l["unit"],
            "net_cents": l["price_cents"], "vat_pct": l["effective_vat_pct"],
            "is_example_price": l["is_example_price"]}


def customer_data(data: dict) -> dict:
    """Asiakasversion data: ei kustannuksia, katteita, sisäisiä huomautuksia eikä moottorin CostBreakdownia."""
    t = data["totals"]
    # kategoriasummat asiakashinnasta (ilman sisäistä kustannusta); yleiskulut esitetään omana rivinään
    return {
        "schema_version": data.get("schema_version", 1), "currency": data.get("currency", "EUR"),
        "country": data.get("country"), "vat_source": data.get("vat_source"), "display": data.get("display"),
        "customer_name": data.get("customer_name"), "notes": data.get("notes"), "terms": data.get("terms"),
        "delivery_scope": data.get("delivery_scope"), "valid_until": data.get("valid_until"),
        "vat_pct": data.get("vat_pct"), "lines": [_line_customer(l) for l in data.get("lines", [])],
        "category_totals": [{"category": c["category"], "label": c["label"], "net_cents": c["net_cents"]}
                            for c in t["by_category"]],
        "totals": {"net_cents": t["net_cents"], "vat_cents": t["vat_cents"], "gross_cents": t["gross_cents"],
                   "vat_breakdown": t["vat_breakdown"]},
        "project_version": data.get("project_version"), "design_status": data.get("design_status"),
        "production_blocked": data.get("production_blocked", True),
        "contains_example_prices": data.get("contains_example_prices", False),
        "example_price_notice": EXAMPLE_NOTICE if data.get("contains_example_prices") else None,
        "disclaimer": data.get("disclaimer"), "disclaimers": data.get("disclaimers", []),
    }


def internal_data(data: dict) -> dict:
    out = {k: v for k, v in data.items() if k not in ("lines",)}
    out["lines"] = [_line_internal(l) for l in data.get("lines", [])]
    out["category_totals"] = [{"category": c["category"], "label": c["label"], "cost_cents": c["cost_cents"],
                               "net_cents": c["net_cents"]} for c in data["totals"]["by_category"]]
    out["example_price_notice"] = EXAMPLE_NOTICE if data.get("contains_example_prices") else None
    return out


def _iso(d) -> Optional[str]:
    return d.isoformat() if d else None


def upgrade_legacy(q: Quotation) -> dict:
    """Vaihe 1:n tarjousluonnoksen (data.costs, ei rivejä) esitys uuteen muotoon lennossa (ei kirjoita kantaan)."""
    d = q.data
    if d.get("schema_version", 1) >= 2:
        return d
    costs = d["costs"]
    data = {**d, "schema_version": 2, "currency": "EUR", "internal_notes": None, "terms": None,
            "delivery_scope": None, "valid_days": None, "project_version": q.version,
            "vat_pct": qc.pct_str(qc.D(costs["vat_pct"])), "general_margin_pct": qc.pct_str(qc.D(costs["margin_pct"])),
            "lines": qc.engine_lines(costs), "design_status": "draft", "extras": {}, "pricing": {}}
    data.setdefault("production_blocked", True)
    data["valid_until"] = d.get("valid_until") or _iso(q.valid_until)
    _recalc(data)
    return data


def view_json(q: Quotation, variant: str, cur_hash: Optional[str] = None) -> dict[str, Any]:
    """Vastaus. variant='customer' ei sisällä sisäisiä tietoja (kustannus, kate, sisäiset huomautukset, tekijät)."""
    base = {"id": str(q.id), "project_id": str(q.project_id), "number": q.number, "version": q.version,
            "revision": q.revision, "supersedes_id": str(q.supersedes_id) if q.supersedes_id else None,
            "status": effective_status(q, cur_hash), "status_label": STATUS_FI.get(effective_status(q, cur_hash), q.status),
            "variant": variant,
            "valid_until": _iso(q.valid_until), "spec_hash": q.spec_hash,
            "total_excl_vat_eur": float(q.total_excl_vat_eur), "total_incl_vat_eur": float(q.total_incl_vat_eur),
            "contains_example_prices": q.contains_example_prices,
            "example_price_notice": EXAMPLE_NOTICE if q.contains_example_prices else None,
            "created_at": _iso(q.created_at), "updated_at": _iso(q.updated_at), "sent_at": _iso(q.sent_at),
            "decided_at": _iso(q.decided_at), "decided_via": q.decided_via,
            "customer_org_id": str(q.customer_org_id) if q.customer_org_id else None}
    data = upgrade_legacy(q)
    if variant == "customer":
        return {**base, "data": customer_data(data)}
    return {**base, "data": internal_data(data), "reviewed_at": _iso(q.reviewed_at),
            "reviewed_by": str(q.reviewed_by) if q.reviewed_by else None,
            "sent_by": str(q.sent_by) if q.sent_by else None,
            "decided_by": str(q.decided_by) if q.decided_by else None, "decision_note": q.decision_note,
            "created_by": str(q.created_by) if q.created_by else None}


def resolve_variant(ctx: Ctx, variant: Optional[str]) -> str:
    """Oletus: sisäinen omistajalle/suunnittelijalle, asiakasversio katselijalle. Katselija ei saa sisäistä."""
    if variant not in (None, "customer", "internal"):
        raise ApiError(422, "VALIDATION_ERROR", "variant on 'customer' tai 'internal'.")
    if variant == "internal" and not can_see_internal(ctx):
        raise forbidden("Sisäinen tarjousversio vaatii valmistajaorganisaation omistajan tai suunnittelijan roolin.")
    return variant or ("internal" if can_see_internal(ctx) else "customer")

"""Myynti ja hankinta (vaihe 3): tarjouspyynnöt, tilaukset, toimitukset, hankintaluonnos ja jälleenmyyjät.

Ks. docs/PHASE3.md. Tilaukselle tallennetaan vain asiakashinta (net/vat/gross senteissä) – sisäisiä kustannuksia ei
kopioida tilaukseen, joten tilaus-, toimitus- ja provisiovastaukset eivät voi vuotaa niitä. Mitään ei lähetetä ulos.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Optional

from logengine.model import BuildingSpec, Severity
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..db.models import (Customer, ManufacturerProfile, MarketplaceReferral, Order, OrderEvent, Organization, Project, ProjectShare, ProjectVersion,
                         PurchaseOrder, Quotation, QuoteRequest, ResellerAgreement, Shipment, ToolEvent)
from ..errors import ApiError, forbidden, not_found
from . import engine as eng
from . import projects as psvc
from . import quotations as qs
from .audit import audit
from .portal import _iso, _upsert_share, org_email_verified, org_names, pct_str

# ------------------------------------------------------------------ yhteiset

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid(v: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(v))
    except ValueError:
        raise not_found(what) from None


def _invalid(what: str, status: str, allowed: tuple[str, ...], code: str = "INVALID_STATE") -> ApiError:
    return ApiError(409, code, f"Toiminto '{what}' ei ole sallittu tilassa '{status}' (sallitut: {', '.join(allowed)}).",
                    details={"status": status, "allowed_from": list(allowed)})


def commission_cents(net_cents: int, pct: Decimal) -> int:
    """COMMISSION_ROUND_HALF_UP: provisio = veroton asiakashinta × prosentti, pyöristys ROUND_HALF_UP senttiin."""
    return int((Decimal(net_cents) * pct / Decimal(100)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def manager_ctx(user_ctx: Ctx, org: Organization) -> Ctx:
    """Toimija (esim. asiakas) toisen organisaation resurssin kontekstissa: audit ja numerointi kirjautuvat omistajalle,
    mutta rooli on `customer` (ei muokkaus- eikä sisäisiä oikeuksia)."""
    return Ctx(user=user_ctx.user, org=org, role="customer", lang=user_ctx.lang)


# ------------------------------------------------------------------ tarjouspyynnöt

QR_STATUS_FI = {"new": "uusi", "in_progress": "käsittelyssä", "quoted": "tarjottu", "closed": "suljettu"}
QR_CLOSE_REASONS = ("accepted", "rejected", "declined", "withdrawn", "other")


def copy_project_snapshot(db: Session, mctx: Ctx, src: Project, src_pv: ProjectVersion,
                          country: Optional[str] = None) -> tuple[Project, ProjectVersion]:
    """Kopio lähdeprojektin nykyversiosta valmistajan organisaatioon (tilannevedos, versio 1). Alkuperäinen ei avaudu.
    `country` = tontin sijaintimaa (vaihe 5): kopio perii sen, jotta tarjouksen ALV ja valuutta tulevat oikeasta maasta."""
    p = Project(id=uuid.uuid4(), organization_id=mctx.org_id, name=src.name, manufacturer=src.manufacturer,
                created_by=None, current_version=1, country=country or src.country)
    spec = BuildingSpec.model_validate(src_pv.spec).model_copy(update={"id": str(p.id)})
    db.add(p)
    db.flush()
    ev = ToolEvent(project_id=p.id, organization_id=mctx.org_id, user_id=None, tool="create_project", kind="create",
                   source="system", args={"origin": "quote_request"}, result_summary="Projekti kopioitiin tarjouspyynnöstä.",
                   changed_paths=[], version_before=None, version_after=1)
    db.add(ev)
    db.flush()
    pv = ProjectVersion(project_id=p.id, version=1, spec=spec.model_dump(mode="json"), spec_hash=eng.hash_of(spec),
                        status=spec.status.value, event_id=ev.id, created_by=None)
    db.add(pv)
    db.flush()
    return p, pv


def create_quote_request(db: Session, ctx: Ctx, project_id: uuid.UUID, manufacturer_org_id: Optional[uuid.UUID],
                         message: Optional[str], customer_id: Optional[uuid.UUID]) -> QuoteRequest:
    from .portal import WRITE_ROLES
    from ..ratelimit import check_quote_request_rate
    if ctx.role not in WRITE_ROLES:
        raise forbidden("Katselijan rooli ei voi lähettää tarjouspyyntöä.")
    # BUG-025: lähdeprojektin rivi lukitaan ennen duplikaattitarkistusta → rinnakkaiset pyynnöt sarjoittuvat;
    # osittainen uniikki-indeksi uq_quote_requests_open on varmistus (IntegrityError → 409 reitillä).
    own = db.scalar(select(Project).where(Project.id == project_id, Project.organization_id == ctx.org_id)
                    .with_for_update().execution_options(populate_existing=True))
    if own is not None:
        # A) oma projekti (kuluttaja tai jälleenmyyjä) → kopio valmistajalle
        if ctx.is_manufacturer:
            raise forbidden("Valmistajaorganisaatio ei lähetä tarjouspyyntöjä; luo tarjous suoraan projektille.")
        if manufacturer_org_id is None:
            raise ApiError(422, "VALIDATION_ERROR", "manufacturer_org_id vaaditaan oman projektin tarjouspyynnössä.")
        m_org = db.scalar(select(Organization).where(Organization.id == manufacturer_org_id,
                                                     Organization.kind == "manufacturer"))
        if m_org is None:
            raise not_found("Valmistajaa")
        reseller_org_id: Optional[uuid.UUID] = None
        cust_name: Optional[str] = ctx.org.name
        if ctx.is_reseller:
            ag = db.scalar(select(ResellerAgreement).where(ResellerAgreement.manufacturer_org_id == m_org.id,
                                                           ResellerAgreement.reseller_org_id == ctx.org_id,
                                                           ResellerAgreement.active.is_(True)))
            if ag is None:
                raise ApiError(403, "NO_AGREEMENT", "Ei voimassa olevaa jälleenmyyjäsopimusta tämän valmistajan kanssa.")
            reseller_org_id = ctx.org_id
            cust_name = None
            if customer_id is not None:
                cust_name = db.scalar(select(Customer.name).where(Customer.id == customer_id,
                                                                   Customer.organization_id == ctx.org_id))
                if cust_name is None:
                    raise not_found("Asiakasta")
        else:
            if not m_org.accepts_quote_requests:
                raise not_found("Valmistajaa")          # ei paljasteta, ettei valmistaja ota vastaan pyyntöjä
            customer_id = None
        src = own
        site_country = src.country or ctx.org.country
        _check_country_served(db, m_org, site_country)
        pv0 = psvc.version_row(db, src)
        dup = _open_duplicate(db, ctx.org_id, m_org.id, src.id)
        if dup is not None:
            raise ApiError(409, "ALREADY_REQUESTED", "Tästä projektista on jo avoin tarjouspyyntö tälle valmistajalle.",
                           details={"quote_request_id": str(dup)})
        check_quote_request_rate(str(ctx.user_id))
        mctx = manager_ctx(ctx, m_org)
        copy, cpv = copy_project_snapshot(db, mctx, src, pv0, site_country)
        _upsert_share(db, copy, ctx.org_id, ctx.user_id)
        target, version, spec_hash = copy, 1, cpv.spec_hash
    else:
        # B) valmistajan jakama projekti → pyyntö samalle projektille
        sh = db.scalar(select(ProjectShare).where(ProjectShare.project_id == project_id,
                                                  ProjectShare.customer_org_id == ctx.org_id,
                                                  ProjectShare.revoked_at.is_(None)))
        if sh is None:
            raise not_found("Projektia")
        target = db.scalar(select(Project).where(Project.id == project_id, Project.organization_id == sh.owner_org_id)
                           .with_for_update().execution_options(populate_existing=True))
        m_org = db.get(Organization, sh.owner_org_id)
        if target is None or m_org is None or m_org.kind != "manufacturer":
            raise ApiError(409, "NOT_SUPPORTED", "Tarjousta voi pyytää vain valmistajan jakamasta projektista.")
        if manufacturer_org_id is not None and manufacturer_org_id != m_org.id:
            raise ApiError(422, "VALIDATION_ERROR", "manufacturer_org_id ei vastaa projektin omistajaa.")
        reseller_org_id, cust_name, customer_id = None, ctx.org.name, None
        pv_t = psvc.version_row(db, target)
        version, spec_hash = pv_t.version, pv_t.spec_hash
        dup = _open_duplicate(db, ctx.org_id, m_org.id, target.id)
        if dup is not None:
            raise ApiError(409, "ALREADY_REQUESTED", "Tästä projektista on jo avoin tarjouspyyntö.",
                           details={"quote_request_id": str(dup)})
        check_quote_request_rate(str(ctx.user_id))
        mctx = manager_ctx(ctx, m_org)
        src = target
    qr = psvc._insert_numbered(db, mctx, QuoteRequest, "TPY", lambda number: QuoteRequest(
        organization_id=m_org.id, number=number, project_id=target.id, source_project_id=src.id, version=version,
        spec_hash=spec_hash, requester_org_id=ctx.org_id, requester_user_id=ctx.user_id,
        reseller_org_id=reseller_org_id, customer_id=customer_id, customer_name=cust_name, message=message,
        status="new"))
    audit(db, mctx, "quote_request.create", "quote_request", str(qr.id),
          {"number": qr.number, "project_id": str(target.id), "actor_org_id": str(ctx.org_id),
           "reseller": reseller_org_id is not None, "version": version})
    _record_marketplace_referral(db, m_org, ctx, qr, target.country)
    return qr


def _check_country_served(db: Session, m_org: Organization, country: Optional[str]) -> None:
    """Vaihe 5: jos valmistaja on ilmoittanut toimitusmaansa, tontin maan on oltava listalla (422 COUNTRY_NOT_SERVED).
    Tyhjä lista = ei ilmoitettu → ei rajausta (taaksepäin yhteensopiva)."""
    mp = db.get(ManufacturerProfile, m_org.id)
    ships = list(mp.ships_to_countries) if mp else []
    if country and ships and country not in ships:
        raise ApiError(422, "COUNTRY_NOT_SERVED", f"Valmistaja ei ilmoita toimittavansa maahan {country}.",
                       details={"country": country, "ships_to_countries": ships})


def _record_marketplace_referral(db: Session, m_org: Organization, ctx: Ctx, qr: QuoteRequest,
                                 country: Optional[str]) -> None:
    """Markkinapaikkakirjaus (vain kirjaus, EI maksua eikä provisiota): kun pyyntö kohdistuu hakemistoon listattuun
    valmistajaan. commission_pct jää null."""
    mp = db.get(ManufacturerProfile, m_org.id)
    if mp is None or not mp.listed:
        return
    db.add(MarketplaceReferral(manufacturer_org_id=m_org.id, requester_org_id=ctx.org_id, quote_request_id=qr.id,
                               source="marketplace", country=country or ctx.org.country))


def _open_duplicate(db: Session, requester_org: uuid.UUID, manufacturer_org: uuid.UUID,
                    source_project: uuid.UUID) -> Optional[uuid.UUID]:
    return db.scalar(select(QuoteRequest.id).where(
        QuoteRequest.requester_org_id == requester_org, QuoteRequest.organization_id == manufacturer_org,
        QuoteRequest.source_project_id == source_project, QuoteRequest.status != "closed").limit(1))


def load_quote_request(db: Session, ctx: Ctx, qr_id: str, *, side: str, lock: bool = False) -> QuoteRequest:
    """side=manufacturer: jono; side=requester: oma pyyntö. Muu → 404."""
    qid = _uuid(qr_id, "Tarjouspyyntöä")
    stmt = select(QuoteRequest).where(QuoteRequest.id == qid)
    stmt = stmt.where(QuoteRequest.organization_id == ctx.org_id) if side == "manufacturer" else \
        stmt.where(QuoteRequest.requester_org_id == ctx.org_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    qr = db.scalar(stmt)
    if qr is None:
        raise not_found("Tarjouspyyntöä")
    return qr


def _qr_set(db: Session, ctx: Ctx, qr: QuoteRequest, to: str, action: str, **extra: Any) -> None:
    before = qr.status
    qr.status, qr.updated_at = to, _now()
    if to == "closed":
        qr.closed_at = qr.updated_at
    audit(db, ctx, f"quote_request.{action}", "quote_request", str(qr.id),
          {"number": qr.number, "from": before, "to": to, "actor_org_id": str(ctx.org_id), **extra})


def start_quote_request(db: Session, ctx: Ctx, qr: QuoteRequest) -> QuoteRequest:
    if qr.status != "new":
        raise _invalid("start", qr.status, ("new",))
    qr.assigned_to = ctx.user_id
    _qr_set(db, ctx, qr, "in_progress", "start")
    return qr


def close_quote_request(db: Session, ctx: Ctx, qr: QuoteRequest, reason: str, note: Optional[str], *,
                        by_requester: bool = False) -> QuoteRequest:
    if qr.status == "closed":
        raise _invalid("close", qr.status, ("new", "in_progress", "quoted"))
    qr.closed_reason = reason
    _qr_set(db, ctx, qr, "closed", "withdraw" if by_requester else "close", reason=reason,
            **({"note": note} if note else {}))
    return qr


def on_quotation_event(db: Session, ctx: Ctx, project: Project, q: Quotation, action: str) -> None:
    """Tarjouksen tilasiirto päivittää tarjouspyynnön: send → quoted (+ yhteys tarjoukseen), accept/reject → closed.
    ctx = valmistajan konteksti (audit)."""
    if action == "send":
        for qr in db.scalars(select(QuoteRequest).where(QuoteRequest.project_id == project.id,
                                                        QuoteRequest.organization_id == project.organization_id,
                                                        QuoteRequest.status.in_(("new", "in_progress", "quoted")))
                             .with_for_update().execution_options(populate_existing=True)):
            qr.quotation_id = q.id
            if qr.status != "quoted":
                _qr_set(db, ctx, qr, "quoted", "quoted", quotation_id=str(q.id))
    elif action in ("accept", "reject"):
        for qr in db.scalars(select(QuoteRequest).where(QuoteRequest.quotation_id == q.id,
                                                        QuoteRequest.status != "closed").with_for_update().execution_options(populate_existing=True)):
            qr.closed_reason = "accepted" if action == "accept" else "rejected"
            _qr_set(db, ctx, qr, "closed", "close", reason=qr.closed_reason, via="quotation")


def quote_request_json(qr: QuoteRequest, variant: str, names: dict[uuid.UUID, str], project_name: Optional[str],
                       quotation: Optional[dict[str, Any]] = None,
                       verified: Optional[dict[uuid.UUID, bool]] = None) -> dict[str, Any]:
    base = {"id": str(qr.id), "number": qr.number, "status": qr.status, "status_label": QR_STATUS_FI[qr.status],
            "project_id": str(qr.project_id), "project_name": project_name, "version": qr.version,
            "message": qr.message, "customer_name": qr.customer_name, "closed_reason": qr.closed_reason,
            "created_at": _iso(qr.created_at), "updated_at": _iso(qr.updated_at), "closed_at": _iso(qr.closed_at)}
    if variant == "internal":
        return {**base, "spec_hash": qr.spec_hash, "quotation_id": str(qr.quotation_id) if qr.quotation_id else None,
                "requester_organization": names.get(qr.requester_org_id),
                "requester_email_verified": (verified or {}).get(qr.requester_org_id),
                "requester_email_unverified_notice": ("Sähköpostia ei vahvistettu"
                                                      if (verified or {}).get(qr.requester_org_id) is False else None),
                "reseller": ({"id": str(qr.reseller_org_id), "name": names.get(qr.reseller_org_id)}
                             if qr.reseller_org_id else None),
                "assigned_to": str(qr.assigned_to) if qr.assigned_to else None}
    return {**base, "manufacturer": {"id": str(qr.organization_id), "name": names.get(qr.organization_id)},
            "quotation": quotation}


def list_quote_requests(db: Session, ctx: Ctx, status: Optional[str], limit: int, offset: int):
    manuf = ctx.is_manufacturer
    cond = [QuoteRequest.organization_id == ctx.org_id] if manuf else [QuoteRequest.requester_org_id == ctx.org_id]
    if status:
        cond.append(QuoteRequest.status == status)
    total = db.scalar(select(func.count()).select_from(QuoteRequest).where(*cond)) or 0
    rows = db.execute(select(QuoteRequest, Project.name).join(Project, Project.id == QuoteRequest.project_id)
                      .where(*cond).order_by(QuoteRequest.created_at.desc(), QuoteRequest.id)
                      .limit(limit).offset(offset)).all()
    names = org_names(db, {x for qr, _ in rows for x in (qr.requester_org_id, qr.reseller_org_id, qr.organization_id)})
    quotes = _customer_quotations(db, [qr.quotation_id for qr, _ in rows if qr.quotation_id])
    variant = "internal" if manuf else "requester"
    ver = org_email_verified(db, {qr.requester_org_id for qr, _ in rows}) if manuf else None
    return [quote_request_json(qr, variant, names, pn, quotes.get(qr.quotation_id), ver) for qr, pn in rows], total


def _customer_quotations(db: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """Asiakasnäkymä (lyhyt) lähetetyistä tarjouksista; ei sisäisiä kenttiä."""
    if not ids:
        return {}
    out = {}
    for q in db.scalars(select(Quotation).where(Quotation.id.in_(ids), Quotation.sent_at.is_not(None))):
        out[q.id] = {"id": str(q.id), "number": q.number, "status": qs.effective_status(q),
                     "total_excl_vat_eur": float(q.total_excl_vat_eur),
                     "total_incl_vat_eur": float(q.total_incl_vat_eur),
                     "contains_example_prices": q.contains_example_prices, "valid_until": _iso(q.valid_until)}
    return out


def quote_request_detail(db: Session, ctx: Ctx, qr: QuoteRequest) -> dict[str, Any]:
    names = org_names(db, {qr.requester_org_id, qr.reseller_org_id, qr.organization_id})
    pname = db.scalar(select(Project.name).where(Project.id == qr.project_id))
    if ctx.is_manufacturer and ctx.org_id == qr.organization_id:
        return quote_request_json(qr, "internal", names, pname, None, org_email_verified(db, {qr.requester_org_id}))
    quotes = _customer_quotations(db, [qr.quotation_id] if qr.quotation_id else [])
    return quote_request_json(qr, "requester", names, pname, quotes.get(qr.quotation_id))


def list_manufacturers(db: Session, ctx: Ctx, limit: int, offset: int, country: Optional[str] = None):
    """Valmistajat, joille kutsuja voi lähettää tarjouspyynnön: avoimesti vastaanottavat + jälleenmyyjän sopimukset.
    Vaihe 5: `country` suodattaa valmistajat, jotka ilmoittavat toimittavansa kyseiseen maahan (ships_to_countries)."""
    ok = Organization.accepts_quote_requests.is_(True)
    if ctx.is_reseller:
        ag = select(ResellerAgreement.manufacturer_org_id).where(ResellerAgreement.reseller_org_id == ctx.org_id,
                                                               ResellerAgreement.active.is_(True))
        ok = ok | Organization.id.in_(ag)
    cond = [Organization.kind == "manufacturer", ok]
    if country:
        cond.append(Organization.id.in_(select(ManufacturerProfile.organization_id).where(
            ManufacturerProfile.ships_to_countries.contains([country.upper()]))))
    total = db.scalar(select(func.count()).select_from(Organization).where(*cond)) or 0
    rows = db.execute(select(Organization.id, Organization.name, Organization.country, Organization.slug,
                             ManufacturerProfile.ships_to_countries, ManufacturerProfile.languages)
                      .outerjoin(ManufacturerProfile, ManufacturerProfile.organization_id == Organization.id)
                      .where(*cond).order_by(Organization.name, Organization.id).limit(limit).offset(offset)).all()
    return [{"id": str(i), "name": n, "country": c, "slug": sl, "ships_to_countries": list(st or []),
             "languages": list(lg or [])} for i, n, c, sl, st, lg in rows], total


# ------------------------------------------------------------------ tilaukset

ORDER_STATUS_FI = {"draft": "luonnos", "confirmed": "vahvistettu", "in_production": "tuotannossa",
                   "delivered": "toimitettu", "completed": "valmis", "cancelled": "peruttu"}
ORDER_TRANSITIONS = {"confirm": (("draft",), "confirmed"), "start_production": (("confirmed",), "in_production"),
                     "mark_delivered": (("in_production",), "delivered"), "complete": (("delivered",), "completed"),
                     "cancel": (("draft", "confirmed", "in_production"), "cancelled")}
SALES_STATUSES = ("confirmed", "in_production", "delivered", "completed")
SHIPMENT_STATUS_FI = {"planned": "suunniteltu", "dispatched": "lähetetty", "delivered": "toimitettu",
                      "cancelled": "peruttu"}


def _event(db: Session, ctx: Ctx, order: Order, kind: str, frm: Optional[str], to: str, note: Optional[str] = None,
           shipment_id: Optional[uuid.UUID] = None) -> None:
    db.add(OrderEvent(order_id=order.id, shipment_id=shipment_id, kind=kind, from_status=frm, to_status=to,
                      note=note, user_id=ctx.user_id))


def production_reasons(db: Session, project: Project) -> list[dict[str, Any]]:
    """Syyt, joiden vuoksi tuotanto on estetty (CLAUDE.md §14). Tyhjä lista = ei estetty."""
    pv = psvc.version_row(db, project)
    model = eng.model_for(psvc.spec_of(pv))
    if not model.production_blocked:
        return []
    return [{"code": i.code, "severity": i.severity.value, "message": i.message, "entity_id": i.entity_id}
            for i in model.issues if i.severity in (Severity.error, Severity.blocks_production)]


def load_order(db: Session, ctx: Ctx, order_id: str, *, lock: bool = False) -> Order:
    oid = _uuid(order_id, "Tilausta")
    stmt = select(Order).where(Order.id == oid, Order.organization_id == ctx.org_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    o = db.scalar(stmt)
    if o is None:
        raise not_found("Tilausta")
    return o


def create_order(db: Session, ctx: Ctx, project: Project, q: Quotation, *, delivery_address: Optional[dict],
                 customer_name: Optional[str], customer_notes: Optional[str],
                 internal_notes: Optional[str] = None) -> Order:
    if q.status != "accepted":
        raise ApiError(409, "INVALID_STATE", f"Tilauksen voi luoda vain hyväksytystä tarjouksesta (tila: {q.status}).",
                       details={"status": q.status})
    if db.scalar(select(Order.id).where(Order.quotation_id == q.id, Order.status != "cancelled")) is not None:
        raise ApiError(409, "ORDER_EXISTS", "Tarjoukselle on jo olemassa aktiivinen tilaus.")
    data = q.data
    t = data["totals"]
    qr = db.scalar(select(QuoteRequest).where(QuoteRequest.quotation_id == q.id,
                                              QuoteRequest.organization_id == ctx.org_id)
                   .order_by(QuoteRequest.created_at.desc()).limit(1))
    reseller_id, pct, cents = None, None, 0
    if qr is not None and qr.reseller_org_id is not None:
        reseller_id = qr.reseller_org_id
        ag = db.scalar(select(ResellerAgreement).where(ResellerAgreement.manufacturer_org_id == ctx.org_id,
                                                       ResellerAgreement.reseller_org_id == reseller_id))
        pct = Decimal(str(ag.commission_pct)) if ag is not None and ag.active else Decimal("0.00")
        cents = commission_cents(int(t["net_cents"]), pct)
    cname = customer_name or data.get("customer_name") or (qr.customer_name if qr else None)
    # BUG-023: tilaus kuuluu tarjouksen vastaanottajalle (tarjouspyynnöstä syntyneellä pyytäjälle)
    cust_org = q.customer_org_id or (qr.requester_org_id if qr is not None else None)
    o = psvc._insert_numbered(db, ctx, Order, "TLK", lambda number: Order(
        organization_id=ctx.org_id, number=number, project_id=project.id, quotation_id=q.id,
        quote_request_id=qr.id if qr else None, reseller_org_id=reseller_id, version=q.version,
        spec_hash=q.spec_hash or "", status="draft", currency=data.get("currency", "EUR"),
        net_cents=int(t["net_cents"]), vat_cents=int(t["vat_cents"]), gross_cents=int(t["gross_cents"]),
        contains_example_prices=q.contains_example_prices, customer_name=cname, delivery_address=delivery_address,
        customer_org_id=cust_org, customer_notes=customer_notes, internal_notes=internal_notes, commission_pct=pct, commission_cents=cents, created_by=ctx.user_id, updated_at=_now()))
    _event(db, ctx, o, "order", None, "draft")
    audit(db, ctx, "order.create", "order", str(o.id),
          {"number": o.number, "quotation_id": str(q.id), "net_cents": o.net_cents, "gross_cents": o.gross_cents,
           "reseller_org_id": str(reseller_id) if reseller_id else None, "commission_cents": cents})
    return o


def order_transition(db: Session, ctx: Ctx, order: Order, project: Project, action: str, note: Optional[str],
                     acknowledge_example_prices: bool) -> Order:
    allowed, target = ORDER_TRANSITIONS[action]
    if order.status not in allowed:
        raise _invalid(action, order.status, allowed)
    if action == "cancel" and (note is None or len(note.strip()) < 3):
        raise ApiError(422, "VALIDATION_ERROR", "Peruutuksen syy (note, vähintään 3 merkkiä) vaaditaan.")
    if action in ("confirm", "start_production"):
        pv = psvc.version_row(db, project)
        if pv.spec_hash != order.spec_hash:
            raise ApiError(409, "STALE", "Tilaus on vanhentunut: suunnitelma on muuttunut tarjouksen jälkeen. "
                                         "Luo uusi tarjous ja tilaus nykyisestä versiosta.",
                           details={"order_version": order.version, "current_version": pv.version})
        reasons = production_reasons(db, project)
        if reasons:     # §14: puuttuvat tekniset tiedot estävät tuotannon; luonnostilaus sallittu
            audit(db, ctx, f"order.{action}.refused", "order", str(order.id), {"code": "PRODUCTION_BLOCKED",
                                                                               "reasons": len(reasons)})
            db.commit()
            raise ApiError(409, "PRODUCTION_BLOCKED",
                           "Tuotanto on estetty: suunnitelmassa on vahvistamattomia tai puuttuvia teknisiä tietoja. "
                           "Tilausta ei voi vahvistaa tai viedä tuotantoon ennen validointia (luonnostilaus on sallittu).",
                           details={"reasons": reasons})
        if action == "confirm" and order.contains_example_prices and not acknowledge_example_prices:
            raise ApiError(409, "EXAMPLE_PRICES", "Tilaus perustuu esimerkkihintoihin (ESIMERKKIHINTA – EI SITOVA). "
                           "Vahvistus vaatii kuittauksen: acknowledge_example_prices=true.",
                           details={"contains_example_prices": True})
    before, now = order.status, _now()
    order.status, order.updated_at = target, now
    if action == "confirm":
        order.confirmed_by, order.confirmed_at = ctx.user_id, now
    if action == "cancel":
        order.cancel_reason = note.strip()
        from . import production as prod        # vaihe 4: aktiiviset tuotantotyöt perutaan, varaukset puretaan
        prod.cancel_jobs_for_order(db, ctx, order, f"Tilaus peruttu: {note.strip()}")
        for sh in db.scalars(select(Shipment).where(Shipment.order_id == order.id,
                                                    Shipment.status.in_(("planned", "dispatched")))):
            _event(db, ctx, order, "shipment", sh.status, "cancelled", "Tilaus peruttu", sh.id)
            sh.status, sh.updated_at = "cancelled", now
    _event(db, ctx, order, "order", before, target, note)
    audit(db, ctx, f"order.{action}", "order", str(order.id),
          {"number": order.number, "from": before, "to": target,
           **({"note": note} if note else {}),
           **({"acknowledged_example_prices": bool(acknowledge_example_prices)} if action == "confirm" else {})})
    return order


def create_order_purchase_draft(db: Session, ctx: Ctx, order: Order, body: dict[str, Any]) -> dict[str, Any]:
    """Hankintaluonnos Vaaralle olemassa olevalla työkalulla create_purchase_order_draft. EI lähetystä."""
    if order.status == "cancelled":
        raise _invalid("purchase_order_draft", order.status, ("draft", "confirmed", "in_production", "delivered", "completed"))
    if order.purchase_order_id is not None:
        st = db.scalar(select(PurchaseOrder.status).where(PurchaseOrder.id == order.purchase_order_id))
        if st not in (None, "stale"):
            raise ApiError(409, "PURCHASE_ORDER_EXISTS", "Tilaukselle on jo hankintaluonnos.",
                           details={"purchase_order_id": str(order.purchase_order_id), "status": st})
    project = psvc.get_project(db, ctx, str(order.project_id))
    if psvc.version_row(db, project).spec_hash != order.spec_hash:
        raise ApiError(409, "STALE", "Tilaus on vanhentunut: suunnitelma on muuttunut. Luo uusi tarjous ja tilaus.")
    res = psvc.run_tool(db, ctx, str(order.project_id), "create_purchase_order_draft",
                        {k: v for k, v in body.items() if v is not None})
    po_id = uuid.UUID(res["result"]["purchase_order_id"])
    order.purchase_order_id, order.updated_at = po_id, _now()
    audit(db, ctx, "order.purchase_order_draft", "order", str(order.id),
          {"purchase_order_id": str(po_id), "sent": False})
    return res["result"]


def mark_purchase_order_sent(db: Session, ctx: Ctx, po: PurchaseOrder) -> PurchaseOrder:
    """Pelkkä tilamerkintä (approved → sent). Mitään ei lähetetä (CLAUDE.md §7, §22)."""
    if po.status != "approved":
        raise _invalid("mark_sent", po.status, ("approved",))
    project = db.scalar(select(Project).where(Project.id == po.project_id, Project.organization_id == ctx.org_id))
    cur = psvc.version_row(db, project) if project is not None else None
    if cur is None or po.version != cur.version or (po.data or {}).get("spec_hash") != cur.spec_hash:
        raise ApiError(409, "STALE", "Tilausluonnos on vanhentunut: suunnitelma on muuttunut.")
    po.status, po.sent_by, po.sent_at = "sent", ctx.user_id, _now()
    audit(db, ctx, "purchase_order.mark_sent", "purchase_order", str(po.id), {"number": po.number, "transmitted": False})
    return po


# ------------------------------------------------------------------ toimitukset

def load_shipment(db: Session, order: Order, shipment_id: str, *, lock: bool = False) -> Shipment:
    sid = _uuid(shipment_id, "Toimitusta")
    stmt = select(Shipment).where(Shipment.id == sid, Shipment.order_id == order.id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    sh = db.scalar(stmt)
    if sh is None:
        raise not_found("Toimitusta")
    return sh


MAX_SHIPMENTS_PER_ORDER = 50


def create_shipment(db: Session, ctx: Ctx, order: Order, planned_date: Optional[date], address: Optional[dict],
                    tracking_note: Optional[str]) -> Shipment:
    if order.status not in ("confirmed", "in_production"):
        raise _invalid("create_shipment", order.status, ("confirmed", "in_production"))
    n = db.scalar(select(func.count()).select_from(Shipment).where(Shipment.order_id == order.id)) or 0
    if n >= MAX_SHIPMENTS_PER_ORDER:
        raise ApiError(409, "LIMIT", f"Tilauksella voi olla enintään {MAX_SHIPMENTS_PER_ORDER} toimitusta.")
    sh = Shipment(order_id=order.id, organization_id=ctx.org_id, planned_date=planned_date,
                  delivery_address=address if address is not None else order.delivery_address, status="planned",
                  tracking_note=tracking_note, created_by=ctx.user_id, updated_at=_now())
    db.add(sh)
    db.flush()
    _event(db, ctx, order, "shipment", None, "planned", None, sh.id)
    audit(db, ctx, "shipment.create", "shipment", str(sh.id), {"order_id": str(order.id),
                                                               "planned_date": _iso_d(planned_date)})
    return sh


def _iso_d(d: Optional[date]) -> Optional[str]:
    return d.isoformat() if d else None


SHIPMENT_TRANSITIONS = {"dispatch": (("planned",), "dispatched"), "deliver": (("dispatched",), "delivered"),
                        "cancel": (("planned", "dispatched"), "cancelled")}


def update_shipment(db: Session, ctx: Ctx, order: Order, sh: Shipment, upd: dict[str, Any]) -> Shipment:
    if sh.status not in ("planned", "dispatched"):
        raise _invalid("update_shipment", sh.status, ("planned", "dispatched"))
    for k in ("planned_date", "delivery_address", "tracking_note"):
        if k in upd:
            setattr(sh, k, upd[k])
    sh.updated_at = _now()
    _event(db, ctx, order, "shipment", sh.status, sh.status, "Toimitustiedot päivitetty", sh.id)
    audit(db, ctx, "shipment.update", "shipment", str(sh.id), {"order_id": str(order.id), "fields": sorted(upd)})
    return sh


def shipment_transition(db: Session, ctx: Ctx, order: Order, sh: Shipment, action: str, note: Optional[str]) -> Shipment:
    allowed, target = SHIPMENT_TRANSITIONS[action]
    if sh.status not in allowed:
        raise _invalid(action, sh.status, allowed)
    if order.status == "cancelled":
        raise _invalid(action, order.status, ("confirmed", "in_production", "delivered", "completed"))
    before, now = sh.status, _now()
    sh.status, sh.updated_at = target, now
    if action == "dispatch":
        sh.dispatched_at = now
    elif action == "deliver":
        sh.delivered_at = now
    _event(db, ctx, order, "shipment", before, target, note, sh.id)
    audit(db, ctx, f"shipment.{action}", "shipment", str(sh.id),
          {"order_id": str(order.id), "from": before, "to": target, **({"note": note} if note else {})})
    return sh


# ------------------------------------------------------------------ serialisointi

def shipment_json(sh: Shipment, events: list[OrderEvent]) -> dict[str, Any]:
    return {"id": str(sh.id), "order_id": str(sh.order_id), "status": sh.status,
            "status_label": SHIPMENT_STATUS_FI[sh.status], "planned_date": _iso_d(sh.planned_date),
            "delivery_address": sh.delivery_address, "tracking_note": sh.tracking_note,
            "dispatched_at": _iso(sh.dispatched_at), "delivered_at": _iso(sh.delivered_at),
            "created_at": _iso(sh.created_at), "events": [event_json(e) for e in events]}


def event_json(e: OrderEvent) -> dict[str, Any]:
    return {"id": str(e.id), "kind": e.kind, "shipment_id": str(e.shipment_id) if e.shipment_id else None,
            "from_status": e.from_status, "to_status": e.to_status, "note": e.note, "created_at": _iso(e.created_at)}


def order_json(o: Order, variant: str, *, quotation_number: Optional[str] = None, shipments: Optional[list] = None,
               events: Optional[list] = None, reseller_name: Optional[str] = None,
               blockers: Optional[list[dict[str, Any]]] = None,
               customer_verified: Optional[bool] = None) -> dict[str, Any]:
    """variant: internal (valmistaja owner/designer) | reseller (oma myynti + provisio) | customer.
    Mikään variantti ei sisällä kustannuksia tai katteita (niitä ei tallenneta tilaukselle)."""
    base = {"id": str(o.id), "number": o.number, "status": o.status, "status_label": ORDER_STATUS_FI[o.status],
            "project_id": str(o.project_id), "quotation_id": str(o.quotation_id), "quotation_number": quotation_number,
            "version": o.version, "currency": o.currency, "net_cents": o.net_cents, "vat_cents": o.vat_cents,
            "gross_cents": o.gross_cents, "contains_example_prices": o.contains_example_prices,
            "example_price_notice": qs.EXAMPLE_NOTICE if o.contains_example_prices else None,
            "customer_name": o.customer_name, "delivery_address": o.delivery_address,
            "customer_notes": o.customer_notes, "notes": o.customer_notes,      # notes = vanhentunut alias (BUG-024)
            "created_at": _iso(o.created_at), "updated_at": _iso(o.updated_at), "confirmed_at": _iso(o.confirmed_at),
            "cancel_reason": o.cancel_reason}
    if shipments is not None:
        base["shipments"] = shipments
    if events is not None:
        base["events"] = events
    if variant == "customer":
        return base
    if variant == "reseller":
        return {**base, "commission_pct": pct_str(o.commission_pct) if o.commission_pct is not None else None,
                "commission_cents": o.commission_cents}
    out = {**base, "internal_notes": o.internal_notes,
           "customer_org_id": str(o.customer_org_id) if o.customer_org_id else None,
           "customer_email_verified": customer_verified,
           "customer_email_unverified_notice": "Sähköpostia ei vahvistettu" if customer_verified is False else None,
           "spec_hash": o.spec_hash, "quote_request_id": str(o.quote_request_id) if o.quote_request_id else None,
           "purchase_order_id": str(o.purchase_order_id) if o.purchase_order_id else None,
           "reseller": ({"id": str(o.reseller_org_id), "name": reseller_name} if o.reseller_org_id else None),
           "commission_pct": pct_str(o.commission_pct) if o.commission_pct is not None else None,
           "commission_cents": o.commission_cents, "created_by": str(o.created_by) if o.created_by else None,
           "confirmed_by": str(o.confirmed_by) if o.confirmed_by else None}
    if blockers is not None:
        out["production_blocked"] = bool(blockers)
        out["production_blockers"] = blockers
    return out


def order_detail(db: Session, o: Order, variant: str, *, with_blockers: bool = False) -> dict[str, Any]:
    qnum = db.scalar(select(Quotation.number).where(Quotation.id == o.quotation_id))
    shs = list(db.scalars(select(Shipment).where(Shipment.order_id == o.id).order_by(Shipment.created_at, Shipment.id)))
    evs = list(db.scalars(select(OrderEvent).where(OrderEvent.order_id == o.id)
                          .order_by(OrderEvent.created_at, OrderEvent.id).limit(500)))
    by_sh: dict[uuid.UUID, list[OrderEvent]] = {}
    for e in evs:
        if e.shipment_id:
            by_sh.setdefault(e.shipment_id, []).append(e)
    rname = org_names(db, {o.reseller_org_id}).get(o.reseller_org_id) if o.reseller_org_id else None
    blockers = None
    if with_blockers and variant == "internal":
        project = db.get(Project, o.project_id)
        blockers = production_reasons(db, project) if project is not None else []
    cv = org_email_verified(db, {o.customer_org_id}).get(o.customer_org_id) if variant == "internal" else None
    return order_json(o, variant, quotation_number=qnum, shipments=[shipment_json(s, by_sh.get(s.id, [])) for s in shs],
                      events=[event_json(e) for e in evs if e.kind == "order"], reseller_name=rname, blockers=blockers,
                      customer_verified=cv)


def order_variant(ctx: Ctx) -> str:
    if ctx.is_manufacturer:
        return "internal" if ctx.can_edit else "customer"
    return "reseller" if ctx.is_reseller else "customer"


def list_orders(db: Session, ctx: Ctx, status: Optional[str], limit: int, offset: int):
    variant = order_variant(ctx)
    if ctx.is_manufacturer:
        cond = [Order.organization_id == ctx.org_id]      # valmistajan katselija saa asiakasnäkymän (ei provisiota)
    elif ctx.is_reseller:
        cond = [Order.reseller_org_id == ctx.org_id, Order.status != "draft"]
    else:
        shared = select(ProjectShare.project_id).where(ProjectShare.customer_org_id == ctx.org_id,
                                                       ProjectShare.revoked_at.is_(None))
        cond = [Order.customer_org_id == ctx.org_id, Order.project_id.in_(shared), Order.status != "draft"]
    if status:
        cond.append(Order.status == status)
    total = db.scalar(select(func.count()).select_from(Order).where(*cond)) or 0
    rows = db.execute(select(Order, Quotation.number).join(Quotation, Quotation.id == Order.quotation_id)
                      .where(*cond).order_by(Order.created_at.desc(), Order.id).limit(limit).offset(offset)).all()
    names = org_names(db, {o.reseller_org_id for o, _ in rows if o.reseller_org_id})
    ver = org_email_verified(db, {o.customer_org_id for o, _ in rows}) if variant == "internal" else {}
    return [order_json(o, variant, quotation_number=n, reseller_name=names.get(o.reseller_org_id),
                       customer_verified=ver.get(o.customer_org_id)) for o, n in rows], total


def load_order_for_viewer(db: Session, ctx: Ctx, order_id: str) -> Order:
    """Tilaus kutsujan näkökulmasta (valmistaja / jälleenmyyjä / jaetun projektin asiakas); muuten 404."""
    oid = _uuid(order_id, "Tilausta")
    o = db.scalar(select(Order).where(Order.id == oid))
    if o is None:
        raise not_found("Tilausta")
    if ctx.is_manufacturer:
        ok = o.organization_id == ctx.org_id
    elif ctx.is_reseller:
        ok = o.reseller_org_id == ctx.org_id and o.status != "draft"
    else:
        ok = o.status != "draft" and o.customer_org_id == ctx.org_id and db.scalar(select(ProjectShare.id).where(
            ProjectShare.project_id == o.project_id, ProjectShare.customer_org_id == ctx.org_id,
            ProjectShare.revoked_at.is_(None))) is not None
    if not ok:
        raise not_found("Tilausta")
    return o


# ------------------------------------------------------------------ jälleenmyyjät

def agreement_json(a: ResellerAgreement, names: dict[uuid.UUID, str]) -> dict[str, Any]:
    return {"id": str(a.id), "manufacturer": {"id": str(a.manufacturer_org_id), "name": names.get(a.manufacturer_org_id)},
            "reseller": {"id": str(a.reseller_org_id), "name": names.get(a.reseller_org_id)},
            "commission_pct": pct_str(a.commission_pct), "active": a.active, "created_at": _iso(a.created_at),
            "updated_at": _iso(a.updated_at)}


def list_agreements(db: Session, ctx: Ctx, limit: int, offset: int):
    col = ResellerAgreement.manufacturer_org_id if ctx.is_manufacturer else ResellerAgreement.reseller_org_id
    cond = (col == ctx.org_id,)
    total = db.scalar(select(func.count()).select_from(ResellerAgreement).where(*cond)) or 0
    rows = db.scalars(select(ResellerAgreement).where(*cond).order_by(ResellerAgreement.created_at, ResellerAgreement.id)
                      .limit(limit).offset(offset)).all()
    names = org_names(db, {x for a in rows for x in (a.manufacturer_org_id, a.reseller_org_id)})
    return [agreement_json(a, names) for a in rows], total


def update_agreement(db: Session, ctx: Ctx, agreement_id: str, commission_pct: Optional[Decimal],
                     active: Optional[bool]) -> ResellerAgreement:
    aid = _uuid(agreement_id, "Sopimusta")
    a = db.scalar(select(ResellerAgreement).where(ResellerAgreement.id == aid,
                                                  ResellerAgreement.manufacturer_org_id == ctx.org_id).with_for_update().execution_options(populate_existing=True))
    if a is None:
        raise not_found("Sopimusta")
    old = (pct_str(a.commission_pct), a.active)
    if commission_pct is not None:
        a.commission_pct = commission_pct
    if active is not None:
        a.active = active
    a.updated_at = _now()
    audit(db, ctx, "reseller.agreement_update", "reseller_agreement", str(a.id),
          {"from": {"commission_pct": old[0], "active": old[1]},
           "to": {"commission_pct": pct_str(a.commission_pct), "active": a.active},
           "note": "Muutos koskee vain uusia tilauksia; olemassa olevien tilausten provisio on jäädytetty."})
    return a


def _sales_cond(frm: Optional[date], to: Optional[date]) -> list:
    cond = [Order.status.in_(SALES_STATUSES), Order.confirmed_at.is_not(None)]
    if frm:
        cond.append(Order.confirmed_at >= datetime.combine(frm, datetime.min.time(), tzinfo=timezone.utc))
    if to:
        cond.append(Order.confirmed_at < datetime.combine(to + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc))
    return cond


def reseller_sales_report(db: Session, ctx: Ctx, frm: Optional[date], to: Optional[date], limit: int, offset: int):
    """Myynti per jälleenmyyjä (valmistajalle). Vahvistetut tilaukset (confirmed…completed, ei peruttuja)."""
    cond = _sales_cond(frm, to) + [Order.organization_id == ctx.org_id]
    agg = {r: (n, net, com) for r, n, net, com in db.execute(
        select(Order.reseller_org_id, func.count(), func.coalesce(func.sum(Order.net_cents), 0),
               func.coalesce(func.sum(Order.commission_cents), 0)).where(*cond).group_by(Order.reseller_org_id))}
    cond_ag = (ResellerAgreement.manufacturer_org_id == ctx.org_id,)
    total = db.scalar(select(func.count()).select_from(ResellerAgreement).where(*cond_ag)) or 0
    ags = db.scalars(select(ResellerAgreement).where(*cond_ag).order_by(ResellerAgreement.created_at, ResellerAgreement.id)
                     .limit(limit).offset(offset)).all()
    names = org_names(db, {a.reseller_org_id for a in ags})
    rows = []
    for a in ags:
        n, net, com = agg.get(a.reseller_org_id, (0, 0, 0))
        rows.append({"reseller_org_id": str(a.reseller_org_id), "reseller": names.get(a.reseller_org_id),
                     "commission_pct": pct_str(a.commission_pct), "active": a.active, "orders": int(n),
                     "net_cents": int(net), "commission_cents": int(com)})
    dn, dnet, _ = agg.get(None, (0, 0, 0))
    tot_n = sum(v[0] for k, v in agg.items() if k is not None)
    return {"from": _iso_d(frm), "to": _iso_d(to), "currency": "EUR", "resellers": rows,
            "direct": {"orders": int(dn), "net_cents": int(dnet)},
            "totals": {"orders": int(tot_n), "net_cents": int(sum(v[1] for k, v in agg.items() if k is not None)),
                       "commission_cents": int(sum(v[2] for k, v in agg.items() if k is not None))}}, total


def reseller_summary(db: Session, ctx: Ctx, frm: Optional[date], to: Optional[date]) -> dict[str, Any]:
    cond = _sales_cond(frm, to) + [Order.reseller_org_id == ctx.org_id]
    n, net, com = db.execute(select(func.count(), func.coalesce(func.sum(Order.net_cents), 0),
                                    func.coalesce(func.sum(Order.commission_cents), 0)).where(*cond)).one()
    return {"from": _iso_d(frm), "to": _iso_d(to), "currency": "EUR", "orders": int(n), "net_cents": int(net),
            "commission_cents": int(com)}

"""Vaihe 5 (organisaatio): kieli/maa, brändäys (white label), upotusasetukset, valmistajaprofiili, liidit, välityskirjaukset.

Julkiset reitit (brändäys, upotus, hakemisto): `routers/public.py`. Ks. docs/PHASE5.md ja docs/API.md "Vaihe 5".
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, Literal, Optional

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .. import intl_validation as iv
from ..auth import Ctx, get_ctx, require_manufacturer_editor, require_manufacturer_owner, require_owner
from ..db import get_db
from ..db.models import (EmbedLead, ManufacturerProfile, MarketplaceReferral, OrgBranding, OrgEmbedSettings,
                         Organization)
from ..errors import ApiError, not_found
from ..i18n import LANGS
from ..services import intl as isvc
from ..services.audit import audit
from ..validation import In

router = APIRouter(prefix="/api", tags=["intl"])
Limit = Query(50, ge=1, le=200)
Offset = Query(0, ge=0, le=100_000)
Lang = Literal["fi", "sv", "en", "de"]
Currency = Literal["EUR", "SEK", "NOK"]


def _total(response: Response, n: int) -> None:
    response.headers["X-Total-Count"] = str(n)


def _org(db: Session, ctx: Ctx) -> Organization:
    return db.get(Organization, ctx.org_id)


# ------------------------------------------------------------------ kieli ja maa

class LocaleIn(In):
    """Osittainen päivitys: vain annetut kentät muuttuvat; `display_currency: null` palauttaa maan valuutan."""
    language: Optional[Lang] = None
    country: Optional[str] = None
    display_currency: Optional[Currency] = None

    @field_validator("country")
    @classmethod
    def _country(cls, v):
        return iv.check_country(v)


@router.get("/org/locale")
def get_locale(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    return isvc.org_locale_json(_org(db, ctx))


@router.patch("/org/locale")
def patch_locale(body: LocaleIn, ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    org = _org(db, ctx)
    before = isvc.org_locale_json(org)
    sent = body.model_fields_set
    if "language" in sent:
        if body.language is None:
            raise ApiError(422, "VALIDATION_ERROR", "language ei voi olla null (oletus fi).")
        org.language = body.language
    if "country" in sent:
        if body.country is None:
            raise ApiError(422, "VALIDATION_ERROR", "country ei voi olla null.")
        org.country = isvc.require_country(body.country)
    if "display_currency" in sent:
        org.display_currency = body.display_currency
    audit(db, ctx, "org.locale", "organization", str(org.id), {"before": before, "after": isvc.org_locale_json(org)})
    db.commit()
    return isvc.org_locale_json(org)


# ------------------------------------------------------------------ brändäys

Color = Annotated[str, StringConstraints(strip_whitespace=True, max_length=7)]


class BrandingIn(In):
    """Osittainen päivitys (vain annetut kentät). Julkaisu vaatii slugin."""
    slug: Optional[str] = Field(None, max_length=63)
    custom_domain: Optional[str] = Field(None, max_length=253)
    brand_name: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]] = None
    logo_url: Optional[str] = Field(None, max_length=500)
    primary_color: Optional[Color] = None
    secondary_color: Optional[Color] = None
    accent_color: Optional[Color] = None
    email_signature: Optional[str] = Field(None, max_length=1000)
    published: Optional[bool] = None

    @field_validator("slug")
    @classmethod
    def _slug(cls, v):
        return iv.check_slug(v)

    @field_validator("custom_domain")
    @classmethod
    def _dom(cls, v):
        return iv.check_domain(v)

    @field_validator("brand_name")
    @classmethod
    def _bname(cls, v):
        return iv.check_brand_name(v)

    @field_validator("logo_url")
    @classmethod
    def _logo(cls, v):
        # BUG-052: ulkoista logo_url:ia ei tueta (CSP img-src sallii vain oman API-originin; ei kolmannen osapuolen
        # seurantapikseliä kävijöille). Lataa logo (POST /api/org/branding/logo). null tyhjentää vanhan arvon.
        if v is not None:
            raise ValueError("ulkoinen logo_url ei ole tuettu; lataa logo osoitteeseen POST /api/org/branding/logo")
        return None

    @field_validator("primary_color", "secondary_color", "accent_color")
    @classmethod
    def _color(cls, v):
        return iv.check_hex_color(v)

    @field_validator("email_signature")
    @classmethod
    def _sig(cls, v):
        return iv.check_signature(v)


def _branding_row(db: Session, org: Organization) -> OrgBranding:
    br = db.get(OrgBranding, org.id)
    if br is None:
        br = OrgBranding(organization_id=org.id, published=False)
        db.add(br)
        db.flush()
    return br


def _commit_unique(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        msg = str(getattr(e, "orig", e))
        if "uq_organizations_slug" in msg:
            raise ApiError(409, "SLUG_TAKEN", "Tunnus (slug) on jo käytössä.") from None
        if "uq_organizations_custom_domain" in msg:
            raise ApiError(409, "DOMAIN_TAKEN", "Verkkotunnus on jo toisen organisaation käytössä.") from None
        raise


@router.get("/org/branding")
def get_branding(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    if not ctx.can_edit:
        from ..errors import forbidden
        raise forbidden("Brändäyksen asetukset näkee omistaja tai suunnittelija.")
    org = _org(db, ctx)
    return isvc.branding_admin_json(org, isvc.get_branding(db, org.id))


@router.patch("/org/branding")
def patch_branding(body: BrandingIn, ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    org = _org(db, ctx)
    br = _branding_row(db, org)
    sent = body.model_fields_set
    changed: list[str] = []
    if "slug" in sent:
        if body.slug is None and (body.published or (br.published and "published" not in sent)):
            raise ApiError(422, "VALIDATION_ERROR", "Julkaistu brändäys vaatii tunnuksen (slug).")
        if body.slug != org.slug:
            if body.slug is not None:
                isvc.claim_slug(db, org, body.slug)               # SEC-043: toisen karenssissa oleva slug → 409
            if org.slug:
                isvc.reserve_slug(db, org, org.slug)              # vapautuva slug varataan entiselle omistajalle
        org.slug = body.slug
        changed.append("slug")
    if "custom_domain" in sent:
        isvc.set_custom_domain(db, org, body.custom_domain)   # SEC-042: vahvistamaton väite + DNS TXT -haaste
        changed.append("custom_domain")
    if "brand_name" in sent:
        br.brand_name = body.brand_name
        changed.append("brand_name")
    if "logo_url" in sent:
        br.logo_url = body.logo_url
        if body.logo_url is not None:                # ulkoinen osoite korvaa ladatun kuvan
            br.logo_data = br.logo_content_type = br.logo_sha256 = None
        changed.append("logo_url")
    for f in ("primary_color", "secondary_color", "accent_color"):
        if f in sent:
            setattr(br, f, getattr(body, f))
            changed.append(f)
    if "email_signature" in sent:
        br.email_signature = body.email_signature
        changed.append("email_signature")
    if "published" in sent:
        if body.published is None:
            raise ApiError(422, "VALIDATION_ERROR", "published on true tai false.")
        if body.published and not org.slug:
            raise ApiError(422, "VALIDATION_ERROR", "Julkaisu vaatii tunnuksen (slug).")
        br.published = body.published
        changed.append("published")
    br.updated_at = datetime.now(timezone.utc)
    audit(db, ctx, "org.branding", "organization", str(org.id), {"fields": changed})
    _commit_unique(db)
    return isvc.branding_admin_json(org, br)


@router.post("/org/branding/domain/verify")
def verify_domain(ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    """SEC-042: tarkistaa DNS TXT -haasteen (`domain_verification` GET/PATCH /api/org/branding -vastauksessa) ja asettaa
    verkkotunnuksen vahvistetuksi. Tarkistus ei ole vielä kytketty (501 DOMAIN_VERIFICATION_UNAVAILABLE, OQ-I-006)."""
    org = _org(db, ctx)
    ok = isvc.verify_domain(db, org)
    if ok:
        audit(db, ctx, "org.branding.domain_verified", "organization", str(org.id), {"domain": org.custom_domain})
    _commit_unique(db)
    return {"verified": ok, "domain_verification": isvc.verify_record(org)}


class LogoIn(In):
    content_type: Literal["image/png", "image/jpeg", "image/webp"]
    data_base64: str = Field(min_length=8, max_length=400_000)


@router.post("/org/branding/logo")
def upload_logo(body: LogoIn, ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    """Logo base64-JSONina (png/jpeg/webp, enintään LOGO_MAX_BYTES; SVG ei sallita). Korvaa ulkoisen logo_url:n."""
    try:
        data, ctype = iv.decode_logo(body.content_type, body.data_base64)
    except ValueError as e:
        raise ApiError(422, "LOGO_INVALID", f"Logo ei kelpaa: {e}") from None
    org = _org(db, ctx)
    br = _branding_row(db, org)
    br.logo_data, br.logo_content_type, br.logo_sha256 = data, ctype, hashlib.sha256(data).hexdigest()
    br.logo_url = None
    br.updated_at = datetime.now(timezone.utc)
    audit(db, ctx, "org.branding.logo", "organization", str(org.id), {"bytes": len(data), "content_type": ctype})
    db.commit()
    return isvc.branding_admin_json(org, br)


@router.delete("/org/branding/logo")
def delete_logo(ctx: Ctx = Depends(require_owner), db: Session = Depends(get_db)):
    org = _org(db, ctx)
    br = _branding_row(db, org)
    br.logo_data = br.logo_content_type = br.logo_sha256 = br.logo_url = None
    br.updated_at = datetime.now(timezone.utc)
    audit(db, ctx, "org.branding.logo_delete", "organization", str(org.id))
    db.commit()
    return isvc.branding_admin_json(org, br)


# ------------------------------------------------------------------ upotus

class EmbedIn(In):
    enabled: Optional[bool] = None
    allowed_origins: Optional[list[str]] = Field(None, max_length=iv.MAX_ORIGINS)

    @field_validator("allowed_origins")
    @classmethod
    def _origins(cls, v):
        return None if v is None else iv.check_origins(v)


@router.get("/org/embed")
def get_embed(ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    org = _org(db, ctx)
    return isvc.embed_json(org, isvc.get_embed(db, org.id))


@router.patch("/org/embed")
def patch_embed(body: EmbedIn, ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    org = _org(db, ctx)
    es = db.get(OrgEmbedSettings, org.id)
    if es is None:
        es = OrgEmbedSettings(organization_id=org.id, enabled=False, allowed_origins=[])
        db.add(es)
    sent = body.model_fields_set
    if "allowed_origins" in sent:
        if body.allowed_origins is None:
            raise ApiError(422, "VALIDATION_ERROR", "allowed_origins ei voi olla null.")
        es.allowed_origins = body.allowed_origins
    if "enabled" in sent:
        if body.enabled is None:
            raise ApiError(422, "VALIDATION_ERROR", "enabled on true tai false.")
        es.enabled = body.enabled
    if es.enabled and (not org.slug or not es.allowed_origins):
        raise ApiError(422, "VALIDATION_ERROR", "Upotus vaatii tunnuksen (slug) ja vähintään yhden sallitun origin-osoitteen.")
    es.updated_at = datetime.now(timezone.utc)
    audit(db, ctx, "org.embed", "organization", str(org.id), {"enabled": es.enabled, "origins": len(es.allowed_origins)})
    db.commit()
    return isvc.embed_json(org, es)


# ------------------------------------------------------------------ markkinapaikan valmistajaprofiili

class MarketplaceProfileIn(In):
    listed: Optional[bool] = None
    description: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]] = None
    website: Optional[str] = Field(None, max_length=300)
    ships_to_countries: Optional[list[str]] = Field(None, max_length=40)
    languages: Optional[list[Lang]] = Field(None, max_length=4)

    @field_validator("website")
    @classmethod
    def _web(cls, v):
        return iv.check_https_url(v, what="website")

    @field_validator("ships_to_countries")
    @classmethod
    def _ships(cls, v):
        if v is None:
            return v
        out: list[str] = []
        for c in v:
            c = iv.check_country(c)
            if c not in out:
                out.append(c)
        return out


@router.get("/org/marketplace-profile")
def get_marketplace_profile(ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    org = _org(db, ctx)
    return isvc.manufacturer_profile_admin_json(org, db.get(ManufacturerProfile, org.id))


@router.patch("/org/marketplace-profile")
def patch_marketplace_profile(body: MarketplaceProfileIn, ctx: Ctx = Depends(require_manufacturer_owner),
                              db: Session = Depends(get_db)):
    """Valmistajan julkinen hakemistoprofiili (opt-in). Listaus vaatii slugin; ei maksuja eikä provisioita."""
    org = _org(db, ctx)
    mp = db.get(ManufacturerProfile, org.id)
    if mp is None:
        mp = ManufacturerProfile(organization_id=org.id, listed=False, ships_to_countries=[], languages=[])
        db.add(mp)
    sent = body.model_fields_set
    if "ships_to_countries" in sent:
        if body.ships_to_countries is None:
            raise ApiError(422, "VALIDATION_ERROR", "ships_to_countries ei voi olla null.")
        for c in body.ships_to_countries:
            isvc.require_country(c)
        mp.ships_to_countries = body.ships_to_countries
    if "languages" in sent:
        if body.languages is None:
            raise ApiError(422, "VALIDATION_ERROR", "languages ei voi olla null.")
        mp.languages = list(dict.fromkeys(body.languages))
    if "description" in sent:
        mp.description = body.description or None
    if "website" in sent:
        mp.website = body.website
    if "listed" in sent:
        if body.listed is None:
            raise ApiError(422, "VALIDATION_ERROR", "listed on true tai false.")
        mp.listed = body.listed
    if mp.listed and not org.slug:
        raise ApiError(422, "VALIDATION_ERROR", "Hakemistolistaus vaatii tunnuksen (slug): aseta se PATCH /api/org/branding.")
    mp.updated_at = datetime.now(timezone.utc)
    audit(db, ctx, "org.marketplace_profile", "organization", str(org.id),
          {"listed": mp.listed, "ships_to": mp.ships_to_countries, "languages": mp.languages})
    db.commit()
    return isvc.manufacturer_profile_admin_json(org, mp)


@router.get("/org/referrals")
def list_referrals(response: Response, limit: int = Limit, offset: int = Offset,
                   ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    """Markkinapaikka- ja upotusvälitysten kirjaus (vain kirjaus: ei maksuja, ei provisioita; commission_pct = null)."""
    cond = (MarketplaceReferral.manufacturer_org_id == ctx.org_id,)
    _total(response, db.scalar(select(func.count()).select_from(MarketplaceReferral).where(*cond)) or 0)
    rows = db.scalars(select(MarketplaceReferral).where(*cond)
                      .order_by(MarketplaceReferral.created_at.desc(), MarketplaceReferral.id).limit(limit).offset(offset))
    return [{"id": str(r.id), "source": r.source, "country": r.country,
             "quote_request_id": str(r.quote_request_id) if r.quote_request_id else None,
             "lead_id": str(r.lead_id) if r.lead_id else None,
             "commission_pct": None, "charged": False, "created_at": r.created_at.isoformat()} for r in rows]


# ------------------------------------------------------------------ liidit (upotetun suunnittelijan tarjouspyynnöt)

LEAD_STATUSES = ("new", "in_progress", "closed")


def lead_json(l: EmbedLead, detail: bool = False) -> dict[str, Any]:
    out = {"id": str(l.id), "status": l.status, "contact_name": l.contact_name, "contact_email": l.contact_email,
           "contact_phone": l.contact_phone, "message": l.message, "country": l.country, "language": l.language,
           "project_id": str(l.project_id) if l.project_id else None, "version": l.version, "spec_hash": l.spec_hash,
           "anonymized": l.anonymized_at is not None, "source": l.source,
           "desired_delivery_month": l.desired_delivery_month, "site_municipality": l.site_municipality,
           "consent_at": l.consent_at.isoformat(), "created_at": l.created_at.isoformat(),
           "updated_at": l.updated_at.isoformat() if l.updated_at else None}
    if detail:    # konfiguraattoriliidi: asiakkaan valinnat ja hänen näkemänsä hinta-arvio (asiakastaso, ei sisäisiä kustannuksia)
        out["configuration"] = l.configuration
        out["price_estimate"] = l.price_estimate
    return out


@router.get("/leads")
def list_leads(response: Response, status: Optional[Literal["new", "in_progress", "closed"]] = None,
               limit: int = Limit, offset: int = Offset, ctx: Ctx = Depends(require_manufacturer_editor),
               db: Session = Depends(get_db)):
    """Upotetusta suunnittelijasta saapuneet tarjouspyyntöliidit (valmistajan owner/designer). Sisältää yhteystiedot
    (henkilötietoja, suostumus `consent_at`); ei hintoja eikä kustannuksia. Projekti avautuu `GET /api/projects/{project_id}`."""
    cond = [EmbedLead.organization_id == ctx.org_id]
    if status:
        cond.append(EmbedLead.status == status)
    _total(response, db.scalar(select(func.count()).select_from(EmbedLead).where(*cond)) or 0)
    rows = db.scalars(select(EmbedLead).where(*cond).order_by(EmbedLead.created_at.desc(), EmbedLead.id)
                      .limit(limit).offset(offset)).all()
    return [lead_json(r) for r in rows]


def _lead(db: Session, ctx: Ctx, lead_id: str) -> EmbedLead:
    try:
        lid = uuid.UUID(lead_id)
    except ValueError:
        raise not_found("Liidiä") from None
    l = db.scalar(select(EmbedLead).where(EmbedLead.id == lid, EmbedLead.organization_id == ctx.org_id)
                  .with_for_update().execution_options(populate_existing=True))
    if l is None:
        raise not_found("Liidiä")
    return l


@router.get("/leads/{lead_id}")
def get_lead(lead_id: str, ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    return lead_json(_lead(db, ctx, lead_id), detail=True)


class LeadStatusIn(In):
    status: Literal["new", "in_progress", "closed"]


@router.patch("/leads/{lead_id}")
def patch_lead(lead_id: str, body: LeadStatusIn, ctx: Ctx = Depends(require_manufacturer_editor),
               db: Session = Depends(get_db)):
    l = _lead(db, ctx, lead_id)
    before = l.status
    l.status, l.updated_at = body.status, datetime.now(timezone.utc)
    audit(db, ctx, "lead.status", "embed_lead", str(l.id), {"from": before, "to": l.status})
    db.commit()
    return lead_json(l)


@router.delete("/leads/{lead_id}")
def delete_lead(lead_id: str, ctx: Ctx = Depends(require_manufacturer_owner), db: Session = Depends(get_db)):
    """SEC-049: poistaa liidin henkilötiedot (anonymisointi: nimi, sähköposti, puhelin, viesti; rivi ja audit säilyvät).
    Vain valmistajan omistaja. Idempotentti."""
    from ..services import embed as esvc
    l = _lead(db, ctx, lead_id)
    if l.anonymized_at is None:
        esvc.anonymize_lead(db, l)
        audit(db, ctx, "lead.anonymize", "embed_lead", str(l.id), {})
    db.commit()
    return lead_json(l)

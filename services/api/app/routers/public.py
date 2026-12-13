"""Vaihe 5: julkiset (kirjautumattomat) rajapinnat – kielet, maaprofiilit, brändäys, upotettu suunnittelija, hakemisto.

Kaikki reitit ovat nopeusrajoitettuja per IP. Julkinen data on vain tarkoituksella julkiseksi merkitty (brändäys
`published`, hakemisto `listed`, upotus `enabled`); muuten 404. CORS: brändäys/hakemisto avoimesti (GET, ei tunnuksia),
upotusreitit organisaation sallituilla origin-osoitteilla (`PublicCORS`, app/main.py).
"""
from __future__ import annotations

import secrets
from typing import Annotated, Any, Literal, Optional

from fastapi import APIRouter, Body, Depends, Header, Query, Request, Response
from pydantic import Field, StrictBool, StringConstraints, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import intl_validation as iv
from ..db import get_db
from ..db.models import ManufacturerProfile, OrgBranding, OrgEmbedSettings, Organization
from ..errors import ApiError, not_found
from ..i18n import LANGS, resolve_language
from ..config import get_settings
from ..ratelimit import check_embed_api_rate, check_embed_session_rate, check_public_rate
from ..services import embed as esvc
from ..services import intl as isvc
from ..validation import In
from .auth import _client_ip

router = APIRouter(tags=["public"])
EMBED_HEADER = "X-Embed-Session"
SessionHeader = Header(None, alias=EMBED_HEADER)


def _public(request: Request) -> str:
    """Julkisen reitin yhteinen portti: IP-nopeusraja. Palauttaa IP:n."""
    ip = _client_ip(request)
    check_public_rate(ip)
    return ip


def _public_internal(request: Request) -> str:
    """SEC-045: Next-proxyn sisäinen frame-ancestors-haku. Kun `INTERNAL_API_TOKEN` on asetettu ja pyyntö kantaa sen
    otsakkeessa `X-Internal-Token` (vakioaikavertailu), julkinen IP-raja ohitetaan; muuten normaali raja. Ilman
    ympäristömuuttujaa reittiä ei ole. Reitti palauttaa vain julkista tietoa (sama kuin ilman tunnusta)."""
    ip = _client_ip(request)
    token = get_settings().INTERNAL_API_TOKEN
    given = request.headers.get("x-internal-token")
    if token and given and secrets.compare_digest(given.encode(), token.encode()):
        return ip
    check_public_rate(ip)
    return ip


def _embed_api(request: Request) -> str:
    """BUG-053: upotussession reitit (token vaaditaan) omalla IP-ämpärillään; eivät kuluta julkista sivulatausrajaa."""
    ip = _client_ip(request)
    check_embed_api_rate(ip)
    return ip


def _lang(request: Request, org_lang: Optional[str] = None) -> str:
    lang = resolve_language(explicit=request.query_params.get("lang"),
                            accept_language=request.headers.get("accept-language"), org_lang=org_lang)
    request.state.lang = lang
    return lang


def _cache(response: Response, seconds: int = 60, *, vary_lang: bool = False) -> None:
    response.headers["Cache-Control"] = f"public, max-age={seconds}"
    if vary_lang:     # BUG-048: sisältö riippuu Accept-Languagesta → jaettu välimuisti ei saa sekoittaa kieliä
        response.headers["Vary"] = "Accept-Language"


# ------------------------------------------------------------------ kielet ja maat

@router.get("/api/i18n")
def i18n_info(request: Request, response: Response, _ip: str = Depends(_public)):
    """Tuetut kielet, oletuskieli, fallback-järjestys ja käännöstila (draft_translation)."""
    _cache(response, 300)
    return isvc.languages_json()


@router.get("/api/countries")
def countries(request: Request, response: Response, _ip: str = Depends(_public)):
    """Maaprofiilit (valuutta, ALV-vakiokanta lähteineen ja statuksineen, formaatit). Ei rakennusmääräyksiä."""
    lang = _lang(request)
    _cache(response, 300, vary_lang=True)
    response.headers["Content-Language"] = lang
    return isvc.countries_json(lang)


@router.get("/api/countries/{code}")
def country(code: str, request: Request, response: Response, _ip: str = Depends(_public)):
    from logengine.countries import get_country
    if get_country(code) is None:
        raise not_found("Maaprofiilia")
    lang = _lang(request)
    _cache(response, 300, vary_lang=True)
    response.headers["Content-Language"] = lang
    return isvc.country_json(code.upper(), lang)


# ------------------------------------------------------------------ brändäys

def _branding_response(db: Session, org: Organization, br: OrgBranding, response: Response) -> dict[str, Any]:
    es = isvc.get_embed(db, org.id)
    _cache(response, 60)
    return isvc.branding_public_json(org, br, bool(es and es.enabled and org.kind == "manufacturer"))


@router.get("/api/branding")
def branding_lookup(request: Request, response: Response, domain: Optional[str] = Query(None, max_length=253),
                    slug: Optional[str] = Query(None, max_length=63), _ip: str = Depends(_public),
                    db: Session = Depends(get_db)):
    """Julkinen brändäys verkkotunnuksella (`?domain=`, vain vahvistettu verkkotunnus) tai tunnuksella (`?slug=`).
    Täsmälleen yksi parametreista. Julkaisematon tai tuntematon → 404 (ei eroa)."""
    if (domain is None) == (slug is None):
        raise ApiError(422, "VALIDATION_ERROR", "Anna täsmälleen yksi parametri: domain tai slug.")
    try:
        if domain is not None:
            org, br = isvc.published_by_domain(db, iv.check_domain(domain))
        else:
            s_ = slug.strip().lower()
            if not iv.SLUG_RE.match(s_):   # vain muoto: varattu tunnus (esim. bootstrap-org 'lappilog') voi olla jo asetettu
                raise ValueError(s_)
            org, br = isvc.published_by_slug(db, s_)
    except ValueError:
        raise not_found("Organisaatiota") from None
    return _branding_response(db, org, br, response)


@router.get("/api/public/orgs/{slug}/branding")
def org_branding(slug: str, response: Response, _ip: str = Depends(_public), db: Session = Depends(get_db)):
    try:
        slug = iv.check_slug(slug)
    except ValueError:
        raise not_found("Organisaatiota") from None
    org, br = isvc.published_by_slug(db, slug)
    return _branding_response(db, org, br, response)


@router.get("/api/public/orgs/{slug}/logo")
def org_logo(slug: str, _ip: str = Depends(_public), db: Session = Depends(get_db)):
    """Ladattu logo. Turvaotsakkeet: nosniff + sandbox-CSP (kuva ei voi suorittaa skriptiä), CORP cross-origin."""
    try:
        slug = iv.check_slug(slug)
    except ValueError:
        raise not_found("Logoa") from None
    org, br = isvc.published_by_slug(db, slug)
    if not br.logo_data or not br.logo_content_type:
        raise not_found("Logoa")
    return Response(content=bytes(br.logo_data), media_type=br.logo_content_type,
                    headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=3600",
                             "Content-Security-Policy": "default-src 'none'; sandbox",
                             "Cross-Origin-Resource-Policy": "cross-origin", "ETag": f'"{br.logo_sha256}"'})


@router.get("/api/public/orgs/{slug}/embed")
def org_embed(slug: str, response: Response, _ip: str = Depends(_public_internal), db: Session = Depends(get_db)):
    """Upotuksen julkinen konfiguraatio frontendille: `csp_frame_ancestors` asetetaan upotussivun Content-Security-Policy-
    otsakkeeseen (Next.js), `cors_allowed_origins` kertoo API:n sallitut origin-osoitteet. Pois käytöstä → frame-ancestors 'none'."""
    try:
        slug = iv.check_slug(slug)
    except ValueError:
        raise not_found("Organisaatiota") from None
    org = db.scalar(select(Organization).where(Organization.slug == slug))
    if org is None:
        raise not_found("Organisaatiota")
    es = isvc.get_embed(db, org.id)
    published = db.scalar(select(OrgBranding.published).where(OrgBranding.organization_id == org.id))
    if not published and not (es and es.enabled):
        raise not_found("Organisaatiota")
    _cache(response, 30)
    return isvc.embed_json(org, es)


# ------------------------------------------------------------------ hakemisto (markkinapaikka)

def _directory_json(org: Organization, mp: ManufacturerProfile, br: Optional[OrgBranding]) -> dict[str, Any]:
    """Julkinen valmistajaprofiili: ei sähköpostia, puhelinta, org-id:tä eikä sisäistä tietoa."""
    published = bool(br and br.published)
    return {"slug": org.slug, "name": (br.brand_name if br and br.brand_name else org.name),
            "country": org.country, "description": mp.description, "website": mp.website,
            "ships_to_countries": list(mp.ships_to_countries), "languages": list(mp.languages),
            "accepts_quote_requests": org.accepts_quote_requests,
            "logo_url": isvc.logo_path(org.slug, br) if published else None,
            "colors": ({"primary": br.primary_color, "secondary": br.secondary_color, "accent": br.accent_color}
                       if published else None)}


def _directory_base():
    return (select(Organization, ManufacturerProfile, OrgBranding)
            .join(ManufacturerProfile, ManufacturerProfile.organization_id == Organization.id)
            .outerjoin(OrgBranding, OrgBranding.organization_id == Organization.id))


def _directory_cond():
    return (Organization.kind == "manufacturer", ManufacturerProfile.listed.is_(True), Organization.slug.is_not(None))


@router.get("/api/public/manufacturers")
def public_manufacturers(request: Request, response: Response,
                         country: Optional[str] = Query(None, min_length=2, max_length=2, pattern="^[A-Za-z]{2}$",
                                                        description="Toimitusmaa (ships_to_countries)"),
                         language: Optional[Literal["fi", "sv", "en", "de"]] = Query(None),
                         q: Optional[str] = Query(None, min_length=1, max_length=100),
                         accepts_quote_requests: Optional[bool] = Query(None),
                         limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=10_000),
                         _ip: str = Depends(_public), db: Session = Depends(get_db)):
    """Julkinen valmistajahakemisto (vain `listed`). Suodatus toimitusmaan, kielen ja nimen mukaan; sivutus,
    `X-Total-Count`. Ei maksuja eikä provisioita."""
    from ..config import get_settings
    limit = min(limit, get_settings().PUBLIC_LIST_MAX_LIMIT)
    cond = list(_directory_cond())
    if country:
        cond.append(ManufacturerProfile.ships_to_countries.contains([country.upper()]))
    if language:
        cond.append(ManufacturerProfile.languages.contains([language]))
    if accepts_quote_requests is not None:
        cond.append(Organization.accepts_quote_requests.is_(accepts_quote_requests))
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        cond.append(or_(Organization.name.ilike(like, escape="\\"), OrgBranding.brand_name.ilike(like, escape="\\")))
    total = db.scalar(select(func.count()).select_from(Organization)
                      .join(ManufacturerProfile, ManufacturerProfile.organization_id == Organization.id)
                      .outerjoin(OrgBranding, OrgBranding.organization_id == Organization.id)
                      .where(*cond)) or 0
    rows = db.execute(_directory_base().where(*cond).order_by(func.coalesce(OrgBranding.brand_name, Organization.name), Organization.id)
                      .limit(limit).offset(offset)).all()
    response.headers["X-Total-Count"] = str(total)
    _cache(response, 60)
    return [_directory_json(o, m, b) for o, m, b in rows]


@router.get("/api/public/manufacturers/{slug}")
def public_manufacturer(slug: str, response: Response, _ip: str = Depends(_public), db: Session = Depends(get_db)):
    try:
        slug = iv.check_slug(slug)
    except ValueError:
        raise not_found("Valmistajaa") from None
    row = db.execute(_directory_base().where(*_directory_cond(), Organization.slug == slug)).first()
    if row is None:
        raise not_found("Valmistajaa")
    _cache(response, 60)
    return _directory_json(*row)


# ------------------------------------------------------------------ upotettu suunnittelija

def _embed_org(request: Request, db: Session, slug: str) -> tuple[Organization, OrgEmbedSettings]:
    """Upotusorganisaatio slugilla. Tuntematon → 404; pois käytöstä → 403 EMBED_DISABLED. Origin-otsake (jos annettu)
    on oltava sallittu (ORIGIN_NOT_ALLOWED); selaimet lähettävät sen aina ristiinpyynnöissä."""
    try:
        slug = iv.check_slug(slug)
    except ValueError:
        raise not_found("Organisaatiota") from None
    org = db.scalar(select(Organization).where(Organization.slug == slug))
    es = isvc.get_embed(db, org.id) if org is not None else None
    # SEC-044: tuntematon ja käyttöön ottamaton (julkaisematon/pois käytöstä) organisaatio ovat erottamattomia: sama 404
    # (myös viestin kieli, joten organisaation kieltä ei käytetä ennen tätä tarkistusta).
    if org is None or es is None or not es.enabled or org.kind != "manufacturer":
        _lang(request)
        raise not_found("Organisaatiota")
    _lang(request, org.language)
    origin = request.headers.get("origin")
    if origin is not None and origin not in es.allowed_origins:
        raise ApiError(403, "ORIGIN_NOT_ALLOWED", "Origin ei ole sallittu tälle upotukselle.")
    return org, es


def _session(request: Request, db: Session, org: Organization, token: Optional[str], *, lock: bool = False):
    sess = esvc.load_session(db, org, token, lock=lock)
    origin = request.headers.get("origin")
    if origin is not None and origin != sess.origin:
        raise ApiError(403, "ORIGIN_NOT_ALLOWED", "Origin ei vastaa session aloittanutta origin-osoitetta.")
    return sess


class SessionIn(In):
    language: Optional[Literal["fi", "sv", "en", "de"]] = None
    from_template: Optional[str] = Field(None, max_length=60, description="Pohjamallin id (list_templates)")


@router.post("/api/public/embed/{slug}/sessions", status_code=201)
def embed_create_session(slug: str, request: Request, body: SessionIn = Body(default_factory=SessionIn),
                         ip: str = Depends(_public), db: Session = Depends(get_db)):
    """Aloittaa anonyymin luonnossession. Origin-otsake vaaditaan ja sen on oltava sallittu. Token palautetaan vain
    tässä vastauksessa (kannassa vain tiiviste); käytä otsaketta `X-Embed-Session`."""
    org, _es = _embed_org(request, db, slug)
    origin = request.headers.get("origin")
    if origin is None:
        raise ApiError(403, "ORIGIN_NOT_ALLOWED", "Origin-otsake vaaditaan session aloitukseen.")
    check_embed_session_rate(ip)
    lang = resolve_language(explicit=body.language, accept_language=request.headers.get("accept-language"),
                            org_lang=org.language)
    sess, token, p = esvc.create_session(db, org, ip=ip, origin=origin, lang=lang, from_template=body.from_template)
    db.commit()
    return {"session_token": token, "header": EMBED_HEADER, "language": lang, **esvc.state(db, org, sess)}


@router.get("/api/public/embed/{slug}/session")
def embed_state(slug: str, request: Request, token: Optional[str] = SessionHeader, _ip: str = Depends(_embed_api),
                db: Session = Depends(get_db)):
    org, _es = _embed_org(request, db, slug)
    sess = _session(request, db, org, token)
    return esvc.state(db, org, sess)


@router.get("/api/public/embed/{slug}/session/tools")
def embed_tools(slug: str, request: Request, token: Optional[str] = SessionHeader, _ip: str = Depends(_embed_api),
                db: Session = Depends(get_db)):
    """Upotetussa suunnittelijassa sallitut työkalut (JSON Schema). Ei laskenta-, tarjous- eikä tuotantotyökaluja."""
    org, _es = _embed_org(request, db, slug)
    _session(request, db, org, token)
    return esvc.allowed_tools()


@router.post("/api/public/embed/{slug}/session/tools/{tool_name}")
def embed_call_tool(slug: str, tool_name: str, request: Request, args: Optional[dict[str, Any]] = Body(None),
                    token: Optional[str] = SessionHeader, _ip: str = Depends(_embed_api), db: Session = Depends(get_db)):
    org, _es = _embed_org(request, db, slug)
    sess = _session(request, db, org, token, lock=True)
    sid = sess.id
    try:
        res = esvc.run_tool(db, org, sess, tool_name, args)    # virhe → muutokset rollbackiin
    except ApiError as e:
        db.rollback()
        if e.status_code != 429:          # BUG-047: epäonnistunut kutsu kuluttaa silti session kutsukattoa
            esvc.count_failed_call(db, sid)
        raise
    except Exception:
        db.rollback()
        esvc.count_failed_call(db, sid)
        raise
    db.commit()
    return res


class LeadIn(In):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    email: str = Field(min_length=3, max_length=320)
    phone: Optional[str] = Field(None, max_length=50)
    message: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]] = None
    country: Optional[str] = Field(None, max_length=2)
    language: Optional[Literal["fi", "sv", "en", "de"]] = None
    consent: StrictBool = Field(False, description="Suostumus yhteystietojen käsittelyyn (pakollinen true)")

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return iv.check_email(v)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v):
        return iv.check_phone(v)

    @field_validator("country")
    @classmethod
    def _country(cls, v):
        return iv.check_country(v)


@router.post("/api/public/embed/{slug}/session/quote-request", status_code=201)
def embed_quote_request(slug: str, body: LeadIn, request: Request, token: Optional[str] = SessionHeader,
                        ip: str = Depends(_public), db: Session = Depends(get_db)):
    """Lähettää tarjouspyynnön liidinä valmistajalle: session luonnos (versio + spec_hash) + yhteystiedot. Ei hintoja
    eikä kustannuksia. Sessio lukitaan (yksi liidi / sessio). Valmistaja käsittelee liidin `GET /api/leads`."""
    org, _es = _embed_org(request, db, slug)
    if not body.consent:
        raise ApiError(422, "CONSENT_REQUIRED", "Suostumus yhteystietojen käsittelyyn vaaditaan.")
    if body.country is not None:
        isvc.require_country(body.country)
    sess = _session(request, db, org, token, lock=True)
    lead = esvc.submit_lead(db, org, sess, name=body.name, email=body.email, phone=body.phone, message=body.message,
                            country=body.country, language=body.language, ip=ip)
    db.commit()
    return {"status": "received", "reference": str(lead.id)[:8], "created_at": lead.created_at.isoformat()}


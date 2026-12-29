"""Kuluttajakonfiguraattori: julkiset reitit `/api/public/configurator/{slug}/…` ja organisaation asetukset
`/api/org/configurator`. Sopimus: docs/CONFIGURATOR.md. Palvelulogiikka: services/configurator.py.

Turvallisuus (samat rajat kuin upotuksessa): Origin-tarkistus (org:n lisäoriginit + CORS_ORIGINS), anonyymi sessio-token
(`cs_…`, kannassa vain SHA-256), IP-/origin-/org-kiintiöt, sessiokohtainen muutoskatto ja minuuttiraja, ei vapaita
työkalukutsuja (vain valinnat → neljä kiinteää työkalua), ei `confirm_*`-kenttiä (pyyntörungot kieltävät ylimääräiset
kentät), hinnat vain asiakastasolla (D-011).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Annotated, Any, Literal, Optional, Union

from fastapi import APIRouter, Body, Depends, Header, Query, Request, Response
from pydantic import Field, StrictFloat, StrictInt, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import intl_validation as iv
from ..auth import Ctx, require_manufacturer_editor, require_manufacturer_owner
from ..db import get_db
from ..db.models import OrgConfiguratorSettings, Organization
from ..errors import ApiError, not_found
from ..i18n import resolve_language
from ..ratelimit import check_embed_session_rate
from ..services import configurator as csvc
from ..services import embed as esvc
from ..services import intl as isvc
from ..services.audit import audit
from ..validation import In
from .public import LeadIn, _embed_api, _public, _cache, _lang

router = APIRouter(tags=["configurator"])
PUB = "/api/public/configurator"
SessionHeader = Header(None, alias=csvc.SESSION_HEADER)


# ------------------------------------------------------------------ pyyntömallit

class _ProductIn(In):
    product_ref: Optional[str] = Field(None, min_length=1, max_length=100)


class _RoofIn(In):
    material_ref: Optional[str] = Field(None, min_length=1, max_length=100)
    color_code: Optional[str] = Field(None, min_length=1, max_length=60)
    # kattorakenteen järjestelmä (schema 1.4); null = pohjamallin oletus. Vain järjestelmän valinta (ei parametreja).
    structure: Optional[Literal["trusses", "rafters", "purlins"]] = None


class _AddedWindowIn(In):
    wall_id: str = Field(min_length=2, max_length=8, pattern=r"^W[0-9]{1,3}$")
    bench_window: bool = False
    product_ref: Optional[str] = Field(None, min_length=1, max_length=100)


class _WindowsIn(In):
    """Ikkunat: tuote kaikille ikkunoille, lisätyt ikkunat (koko lista) ja poistetut pohjamallin ikkunat (koko lista)."""
    product_ref: Optional[str] = Field(None, min_length=1, max_length=100)
    added: Optional[list[_AddedWindowIn]] = Field(None, max_length=6)
    removed: Optional[list[Annotated[str, Field(min_length=2, max_length=6, pattern=r"^[A-Z]{1,2}[0-9]{1,3}$")]]] = \
        Field(None, max_length=20)


class _SaunaIn(In):
    bench_shape: Optional[Literal["straight", "l_shape", "u_shape", "stepped"]] = None
    bench_tiers: Optional[int] = Field(None, ge=1, le=3, strict=True)


class _SiteIn(In):
    """Rakennuspaikka alustavaan mitoitukseen. Lumikuorma maan arvojoukosta (`options.site.snow_loads`)."""
    snow_load: Optional[str] = Field(None, min_length=1, max_length=10)
    terrain: Optional[Literal["0", "I", "II", "III", "unknown"]] = None
class _FoundationIn(In):
    system: Optional[Literal["slab", "strip", "crawl_space", "piers", "screw_piles"]] = None
    height_mm: Optional[float] = Field(None, ge=100, le=1500)


class _FinishIn(In):
    exterior_ref: Optional[str] = Field(None, min_length=1, max_length=100)
    interior_ref: Optional[str] = Field(None, min_length=1, max_length=100)


Param = Union[StrictFloat, StrictInt, str]


class ConfigChangeIn(In):
    """Osittainen muutos: vain annetut kentät muuttuvat (`null` tyhjentää tuotevalinnan). `template_id` vaihtaa
    pohjamallin (mitat palaavat uuden mallin oletuksiin; yhteensopivat muut parametrit säilyvät)."""
    template_id: Optional[str] = Field(None, max_length=60)
    params: Optional[dict[str, Param]] = Field(None, max_length=30)
    windows: Optional[_WindowsIn] = None
    doors: Optional[_ProductIn] = None
    roof: Optional[_RoofIn] = None
    finish: Optional[_FinishIn] = None
    sauna: Optional[_SaunaIn] = None
    site: Optional[_SiteIn] = None
    foundation: Optional[_FoundationIn] = None
    delivery_level: Optional[Literal["log_package", "shell", "turnkey"]] = None
    # hirsinurkan tyyppi (D-007); sovelletaan set_corner_type-työkalulla
    corner_type: Optional[Literal["cross", "short", "miter", "dovetail", "city"]] = None

    @field_validator("params")
    @classmethod
    def _params(cls, v):
        if v is not None:
            for k, x in v.items():
                if not 1 <= len(k) <= 40 or (isinstance(x, str) and len(x) > 100):
                    raise ValueError("virheellinen parametri")
        return v

    def to_change(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        sent = self.model_fields_set
        for k in ("template_id", "delivery_level", "corner_type"):
            if k in sent:
                if getattr(self, k) is None:
                    raise ApiError(422, "CONFIG_INVALID", f"{k} ei voi olla null.", loc=k)
                out[k] = getattr(self, k)
        if "params" in sent:
            out["params"] = dict(self.params or {})
        for k in ("windows", "doors", "roof", "finish", "sauna", "site", "foundation"):
            sub = getattr(self, k)
            if k in sent:
                if sub is None:
                    raise ApiError(422, "CONFIG_INVALID", f"{k} ei voi olla null.", loc=k)
                out[k] = {f: getattr(sub, f) for f in sub.model_fields_set}
                if k == "windows" and out[k].get("added") is not None:
                    out[k]["added"] = [a.model_dump() for a in out[k]["added"]]
        return out


class SessionIn(In):
    language: Optional[Literal["fi", "sv", "en", "de"]] = None
    share_code: Optional[str] = Field(None, min_length=1, max_length=40)
    config: Optional[ConfigChangeIn] = Field(None, description="Alkuvalinnat oletuskonfiguraation päälle")


class ConfigLeadIn(LeadIn):
    desired_delivery_month: Optional[str] = Field(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
                                                  description="Toivottu toimituskuukausi YYYY-MM")
    site_municipality: Optional[str] = Field(None, min_length=1, max_length=120)

    @field_validator("desired_delivery_month")
    @classmethod
    def _month(cls, v):
        if v is None:
            return v
        today = date.today()
        y, m = int(v[:4]), int(v[5:])
        if (y, m) < (today.year, today.month) or y > today.year + 5:
            raise ValueError("toimituskuukausi ei voi olla menneisyydessä eikä yli viiden vuoden päässä")
        return v

    @field_validator("site_municipality")
    @classmethod
    def _site(cls, v):
        return None if v is None else (v.strip() or None)


# ------------------------------------------------------------------ apurit

def _cfg_org(request: Request, db: Session, slug: str, *, check_origin: bool = True
             ) -> tuple[Organization, OrgConfiguratorSettings]:
    """Organisaatio slugilla. Tuntematon ja käyttöön ottamaton ovat erottamattomia (404). Origin (jos annettu) on
    oltava sallittu (ORIGIN_NOT_ALLOWED)."""
    slug = slug.strip().lower()
    if not iv.SLUG_RE.match(slug):          # vain muototarkistus: varatut sanat (esim. bootstrap-organisaation tunnus) löytyvät
        _lang(request)
        raise not_found("Organisaatiota")
    org = db.scalar(select(Organization).where(Organization.slug == slug))
    st = csvc.get_settings_row(db, org.id) if org is not None else None
    if org is None or st is None or not st.enabled or org.kind != "manufacturer":
        _lang(request)
        raise not_found("Organisaatiota")
    _lang(request, org.language)
    origin = request.headers.get("origin")
    if check_origin and origin is not None and origin not in csvc.origins_for_slug(db, slug):
        raise ApiError(403, "ORIGIN_NOT_ALLOWED", "Origin ei ole sallittu tälle konfiguraattorille.")
    return org, st


def _session(request: Request, db: Session, org: Organization, token: Optional[str], *, lock: bool = False):
    sess = csvc.load_session(db, org, token, lock=lock)
    origin = request.headers.get("origin")
    if origin is not None and origin != sess.origin:
        raise ApiError(403, "ORIGIN_NOT_ALLOWED", "Origin ei vastaa session aloittanutta origin-osoitetta.")
    return sess


def _guarded(db: Session, sess_id, fn):
    """Kuten upotuksessa: virhe → rollback; epäonnistunut muutos kuluttaa silti session kutsukattoa (paitsi 429)."""
    try:
        return fn()
    except ApiError as e:
        db.rollback()
        if e.status_code != 429:
            esvc.count_failed_call(db, sess_id)
        raise
    except Exception:
        db.rollback()
        esvc.count_failed_call(db, sess_id)
        raise


# ------------------------------------------------------------------ julkiset reitit

@router.get(PUB)
def configurator_default(request: Request, response: Response, _ip: str = Depends(_public), db: Session = Depends(get_db)):
    """Pääsivun (/rakenna) valmistaja: `CONFIGURATOR_DEFAULT_SLUG`; ei-tuotannossa myös bootstrap-organisaatio."""
    slug = csvc.default_slug(db)
    if slug is None:
        raise not_found("Konfiguraattoria")
    _cache(response, 60)
    return {"default_slug": slug}


@router.get(PUB + "/{slug}/options")
def configurator_options(slug: str, request: Request, response: Response, _ip: str = Depends(_public),
                         db: Session = Depends(get_db)):
    """Vaiheittaiset valinnat ja rajat. Ei hinnoittelutietoja paitsi pohjamallien lähtöhinnat (`price_from`, vain kun
    `configurator_show_prices`). Vaihtoehtojen hintavaikutus: `GET …/session/deltas`."""
    org, st = _cfg_org(request, db, slug)
    out = csvc.options_json(db, org, st)
    _cache(response, 60)
    return out


@router.post(PUB + "/{slug}/sessions", status_code=201)
def configurator_create_session(slug: str, request: Request, body: SessionIn = Body(default_factory=SessionIn),
                                ip: str = Depends(_public), db: Session = Depends(get_db)):
    """Aloittaa anonyymin konfiguraattorisession (Origin vaaditaan). Token palautetaan vain tässä vastauksessa; käytä
    otsaketta `X-Configurator-Session`. `share_code` avaa jaetun konfiguraation uudelleen; `config` asettaa alkuvalinnat."""
    org, st = _cfg_org(request, db, slug)
    origin = request.headers.get("origin")
    if origin is None:
        raise ApiError(403, "ORIGIN_NOT_ALLOWED", "Origin-otsake vaaditaan session aloitukseen.")
    check_embed_session_rate(ip)
    lang = resolve_language(explicit=body.language, accept_language=request.headers.get("accept-language"),
                            org_lang=org.language)
    if body.share_code is not None:
        if body.config is not None:
            raise ApiError(422, "VALIDATION_ERROR", "Anna joko share_code tai config.")
        cfg = csvc.validate_stored_config(csvc.load_share(db, org, body.share_code).config)
        ch = {}
    else:
        ch = body.config.to_change() if body.config is not None else {}
        cfg = csvc.default_config(ch.pop("template_id", csvc.DEFAULT_TEMPLATE))   # alkumallin oletukset, ei vierasmajan
        cfg = csvc.apply_change(cfg, ch) if ch else cfg
        csvc.check_site(org, cfg)
    sess, token = csvc.create_session(db, org, ip=ip, origin=origin, lang=lang, cfg=cfg)
    out = csvc.state(db, org, sess, show_prices=st.configurator_show_prices)
    db.commit()
    return {"session_token": token, "header": csvc.SESSION_HEADER, "language": lang, **out}


@router.get(PUB + "/{slug}/session")
def configurator_state(slug: str, request: Request, token: Optional[str] = SessionHeader,
                       _ip: str = Depends(_embed_api), db: Session = Depends(get_db)):
    org, st = _cfg_org(request, db, slug)
    sess = _session(request, db, org, token)
    return csvc.state(db, org, sess, show_prices=st.configurator_show_prices)


@router.patch(PUB + "/{slug}/session/config")
def configurator_change(slug: str, body: ConfigChangeIn, request: Request, token: Optional[str] = SessionHeader,
                        _ip: str = Depends(_embed_api), db: Session = Depends(get_db)):
    """Muuttaa valintoja (osittainen päivitys, idempotentti: sama muutos kahdesti = sama tila). Vastaus = koko tila
    (malli + hinta), joten käyttöliittymä päivittyy yhdellä kutsulla."""
    org, st = _cfg_org(request, db, slug)
    sess = _session(request, db, org, token, lock=True)
    sid = sess.id

    def run():
        csvc.change(db, org, sess, body.to_change())
        out = csvc.state(db, org, sess, show_prices=st.configurator_show_prices)
        db.commit()
        return out
    return _guarded(db, sid, run)


def _undo_redo(kind: str, slug: str, request: Request, token, db: Session, st_unused=None):
    org, st = _cfg_org(request, db, slug)
    sess = _session(request, db, org, token, lock=True)
    sid = sess.id

    def run():
        csvc.undo_redo(db, org, sess, kind)
        out = csvc.state(db, org, sess, show_prices=st.configurator_show_prices)
        db.commit()
        return out
    return _guarded(db, sid, run)


@router.post(PUB + "/{slug}/session/undo")
def configurator_undo(slug: str, request: Request, token: Optional[str] = SessionHeader,
                      _ip: str = Depends(_embed_api), db: Session = Depends(get_db)):
    return _undo_redo("undo", slug, request, token, db)


@router.post(PUB + "/{slug}/session/redo")
def configurator_redo(slug: str, request: Request, token: Optional[str] = SessionHeader,
                      _ip: str = Depends(_embed_api), db: Session = Depends(get_db)):
    return _undo_redo("redo", slug, request, token, db)


@router.get(PUB + "/{slug}/session/price")
def configurator_price(slug: str, request: Request, token: Optional[str] = SessionHeader,
                       _ip: str = Depends(_embed_api), db: Session = Depends(get_db)):
    """Nykyisen konfiguraation hinta-arvio (asiakastaso). Muutosvastaukset sisältävät saman `price`-kentän."""
    org, st = _cfg_org(request, db, slug)
    sess = _session(request, db, org, token)
    return {"price": csvc.current_price(db, org, sess, show_prices=st.configurator_show_prices),
            "config_hash": csvc.config_hash(sess.config)}


@router.get(PUB + "/{slug}/session/deltas")
def configurator_deltas(slug: str, request: Request,
                        step: Literal["template", "foundation", "profile", "roof", "sauna", "windows_doors", "surface_treatment", "extras",
                                      "delivery"] = Query(...),
                        token: Optional[str] = SessionHeader, _ip: str = Depends(_embed_api),
                        db: Session = Depends(get_db)):
    """Vaiheen vaihtoehtojen hintavaikutus nykyiseen valintaan nähden (Teslan tapaan "+1 240 €"). Kuluttaa session
    minuuttirajaa (ei elinikäistä muutoskattoa). `configurator_show_prices = false` → ei hintoja (`show_prices: false`)."""
    org, st = _cfg_org(request, db, slug)
    sess = _session(request, db, org, token)
    if not st.configurator_show_prices:
        return {"step": step, "show_prices": False, "items": []}
    from ..ratelimit import check_embed_tool_rate
    check_embed_tool_rate(str(sess.id))
    out = csvc.deltas_for(db, org, sess.config, step, sess.language)
    return {"show_prices": True, **out}


@router.post(PUB + "/{slug}/session/share", status_code=201)
def configurator_share(slug: str, request: Request, token: Optional[str] = SessionHeader,
                       ip: str = Depends(_embed_api), db: Session = Depends(get_db)):
    """Tallentaa nykyisen konfiguraation jaettavaksi linkiksi. Koodi palautetaan vain tässä vastauksessa (kannassa vain
    tiiviste). Avaus: `POST …/sessions` + `share_code` tai `GET …/shares/{code}`."""
    org, st = _cfg_org(request, db, slug)
    sess = _session(request, db, org, token, lock=True)
    code, row = csvc.create_share(db, org, sess, ip)
    db.commit()
    return {"code": code, "path": f"/rakenna?c={code}", "expires_at": row.expires_at.isoformat()}


@router.get(PUB + "/{slug}/shares/{code}")
def configurator_get_share(slug: str, code: str, request: Request, _ip: str = Depends(_public),
                           db: Session = Depends(get_db)):
    """Jaetun konfiguraation sisältö ja hinta-arvio (esikatselu ilman sessiota)."""
    org, st = _cfg_org(request, db, slug)
    row = csvc.load_share(db, org, code)
    cfg = csvc.validate_stored_config(row.config)
    spec, _calls = csvc.build_canon_spec(cfg)
    return {"config": cfg, "expires_at": row.expires_at.isoformat(), "created_at": row.created_at.isoformat(),
            "price": csvc.price_json(db, org, cfg, spec, show_prices=st.configurator_show_prices,
                                     lang=request.state.lang)}


@router.post(PUB + "/{slug}/session/quote-request", status_code=201)
def configurator_quote_request(slug: str, body: ConfigLeadIn, request: Request, token: Optional[str] = SessionHeader,
                               ip: str = Depends(_public), db: Session = Depends(get_db)):
    """Tarjouspyyntö valmistajalle (liidi): valinnat + hinta-arvio (asiakkaan näkemä) + yhteystiedot. Ei tilausta eikä
    maksua. Suostumus pakollinen. Sessio lukitaan (yksi pyyntö / sessio)."""
    org, st = _cfg_org(request, db, slug)
    if not body.consent:
        raise ApiError(422, "CONSENT_REQUIRED", "Suostumus yhteystietojen käsittelyyn vaaditaan.")
    if body.country is not None:
        isvc.require_country(body.country)
    sess = _session(request, db, org, token, lock=True)
    lead = esvc.submit_lead(db, org, sess, name=body.name, email=body.email, phone=body.phone, message=body.message,
                            country=body.country, language=body.language, ip=ip)
    price = csvc.current_price(db, org, sess, show_prices=True)
    lead.source = "configurator"
    lead.desired_delivery_month = body.desired_delivery_month
    lead.site_municipality = body.site_municipality
    lead.configuration = csvc.config_summary(sess.config)
    lead.price_estimate = csvc.price_snapshot(price)
    db.commit()
    return {"status": "received", "reference": str(lead.id)[:8], "created_at": lead.created_at.isoformat()}


# ------------------------------------------------------------------ organisaation asetukset

class ConfiguratorSettingsIn(In):
    enabled: Optional[bool] = None
    configurator_show_prices: Optional[bool] = None
    allowed_origins: Optional[list[str]] = Field(None, max_length=iv.MAX_ORIGINS)

    @field_validator("allowed_origins")
    @classmethod
    def _origins(cls, v):
        return None if v is None else iv.check_origins(v)


@router.get("/api/org/configurator")
def get_configurator_settings(ctx: Ctx = Depends(require_manufacturer_editor), db: Session = Depends(get_db)):
    org = db.get(Organization, ctx.org_id)
    return csvc.settings_json(org, csvc.get_settings_row(db, org.id))


@router.patch("/api/org/configurator")
def patch_configurator_settings(body: ConfiguratorSettingsIn, ctx: Ctx = Depends(require_manufacturer_owner),
                                db: Session = Depends(get_db)):
    """Konfiguraattorin käyttöönotto ja hintojen näyttö (`configurator_show_prices`, oletus true). Vain omistaja.
    Käyttöönotto vaatii organisaation tunnuksen (slug)."""
    org = db.get(Organization, ctx.org_id)
    st = csvc.get_settings_row(db, org.id)
    if st is None:
        st = OrgConfiguratorSettings(organization_id=org.id, enabled=False, configurator_show_prices=True,
                                     allowed_origins=[])
        db.add(st)
    for k in ("enabled", "configurator_show_prices", "allowed_origins"):
        if k in body.model_fields_set:
            v = getattr(body, k)
            if v is None:
                raise ApiError(422, "VALIDATION_ERROR", f"{k} ei voi olla null.")
            setattr(st, k, v)
    if st.enabled and not org.slug:
        raise ApiError(422, "VALIDATION_ERROR", "Konfiguraattori vaatii organisaation tunnuksen (slug).")
    st.updated_at = datetime.now(timezone.utc)
    audit(db, ctx, "org.configurator", "organization", str(org.id),
          {"enabled": st.enabled, "show_prices": st.configurator_show_prices, "origins": len(st.allowed_origins)})
    db.commit()
    return csvc.settings_json(org, st)

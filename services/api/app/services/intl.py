"""Vaihe 5: kieli- ja maa-asetukset, brändäys, upotusasetukset ja valmistajaprofiili (docs/PHASE5.md)."""
from __future__ import annotations

import hashlib
import uuid
from typing import Any, Optional

from logengine.countries import CURRENCIES, get_country, load_country_profiles, profiles_meta
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import ManufacturerProfile, OrgBranding, OrgEmbedSettings, Organization
from ..errors import ApiError, not_found
from ..i18n import LANGS, translation_status


# ------------------------------------------------------------------ maat ja kielet

def require_country(code: Optional[str]) -> Optional[str]:
    """Maakoodi, jolle on maaprofiili; muuten 422 COUNTRY_NOT_SUPPORTED."""
    if code is None:
        return None
    if get_country(code) is None:
        raise ApiError(422, "COUNTRY_NOT_SUPPORTED", f"Maalle {code} ei ole maaprofiilia.",
                       supported=sorted(load_country_profiles()))
    return code.upper()


def country_json(code: str, lang: str = "fi") -> dict[str, Any]:
    """Julkinen maaprofiili. Nimi pyydetyllä kielellä (puuttuva → en → fi). Ei sisällä rakennusmääräyksiä:
    lumi-/tuulikuorma ja määräykset ovat null + status missing + huomautus (CLAUDE.md §8, §14)."""
    p = load_country_profiles()[code]
    name = p["name"].get(lang) or p["name"].get("en") or p["name"]["fi"]
    return {**{k: v for k, v in p.items() if k != "name"}, "name": name, "names": p["name"]}


def countries_json(lang: str = "fi") -> dict[str, Any]:
    m = profiles_meta()
    return {"countries": [country_json(c, lang) for c in sorted(load_country_profiles())],
            "meta": {k: m.get(k) for k in ("schema_version", "status_values", "checked_on", "check_note",
                                            "formats_note")},
            "currencies": list(CURRENCIES), "internal_currency": "EUR"}


def languages_json() -> dict[str, Any]:
    names = {"fi": "Suomi", "sv": "Svenska", "en": "English", "de": "Deutsch"}
    st = translation_status()
    return {"default": "fi", "fallback_order": ["requested", "en", "fi"],
            "languages": [{"code": c, "name": names[c], "translation_status": st.get(c, "draft_translation")}
                          for c in LANGS],
            "note": "en, sv ja de ovat luonnoskäännöksiä (draft_translation); ammattikäännös tarvitaan."}


def default_display_currency(org: Organization) -> str:
    return org.display_currency or (get_country(org.country) or {}).get("currency", "EUR")


def org_locale_json(org: Organization) -> dict[str, Any]:
    c = get_country(org.country)
    return {"language": org.language, "country": org.country, "display_currency": org.display_currency,
            "effective_display_currency": default_display_currency(org),
            "country_profile_available": c is not None}


# ------------------------------------------------------------------ brändäys

def get_branding(db: Session, org_id: uuid.UUID) -> Optional[OrgBranding]:
    return db.get(OrgBranding, org_id)


def logo_path(slug: str, br: OrgBranding) -> Optional[str]:
    if br.logo_data and br.logo_sha256:
        return f"/api/public/orgs/{slug}/logo?v={br.logo_sha256[:12]}"
    return br.logo_url or None


def branding_admin_json(org: Organization, br: Optional[OrgBranding]) -> dict[str, Any]:
    """Omistajan/suunnittelijan näkymä (sisältää sähköpostiallekirjoituksen ja julkaisutilan)."""
    return {"slug": org.slug, "custom_domain": org.custom_domain, "custom_domain_verified": org.custom_domain_verified,
            "brand_name": br.brand_name if br else None, "logo_url": br.logo_url if br else None,
            "logo_uploaded": bool(br and br.logo_data), "logo_content_type": br.logo_content_type if br else None,
            "logo_path": logo_path(org.slug, br) if br and org.slug else None,
            "primary_color": br.primary_color if br else None, "secondary_color": br.secondary_color if br else None,
            "accent_color": br.accent_color if br else None,
            "email_signature": br.email_signature if br else None, "published": bool(br and br.published)}


def branding_public_json(org: Organization, br: OrgBranding, embed_enabled: bool) -> dict[str, Any]:
    """JULKINEN brändäys: vain tarkoituksella julkiset kentät. Ei organisaation id:tä, ei allekirjoitusta, ei
    verkkotunnuksen vahvistustilaa, ei jäsen- tai yhteystietoja."""
    return {"slug": org.slug, "name": br.brand_name or org.name, "logo_url": logo_path(org.slug, br),
            "colors": {"primary": br.primary_color, "secondary": br.secondary_color, "accent": br.accent_color},
            "language": org.language, "country": org.country, "embed_enabled": embed_enabled}


def published_by_slug(db: Session, slug: str) -> tuple[Organization, OrgBranding]:
    row = db.execute(select(Organization, OrgBranding).join(OrgBranding, OrgBranding.organization_id == Organization.id)
                     .where(Organization.slug == slug.lower(), OrgBranding.published.is_(True))).first()
    if row is None:
        raise not_found("Organisaatiota")
    return row[0], row[1]


def published_by_domain(db: Session, domain: str) -> tuple[Organization, OrgBranding]:
    """Haku verkkotunnuksella vain vahvistetulle verkkotunnukselle (`custom_domain_verified`; asettaa operaattori,
    ei API). Näin kukaan ei voi väittää vierasta verkkotunnusta omakseen julkisessa haussa."""
    row = db.execute(select(Organization, OrgBranding).join(OrgBranding, OrgBranding.organization_id == Organization.id)
                     .where(Organization.custom_domain == domain.lower(), Organization.custom_domain_verified.is_(True),
                            OrgBranding.published.is_(True))).first()
    if row is None:
        raise not_found("Organisaatiota")
    return row[0], row[1]


# ------------------------------------------------------------------ upotus

def get_embed(db: Session, org_id: uuid.UUID) -> Optional[OrgEmbedSettings]:
    return db.get(OrgEmbedSettings, org_id)


def frame_ancestors(es: Optional[OrgEmbedSettings]) -> str:
    """CSP frame-ancestors -direktiivi. Pois käytöstä / ei origin-osoitteita → 'none' (ei upotusta)."""
    if es is None or not es.enabled or not es.allowed_origins:
        return "frame-ancestors 'none'"
    return "frame-ancestors 'self' " + " ".join(es.allowed_origins)


def embed_json(org: Organization, es: Optional[OrgEmbedSettings]) -> dict[str, Any]:
    enabled = bool(es and es.enabled and org.kind == "manufacturer")
    return {"slug": org.slug, "enabled": enabled, "allowed_origins": list(es.allowed_origins) if es else [],
            "csp_frame_ancestors": frame_ancestors(es if enabled else None),
            "cors_allowed_origins": list(es.allowed_origins) if enabled else []}


def embed_origins_for_slug(db: Session, slug: str) -> list[str]:
    """CORS-allowlist: käytössä olevan upotuksen sallitut origin-osoitteet (tyhjä, jos pois käytöstä / ei löydy)."""
    row = db.execute(select(OrgEmbedSettings.enabled, OrgEmbedSettings.allowed_origins, Organization.kind)
                     .join(Organization, Organization.id == OrgEmbedSettings.organization_id)
                     .where(Organization.slug == slug.lower())).first()
    if row is None or not row[0] or row[2] != "manufacturer":
        return []
    return list(row[1] or [])


# ------------------------------------------------------------------ valmistajaprofiili (markkinapaikka)

def manufacturer_profile_admin_json(org: Organization, mp: Optional[ManufacturerProfile]) -> dict[str, Any]:
    return {"listed": bool(mp and mp.listed), "description": mp.description if mp else None,
            "website": mp.website if mp else None,
            "ships_to_countries": list(mp.ships_to_countries) if mp else [],
            "languages": list(mp.languages) if mp else [],
            "accepts_quote_requests": org.accepts_quote_requests, "country": org.country, "slug": org.slug}


def etag_of(*parts: Any) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16]

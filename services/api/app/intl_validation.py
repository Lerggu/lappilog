"""Vaihe 5: syötevalidaattorit (brändäys, verkkotunnus, origin-osoitteet, logo, yhteystiedot).

Kaikki validointi palvelimella; virheet ovat ValueError (Pydantic → 422 VALIDATION_ERROR).
"""
from __future__ import annotations

import base64
import binascii
import ipaddress
import re
import unicodedata
from typing import Optional
from urllib.parse import urlsplit

from .config import get_settings

COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
LABEL_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
EMAIL_RE = re.compile(r"^[^\s@<>\"'(),;:\\]{1,64}@[A-Za-z0-9.-]{1,255}\.[A-Za-z]{2,24}$")
PHONE_RE = re.compile(r"^[0-9+()\-./ ]{5,30}$")
TAG_RE = re.compile(r"<\s*[A-Za-z/!?]")
ANGLE_EMAIL_RE = re.compile(r"<[^<>\s@]+@[^<>\s@]+>")
MAX_ORIGINS = 20
LOCAL_HOSTS = ("localhost", "127.0.0.1")


# SEC-043: varatut tunnukset (järjestelmä-, reitti- ja infrastruktuurisanat sekä yleisiä kalasteluun sopivia nimiä).
RESERVED_SLUGS = frozenset({
    "api", "admin", "administrator", "www", "embed", "login", "logout", "signin", "signup", "register", "app", "apps",
    "static", "assets", "public", "private", "auth", "oauth", "sso", "account", "accounts", "settings", "support", "help",
    "status", "docs", "blog", "mail", "email", "smtp", "ftp", "cdn", "dev", "staging", "stage", "test", "prod",
    "production", "demo", "root", "system", "internal", "null", "undefined", "localhost", "marketplace", "manufacturers",
    "portal", "dashboard", "billing", "pay", "payment", "payments", "security", "abuse", "postmaster", "webmaster",
    "lappilog", "ailogdesigner", "vaara", "vaaran-palkki", "branding", "leads", "projects", "orgs", "org", "new", "edit",
    "health", "healthz", "metrics", "openapi", "swagger", "_next", "favicon", "robots", "sitemap",
})


def check_brand_name(v: Optional[str]) -> Optional[str]:
    """SEC-048: näyttönimi ilman Unicode-ohjaus-, muotoilu- (bidi, nollaleveys) tai erotinmerkkejä (Cc, Cf, Cs, Co, Cn, Zl, Zp)."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("brändin nimi on teksti")
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp") for c in v):
        raise ValueError("brändin nimi ei saa sisältää ohjaus- tai näkymättömiä muotoilumerkkejä")
    return v


def check_hex_color(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    if not isinstance(v, str) or not HEX_RE.match(v):
        raise ValueError("väri on annettava muodossa #RRGGBB")
    return v.lower()


def check_slug(v: Optional[str]) -> Optional[str]:
    if v is None:
        return None
    v = v.strip().lower() if isinstance(v, str) else v
    if not isinstance(v, str) or not SLUG_RE.match(v):
        raise ValueError("tunnus (slug) saa sisältää a-z, 0-9 ja viivan (3–63 merkkiä, ei viivaa alussa/lopussa)")
    if v in RESERVED_SLUGS:
        raise ValueError("tunnus on varattu järjestelmän käyttöön")
    return v


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
        return True
    except ValueError:
        return False


def check_domain(v: Optional[str]) -> Optional[str]:
    """Oma verkkotunnus: pelkkä isäntänimi (ei skeemaa, polkua, porttia, IP-osoitetta eikä localhostia)."""
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError("verkkotunnus on teksti")
    d = v.strip().lower().rstrip(".")
    if not d or len(d) > 253 or "/" in d or ":" in d or "@" in d or " " in d:
        raise ValueError("anna pelkkä verkkotunnus (esim. suunnittele.example.fi), ei skeemaa, polkua tai porttia")
    labels = d.split(".")
    if len(labels) < 2 or _is_ip(d) or not all(LABEL_RE.match(x) for x in labels):
        raise ValueError("virheellinen verkkotunnus")
    if not re.match(r"^[a-z]{2,24}$", labels[-1]) or labels[-1] in ("local", "internal", "localhost", "test", "invalid"):
        raise ValueError("verkkotunnuksen pääte ei kelpaa")
    return d


def check_https_url(v: Optional[str], *, what: str = "osoite") -> Optional[str]:
    """Ulkoinen https-osoite (logo, verkkosivu): ei tunnuksia, ei IP-osoitetta eikä localhostia."""
    if v is None:
        return None
    if not isinstance(v, str) or len(v) > 500:
        raise ValueError(f"{what} on teksti (enintään 500 merkkiä)")
    u = urlsplit(v.strip())
    host = (u.hostname or "").lower()
    if u.scheme != "https" or not host or u.username or u.password or any(c in v for c in " \t\r\n<>\"'\\"):
        raise ValueError(f"{what} on annettava https-osoitteena ilman tunnuksia")
    if _is_ip(host) or host in LOCAL_HOSTS or "." not in host:
        raise ValueError(f"{what}: IP-osoite ja paikalliset isäntänimet eivät kelpaa")
    return v.strip()


def check_origin(v: str) -> str:
    """Sallittu origin: `https://host[:port]` (http vain localhost/127.0.0.1 ei-tuotannossa). Ei polkua, jokerimerkkejä
    eikä tunnuksia. Palauttaa normalisoidun (pienaakkoset, ei loppukauttaviivaa)."""
    if not isinstance(v, str) or len(v) > 300 or any(c in v for c in " \t\r\n*<>\"'\\"):
        raise ValueError("origin-osoitteessa ei saa olla jokerimerkkejä tai erikoismerkkejä")
    u = urlsplit(v.strip())
    host = (u.hostname or "").lower()
    if u.path not in ("", "/") or u.query or u.fragment or u.username or u.password or not host:
        raise ValueError("origin on muotoa https://isäntä[:portti] (ei polkua)")
    try:
        port = u.port
    except ValueError:
        raise ValueError("origin: virheellinen portti") from None
    local = host in LOCAL_HOSTS and get_settings().APP_ENV != "production"
    if u.scheme == "https":
        if _is_ip(host) or ("." not in host and not local):
            raise ValueError("origin: käytä verkkotunnusta (IP-osoitteet ja yksiosaiset nimet eivät kelpaa)")
    elif u.scheme == "http":
        if not local:
            raise ValueError("origin: http sallitaan vain localhostille ei-tuotantoympäristössä")
    else:
        raise ValueError("origin: skeema on https")
    if not local and not all(LABEL_RE.match(x) for x in host.split(".")):
        raise ValueError("origin: virheellinen isäntänimi")
    if (u.scheme, port) in (("https", 443), ("http", 80)):      # BUG-054: selain ei lähetä oletusporttia Originissa
        port = None
    return f"{u.scheme}://{host}" + (f":{port}" if port else "")


def check_origins(v: list[str]) -> list[str]:
    if len(v) > MAX_ORIGINS:
        raise ValueError(f"enintään {MAX_ORIGINS} sallittua origin-osoitetta")
    out: list[str] = []
    for o in v:
        n = check_origin(o)
        if n not in out:
            out.append(n)
    return out


def check_country(v: Optional[str]) -> Optional[str]:
    """ISO 3166-1 alpha-2, isoilla kirjaimilla; tuetun maaprofiilin olemassaolo tarkistetaan erikseen (services.intl)."""
    if v is None:
        return None
    v = v.strip().upper() if isinstance(v, str) else v
    if not isinstance(v, str) or not COUNTRY_RE.match(v):
        raise ValueError("maakoodi on kaksikirjaiminen (esim. FI)")
    return v


def check_email(v: str) -> str:
    v = v.strip()
    if len(v) > 320 or not EMAIL_RE.match(v) or ".." in v:
        raise ValueError("virheellinen sähköpostiosoite")
    return v.lower()


def check_phone(v: Optional[str]) -> Optional[str]:
    if v is None or v == "":
        return None
    v = v.strip()
    if not PHONE_RE.match(v):
        raise ValueError("virheellinen puhelinnumero")
    return v


def check_signature(v: Optional[str]) -> Optional[str]:
    """Sähköpostiallekirjoitus: pelkkää tekstiä (≤ 1000 merkkiä, ei HTML-tageja). Näytettävä aina tekstinä."""
    if v is None:
        return None
    if len(v) > 1000:
        raise ValueError("allekirjoitus on enintään 1000 merkkiä")
    if TAG_RE.search(ANGLE_EMAIL_RE.sub("", v)):
        raise ValueError("allekirjoitus on pelkkää tekstiä (HTML-tagit eivät kelpaa)")
    return v


# ------------------------------------------------------------------ logo

LOGO_TYPES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}


def sniff_logo(data: bytes) -> Optional[str]:
    if data.startswith(LOGO_TYPES["image/png"]):
        return "image/png"
    if data.startswith(LOGO_TYPES["image/jpeg"]):
        return "image/jpeg"
    if len(data) > 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def decode_logo(content_type: str, data_base64: str) -> tuple[bytes, str]:
    """Ladattu logo: base64, enintään LOGO_MAX_BYTES (purettuna), tyyppi png/jpeg/webp ja sisältö vastaa ilmoitettua
    tyyppiä (magic bytes). SVG hylätään (skriptit). Palauttaa (data, content_type)."""
    mx = get_settings().LOGO_MAX_BYTES
    if content_type not in ("image/png", "image/jpeg", "image/webp"):
        raise ValueError("logon tyyppi on image/png, image/jpeg tai image/webp (SVG ei sallita)")
    if len(data_base64) > (mx * 4) // 3 + 8:
        raise ValueError(f"logo on liian suuri (enintään {mx} tavua)")
    try:
        data = base64.b64decode(data_base64, validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("logon data ei ole kelvollista base64:ää") from None
    if not data or len(data) > mx:
        raise ValueError(f"logo on tyhjä tai liian suuri (enintään {mx} tavua)")
    if sniff_logo(data) != content_type:
        raise ValueError("logon sisältö ei vastaa ilmoitettua tyyppiä")
    return data, content_type

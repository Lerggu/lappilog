"""Maaprofiilit (vaihe 5): valuutta, ALV-kanta, luku-/päivämäärämuodot ja kansalliset huomautukset.

Data: `manufacturers/countries/country_profiles.json`. Profiilit ovat konfiguroitavia oletuksia, eivät
rakennusmääräyksiä: lumikuorma-, tuulikuorma- ja määräystiedot ovat `null` + status `missing` kunnes lähde on
vahvistettu (CLAUDE.md §8, §14). Moottori ei väitä määräystenmukaisuutta missään maassa.
"""
from __future__ import annotations

import json
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from .library import DEFAULT_DIR

PROFILES_PATH = DEFAULT_DIR / "countries" / "country_profiles.json"
DEFAULT_COUNTRY = "FI"
# Sisäinen laskentavaluutta: hinnat ja tarjoussummat lasketaan aina EUR-senteissä (docs/PHASE5.md).
INTERNAL_CURRENCY = "EUR"
CURRENCIES = ("EUR", "SEK", "NOK")


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_country_profiles(path: Optional[Path] = None) -> dict[str, dict[str, Any]]:
    """{maakoodi: profiili}. Tiedostoa ei muokata palautetusta kopiosta (kutsuja saa jaetun olion; älä muokkaa)."""
    return _load(str(path or PROFILES_PATH))["countries"]


def profiles_meta(path: Optional[Path] = None) -> dict[str, Any]:
    return _load(str(path or PROFILES_PATH))["_meta"]


def supported_countries() -> list[str]:
    return sorted(load_country_profiles())


def get_country(code: Optional[str]) -> Optional[dict[str, Any]]:
    return load_country_profiles().get((code or "").upper())


def standard_vat_pct(code: Optional[str]) -> Optional[Decimal]:
    """Maan ALV-vakiokanta tai None, jos maata/arvoa ei ole (status `missing`)."""
    c = get_country(code)
    if c is None:
        return None
    v = c["vat"]
    if v.get("standard_pct") is None or v.get("status") == "missing":
        return None
    return Decimal(str(v["standard_pct"]))


def currency_of(code: Optional[str]) -> str:
    c = get_country(code)
    return c["currency"] if c else INTERNAL_CURRENCY


def ground_snow_load_values(code: Optional[str]) -> Optional[list[float]]:
    """Maan kansallisen liitteen sallitut maan ominaislumikuorman s_k arvot (kN/m²) tai None, jos maalle ei ole
    lähteellistä arvojoukkoa (profiilin `snow_load.characteristic_ground_values_kn_m2`). Ohjelma ei päättele arvoa
    paikkakunnasta: käyttäjä/suunnittelija valitsee arvon kartasta ja antaa lähteen."""
    c = get_country(code)
    if c is None:
        return None
    vals = (c.get("snow_load") or {}).get("characteristic_ground_values_kn_m2")
    if not isinstance(vals, list) or not vals:
        return None
    return [float(v) for v in vals]


def ground_snow_load_source(code: Optional[str]) -> Optional[dict[str, Any]]:
    c = get_country(code)
    if c is None:
        return None
    src = (c.get("snow_load") or {}).get("characteristic_ground_values_source")
    return src if isinstance(src, dict) else None

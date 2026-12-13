"""Maaprofiilit (vaihe 5): rakenne, puuttuvat arvot null + status missing, ei määräysväitteitä."""
from decimal import Decimal

from logengine.countries import (CURRENCIES, INTERNAL_CURRENCY, currency_of, get_country, load_country_profiles,
                                 profiles_meta, standard_vat_pct, supported_countries)

REQUESTED = {"FI", "SE", "NO", "DE", "AT", "EE"}


def test_supported_countries_are_the_requested_six():
    assert set(supported_countries()) == REQUESTED


def test_every_profile_has_required_fields_and_currency():
    for code, p in load_country_profiles().items():
        assert p["code"] == code
        assert p["currency"] in CURRENCIES
        assert p["units"]["internal"] == "mm"                      # mitat sisäisesti aina mm
        assert set(p["name"]) == {"fi", "sv", "en", "de"}
        assert p["formats"]["decimal_separator"] == ","
        assert p["vat"]["source"]["publisher"] and p["vat"]["source"]["url"].startswith("https://")


def test_currencies():
    assert currency_of("SE") == "SEK" and currency_of("NO") == "NOK" and currency_of("DE") == "EUR"
    assert currency_of("XX") == INTERNAL_CURRENCY and currency_of(None) == INTERNAL_CURRENCY


def test_vat_rates_are_not_claimed_verified():
    """FI vahvistettu Verohallinnolta 2026-12-13; muut toissijaisesta lähteestä → provisional (docs/PHASE5.md)."""
    assert standard_vat_pct("FI") == Decimal("25.5")
    assert standard_vat_pct("fi") == Decimal("25.5")            # kirjainkoko
    assert standard_vat_pct("XX") is None and standard_vat_pct(None) is None
    for p in load_country_profiles().values():
        assert p["vat"]["status"] in ("provisional", "verified")
        if p["vat"]["status"] == "verified":
            assert p["vat"]["source"]["checked_on"]
    assert profiles_meta()["checked_on"] is None or all(
        p["vat"]["source"]["checked_on"] for p in load_country_profiles().values())


def test_loads_and_regulations_are_missing_not_invented():
    """§8, §14: lumi-/tuulikuorma ja rakennusmääräykset null + missing + huomautus kansallisesta liitteestä."""
    for p in load_country_profiles().values():
        for k in ("snow_load", "wind_load"):
            assert p[k]["value"] is None and p[k]["status"] == "missing"
            assert "kansallisesta liitteestä" in p[k]["note"]
        assert p["building_regulations"]["status"] == "missing"
        assert "ei väitä määräystenmukaisuutta" in p["building_regulations"]["note"]


def test_unknown_country_none():
    assert get_country("ZZ") is None and get_country("") is None

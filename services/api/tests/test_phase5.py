"""Vaihe 5: kansainvälistyminen (kielet, maaprofiilit, white label, upotettu suunnittelija, markkinapaikan perusta).

Kattaa kielivalinnan ja fallbackin, maaprofiilin ALV:n tarjouksessa, näyttövaluutan (käsin syötetty kurssi), brändäyksen
validoinnit ja julkisen rajapinnan tietosisällön (ei vuotoa), upotussession rajat, CORS-allowlistin, markkinapaikan suodatuksen,
PDF-kielet, AI-kielituen ja migraation 0008. Ks. docs/PHASE5.md.
"""
from __future__ import annotations

import base64
import os
import subprocess
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from conftest import alembic_cfg, login, make_user, reset_db

# 1x1 PNG
PNG = base64.b64encode(bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360f8cfc000000301010018dd8db00000000049454e44ae426082")).decode()
ORIGIN = "https://shop.example.com"
ORIGIN2 = "https://other.example.com"


def code(r):
    try:
        return r.json()["detail"]["code"]
    except Exception:
        return None


def slug():
    return "t" + uuid.uuid4().hex[:10]


def keys_in(obj, found=None):
    found = set() if found is None else found
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(k)
            keys_in(v, found)
    elif isinstance(obj, list):
        for v in obj:
            keys_in(v, found)
    return found


@pytest.fixture()
def mfr(client):
    email, pw, org = make_user("owner")
    return {"h": login(client, email, pw), "org_id": org, "email": email, "pw": pw}


@pytest.fixture()
def mfr_embed(client, mfr):
    """Valmistaja, jolla upotus käytössä (slug + sallittu origin)."""
    s = slug()
    assert client.patch("/api/org/branding", json={"slug": s, "published": True, "brand_name": "Testi Hirsi"},
                        headers=mfr["h"]).status_code == 200
    r = client.patch("/api/org/embed", json={"enabled": True, "allowed_origins": [ORIGIN]}, headers=mfr["h"])
    assert r.status_code == 200, r.text
    return {**mfr, "slug": s}


def start_session(client, slug_, origin=ORIGIN, **body):
    return client.post(f"/api/public/embed/{slug_}/sessions", json=body, headers={"Origin": origin})


def eh(token, origin=ORIGIN):
    return {"X-Embed-Session": token, "Origin": origin}


# ------------------------------------------------------------------ kielivalinta ja fallback

def test_accept_language_parsing_and_precedence():
    from app.i18n import normalize_lang, parse_accept_language, resolve_language
    assert parse_accept_language("sv-SE,sv;q=0.9,en;q=0.8") == ["sv", "en"]
    assert parse_accept_language("fr, de;q=0.5, en;q=0.9") == ["en", "de"]            # fr ei tuettu
    assert parse_accept_language("en;q=0, de;q=0.1") == ["de"]                        # q=0 hylätään
    assert parse_accept_language("*") == [] and parse_accept_language(None) == [] and parse_accept_language("¤¤¤;;;") == []
    assert parse_accept_language("x" * 2000) == []                                    # roskaotsake ei kaada
    assert normalize_lang("EN-gb") == "en" and normalize_lang("zz") is None and normalize_lang(5) is None  # type: ignore[arg-type]
    # ?lang= > käyttäjän asetus > Accept-Language > organisaatio > fi
    assert resolve_language(explicit="de", user_lang="sv", accept_language="en", org_lang="fi") == "de"
    assert resolve_language(user_lang="sv", accept_language="en", org_lang="de") == "sv"
    assert resolve_language(accept_language="en", org_lang="de") == "en"
    assert resolve_language(org_lang="de") == "de"
    assert resolve_language() == "fi" and resolve_language(explicit="xx", org_lang="yy") == "fi"


def test_error_catalog_covers_all_codes_fi_and_en():
    """Jokaiselle koodille fi- ja en-teksti; sv/de keskeisille (vähintään 30); puuttuva → en → fi."""
    import json
    import re
    from pathlib import Path
    from app.i18n import _catalog
    cat = _catalog("errors")
    src = "".join(p.read_text() for p in Path(__file__).resolve().parents[1].joinpath("app").rglob("*.py"))
    used = set(re.findall(r'ApiError\(\s*\d+,\s*"([A-Z_]+)"', src)) | set(re.findall(r'ToolError\(\s*"([A-Z_]+)"', src)) \
        | set(re.findall(r'code="([A-Z_]+)"', src))
    used |= {"UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND", "VALIDATION_ERROR", "RATE_LIMITED", "INTERNAL_ERROR"}
    missing = sorted(c for c in used if c not in cat["fi"] or c not in cat["en"])
    assert missing == [], missing
    assert len(cat["sv"]) >= 30 and len(cat["de"]) >= 30
    for k in ("UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND", "VALIDATION_ERROR", "LOCKED_FIELD", "RATE_LIMITED", "STALE",
              "PRODUCTION_BLOCKED", "EXAMPLE_PRICES"):
        assert k in cat["sv"] and k in cat["de"], k
    assert cat["_meta"]["translation_status"] == {"fi": "source", "en": "draft_translation", "sv": "draft_translation",
                                                  "de": "draft_translation"}
    json.dumps(cat)


def test_localize_detail_fallback_chain():
    from app.i18n import localize_detail
    d = {"code": "FORBIDDEN", "message": "Ei käyttöoikeutta tähän toimintoon."}
    assert localize_detail(d, "fi") == d                                          # fi: alkuperäinen, ei lang-kenttää
    assert localize_detail(d, "en")["message"] == "You do not have permission for this action."
    assert localize_detail(d, "en")["lang"] == "en"
    assert localize_detail(d, "sv")["message"].startswith("Du saknar") and localize_detail(d, "de")["lang"] == "de"
    # koodi, jolla ei ole sv-tekstiä → en
    d2 = {"code": "INVITATION_EXPIRED", "message": "Kutsu on vanhentunut (alkuperäinen)."}
    assert localize_detail(d2, "sv")["lang"] == "en" and localize_detail(d2, "sv")["message"] == "The invitation has expired."
    # tuntematon koodi → alkuperäinen (suomi)
    d3 = {"code": "SOMETHING_NEW", "message": "Uusi virhe"}
    assert localize_detail(d3, "de") == {**d3, "lang": "fi"}
    assert localize_detail(d3, "xx") == d3 or localize_detail(d3, "xx")["lang"] == "fi"
    # lisäkentät säilyvät
    d4 = {"code": "RATE_LIMITED", "message": "x", "retry_after_s": 7}
    assert localize_detail(d4, "en")["retry_after_s"] == 7


def test_api_errors_follow_accept_language_and_user_preference(client, mfr):
    pid = str(uuid.uuid4())
    r = client.get(f"/api/projects/{pid}", headers=mfr["h"])
    assert r.status_code == 404 and r.json()["detail"]["message"] == "Projektia ei löydy."     # fi, ennallaan
    assert r.headers["Content-Language"] == "fi" and "lang" not in r.json()["detail"]
    r = client.get(f"/api/projects/{pid}", headers={**mfr["h"], "Accept-Language": "en-GB,en;q=0.9"})
    assert r.json()["detail"] == {"code": "NOT_FOUND", "message": "Not found.", "lang": "en"}
    assert r.headers["Content-Language"] == "en"
    r = client.get(f"/api/projects/{pid}", headers={**mfr["h"], "Accept-Language": "de"})
    assert r.json()["detail"]["message"] == "Nicht gefunden."
    # kirjautumaton: Accept-Language ainoa lähde
    r = client.get("/api/projects", headers={"Accept-Language": "sv"})
    assert r.status_code == 401 and r.json()["detail"]["lang"] == "sv" and "Inloggning" in r.json()["detail"]["message"]
    # tuntematon kieli → fi
    r = client.get("/api/projects", headers={"Accept-Language": "ja"})
    assert r.json()["detail"]["message"] == "Kirjautuminen vaaditaan."
    # validointivirhe: koodi sama, errors säilyy
    r = client.post("/api/projects", json={"name": ""}, headers={**mfr["h"], "Accept-Language": "en"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "VALIDATION_ERROR" and r.json()["detail"]["errors"]
    assert r.json()["detail"]["message"] == "Invalid request or value."
    # ?lang= ohittaa otsakkeen
    r = client.get(f"/api/projects/{pid}?lang=de", headers={**mfr["h"], "Accept-Language": "en"})
    assert r.json()["detail"]["message"] == "Nicht gefunden."
    # käyttäjän oma asetus voittaa Accept-Languagen
    r = client.patch("/api/auth/me", json={"language": "sv"}, headers=mfr["h"])
    assert r.status_code == 200 and r.json()["user"]["language"] == "sv" and r.json()["lang"] == "sv"
    r = client.get(f"/api/projects/{pid}", headers={**mfr["h"], "Accept-Language": "en"})
    assert r.json()["detail"]["lang"] == "sv" and r.json()["detail"]["message"] == "Hittades inte."
    me = client.get("/api/auth/me", headers={**mfr["h"], "Accept-Language": "en"}).json()
    assert me["user"]["language"] == "sv" and me["lang"] == "sv"
    # null = automaattinen
    assert client.patch("/api/auth/me", json={"language": None}, headers=mfr["h"]).json()["user"]["language"] is None
    assert client.get("/api/auth/me", headers={**mfr["h"], "Accept-Language": "en"}).json()["lang"] == "en"
    assert client.patch("/api/auth/me", json={"language": "fr"}, headers=mfr["h"]).status_code == 422
    assert client.patch("/api/auth/me", json={"language": "xx"}, headers={**mfr["h"], "Accept-Language": "en"}).json()[
        "detail"]["code"] == "VALIDATION_ERROR"


def test_org_language_used_when_no_header_and_no_user_setting(client, mfr):
    assert client.patch("/api/org/locale", json={"language": "de"}, headers=mfr["h"]).status_code == 200
    me = client.get("/api/auth/me", headers=mfr["h"]).json()
    assert me["lang"] == "de" and me["organization"]["language"] == "de"
    r = client.get(f"/api/projects/{uuid.uuid4()}", headers=mfr["h"])
    assert r.json()["detail"]["message"] == "Nicht gefunden."
    assert client.patch("/api/org/locale", json={"language": "fr"}, headers=mfr["h"]).status_code == 422
    assert client.patch("/api/org/locale", json={"language": None}, headers=mfr["h"]).status_code == 422


def test_body_size_limit_error_is_localized(client, mfr):
    big = "x" * 1_100_000
    r = client.post("/api/projects", content=big, headers={**mfr["h"], "Content-Type": "application/json",
                                                           "Accept-Language": "en"})
    assert r.status_code == 413 and r.json()["detail"]["code"] == "PAYLOAD_TOO_LARGE"
    assert r.json()["detail"]["message"] == "The request is too large."


def test_languages_and_countries_public_endpoints(client):
    r = client.get("/api/i18n")
    assert r.status_code == 200
    j = r.json()
    assert j["default"] == "fi" and [x["code"] for x in j["languages"]] == ["fi", "sv", "en", "de"]
    assert {x["code"]: x["translation_status"] for x in j["languages"]} == {
        "fi": "source", "sv": "draft_translation", "en": "draft_translation", "de": "draft_translation"}
    assert client.get("/api/i18n", headers={"Origin": "https://any.example.org"}).headers["Access-Control-Allow-Origin"] == "*"
    c = client.get("/api/countries", headers={"Accept-Language": "sv"}).json()
    assert {x["code"] for x in c["countries"]} == {"FI", "SE", "NO", "DE", "AT", "EE"} and c["internal_currency"] == "EUR"
    fi = next(x for x in c["countries"] if x["code"] == "FI")
    assert fi["currency"] == "EUR" and fi["name"] == "Finland" and fi["units"]["internal"] == "mm"
    se = client.get("/api/countries/se", headers={"Accept-Language": "sv"}).json()
    assert se["currency"] == "SEK" and se["name"] == "Sverige"
    for x in c["countries"]:                           # ei keksittyjä määräyksiä
        assert x["snow_load"]["value"] is None and x["snow_load"]["status"] == "missing"
        assert x["wind_load"]["value"] is None and "kansallisesta liitteestä" in x["wind_load"]["note"]
        assert x["building_regulations"]["status"] == "missing"
        assert x["vat"]["status"] in ("provisional", "verified")
    assert client.get("/api/countries/ZZ").status_code == 404


# ------------------------------------------------------------------ maaprofiili, ALV ja valuutta tarjouksessa

def mk_project(client, h, **kw):
    r = client.post("/api/projects", json={"name": "Testi §17", "template": "test_building", **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def mk_quote(client, h, pid, **body):
    return client.post(f"/api/projects/{pid}/quotations", json=body, headers=h)


def test_quotation_vat_and_currency_from_country_profile(client, mfr):
    h = mfr["h"]
    p = mk_project(client, h)
    assert p["country"] is None
    q = mk_quote(client, h, p["id"]).json()
    d = q["data"]
    assert d["country"] == "FI" and d["currency"] == "EUR" and d["vat_pct"] == "25.50" and d["vat_source"] == "country_profile"
    assert d["vat_status"] == "verified" and "VAT_RATE_PROVISIONAL" not in d["warnings"]   # FI tarkistettu Verohallinnolta 2026-12-13
    assert not any("maaprofiilin esiasetus" in x for x in d["disclaimers"])
    # organisaation maa vaihtuu → seuraava tarjous uudella kannalla; projektin oma maa ohittaa
    assert client.patch("/api/org/locale", json={"country": "SE"}, headers=h).json()["country"] == "SE"
    assert mk_quote(client, h, p["id"]).json()["data"]["vat_pct"] == "25.00"
    pde = mk_project(client, h, country="de")
    assert pde["country"] == "DE"
    qd = mk_quote(client, h, pde["id"]).json()
    assert qd["data"]["country"] == "DE" and qd["data"]["vat_pct"] == "19.00"
    t = qd["data"]["totals"]                                  # ALV-summa täsmää 19 %:iin (rivit pyöristetty riveittäin)
    assert t["vat_breakdown"][0]["vat_pct"] == "19.00" and t["gross_cents"] == t["net_cents"] + t["vat_cents"]
    assert abs(t["vat_cents"] - t["net_cents"] * 0.19) < len(qd["data"]["lines"]) + 1
    # maa vaihdettavissa patchilla ja nollattavissa
    assert client.patch(f"/api/projects/{pde['id']}", json={"country": "AT"}, headers=h).json()["project"]["country"] == "AT"
    assert mk_quote(client, h, pde["id"]).json()["data"]["vat_pct"] == "20.00"
    assert client.patch(f"/api/projects/{pde['id']}", json={"country": None}, headers=h).json()["project"]["country"] is None
    # tuntematon maa ja virheellinen koodi
    assert code(client.post("/api/projects", json={"name": "x", "country": "ZZ"}, headers=h)) == "COUNTRY_NOT_SUPPORTED"
    assert client.post("/api/projects", json={"name": "x", "country": "FIN"}, headers=h).status_code == 422
    assert code(client.patch("/api/org/locale", json={"country": "ZZ"}, headers=h)) == "COUNTRY_NOT_SUPPORTED"
    # annettu vat_pct ohittaa profiilin ja poistaa varoituksen
    qx = mk_quote(client, h, p["id"], vat_pct="10").json()["data"]
    assert qx["vat_pct"] == "10.00" and qx["vat_source"] == "request" and "VAT_RATE_PROVISIONAL" not in qx["warnings"]
    # materials-reitti käyttää samaa kantaa (maa SE → 25)
    m = client.get(f"/api/projects/{p['id']}/materials", headers=h).json()
    assert m["costs"]["vat_pct"] == 25.0
    # palautus FI:hin
    assert client.patch("/api/org/locale", json={"country": "FI"}, headers=h).json()["country"] == "FI"
    assert mk_quote(client, h, p["id"]).json()["data"]["vat_pct"] == "25.50"


def test_display_currency_requires_manual_fx_rate_and_rounds_half_up(client, mfr):
    h = mfr["h"]
    p = mk_project(client, h)
    assert code(mk_quote(client, h, p["id"], display_currency="SEK")) == "FX_RATE_REQUIRED"
    assert mk_quote(client, h, p["id"], fx_rate="11.2").status_code == 422              # kurssi ilman valuuttaa
    assert mk_quote(client, h, p["id"], display_currency="EUR", fx_rate="1").status_code == 422
    assert mk_quote(client, h, p["id"], display_currency="USD", fx_rate="1").status_code == 422
    assert mk_quote(client, h, p["id"], display_currency="SEK", fx_rate="0").status_code == 422
    r = mk_quote(client, h, p["id"], display_currency="SEK", fx_rate="11.2345", fx_source="käsin 2026-12-13")
    assert r.status_code == 201, r.text
    d = r.json()["data"]
    disp = d["display"]
    assert disp["currency"] == "SEK" and disp["fx_rate_entered_manually"] is True and disp["rounding"] == "FX_ROUND_HALF_UP"
    t = d["totals"]
    rate = Decimal("11.2345")
    net = int((Decimal(t["net_cents"]) * rate).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    assert disp["totals"]["net_minor"] == net
    assert disp["totals"]["gross_minor"] == disp["totals"]["net_minor"] + disp["totals"]["vat_minor"]
    assert d["currency"] == "EUR" and t["gross_cents"] > 0                              # EUR pysyy sitovana
    # muokkaus (draft): kurssin vaihto ja poisto
    qid = r.json()["id"]
    r2 = client.patch(f"/api/projects/{p['id']}/quotations/{qid}", json={"fx_rate": "10"}, headers=h)
    assert r2.status_code == 200 and r2.json()["data"]["display"]["fx_rate"] == "10"
    r3 = client.patch(f"/api/projects/{p['id']}/quotations/{qid}", json={"display_currency": "EUR"}, headers=h)
    assert r3.status_code == 200 and r3.json()["data"]["display"] is None and r3.json()["data"]["fx"] is None
    # oletuksena ei muunnosta ja ei ulkoista kurssirajapintaa
    assert mk_quote(client, h, p["id"]).json()["data"]["display"] is None


def test_customer_variant_has_country_and_display_but_no_costs(client, mfr):
    h = mfr["h"]
    p = mk_project(client, h)
    q = mk_quote(client, h, p["id"], display_currency="NOK", fx_rate="11.7").json()
    c = client.get(f"/api/projects/{p['id']}/quotations/{q['id']}?variant=customer", headers=h).json()
    assert c["data"]["country"] == "FI" and c["data"]["display"]["currency"] == "NOK"
    assert not (keys_in(c) & {"cost_cents", "margin_pct", "internal_notes", "unit_cost_eur", "fx"})


# ------------------------------------------------------------------ PDF-kielet

def pdf_text(body: bytes) -> str:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        f.write(body)
    try:
        return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True, check=True).stdout
    finally:
        os.unlink(f.name)


def test_pdf_glossary_complete_for_all_languages():
    from app.i18n import _catalog
    cat = _catalog("pdf_glossary")
    fi = cat["fi"]
    for lang in ("en", "sv", "de"):
        assert set(cat[lang]) == set(fi), lang
        for k, v in fi.items():
            assert type(cat[lang][k]) is type(v), (lang, k)
            if isinstance(v, list):
                assert len(cat[lang][k]) == len(v), (lang, k)
    assert cat["_meta"]["translation_status"]["en"] == "draft_translation"


def test_quotation_pdf_languages(client, mfr):
    h = mfr["h"]
    p = mk_project(client, h)
    q = mk_quote(client, h, p["id"], display_currency="SEK", fx_rate="11.2", customer_name="Matti").json()
    url = f"/api/projects/{p['id']}/quotations/{q['id']}/pdf"
    fi = pdf_text(client.get(url + "?variant=customer", headers=h).content)
    assert "Tarjous " in fi and "Toimitussisältö" in fi and "Näyttövaluutta" in fi
    en = pdf_text(client.get(url + "?variant=customer&lang=en", headers=h).content)
    assert "Quotation " in en and "Scope of delivery" in en and "Total incl. VAT" in en and "Display currency" in en
    assert "Tarjouksen rivit" not in en and "EXAMPLE PRICE" in en
    de = pdf_text(client.get(url + "?variant=customer", headers={**h, "Accept-Language": "de"}).content)
    assert "Angebot " in de and "Lieferumfang" in de and "MwSt." in de
    sv = pdf_text(client.get(url + "?variant=customer&lang=sv", headers=h).content)
    assert "Offert " in sv and "Leveransomfattning" in sv
    # asiakasversio ei sisällä kustannuksia millään kielellä
    for t in (fi, en, de, sv):
        assert "Kate yhteensä" not in t and "Total margin" not in t
    assert client.get(url + "?lang=xx", headers=h).status_code == 422


def test_report_pdf_languages(client, mfr):
    h = mfr["h"]
    p = mk_project(client, h)
    base = f"/api/projects/{p['id']}/export/report.pdf"
    fi = pdf_text(client.get(base, headers=h).content)
    assert "Suunnitelmaraportti" in fi and "Hirsiluettelo" in fi and "Katkaisusuunnitelma" in fi
    assert "ei väitä määräystenmukaisuutta" in fi
    en = pdf_text(client.get(base + "?lang=en", headers=h).content)
    assert "Design report" in en and "Log list" in en and "Cutting plan" in en and "DRAFT" in en
    assert "Hirsiluettelo" not in en and "regulatory compliance" in en
    de = pdf_text(client.get(base, headers={**h, "Accept-Language": "de-DE"}).content)
    assert "Planungsbericht" in de and "Bohlenliste" in de


def test_labels_and_assembly_pdf_languages():
    from app.exports import production_pdf as pp
    labels = [{"number": 1, "log_id": "F0-W1-C00-S0", "wall_id": "W1", "floor_id": "F0", "course": 0, "assembly_order": 1,
               "token": "abcdefabcdef"}]
    fi = pdf_text(pp.labels_pdf(job_number="TYO-1", project_name="Mökki", version=2, labels=labels,
                                base_url="http://x", draft=True))
    en = pdf_text(pp.labels_pdf(job_number="TYO-1", project_name="Mökki", version=2, labels=labels,
                                base_url="http://x", draft=True, lang="en"))
    sv = pdf_text(pp.labels_pdf(job_number="TYO-1", project_name="Mökki", version=2, labels=labels,
                                base_url="http://x", draft=True, lang="sv"))
    assert "Hirsi 0001" in fi and "Seinä W1" in fi and "ei valmistukseen" in fi
    assert "Log 0001" in en and "Wall W1" in en and "not for manufacturing" in en and "Hirsi" not in en
    assert "Stock 0001" in sv and "Monteringsordning" in sv
    seq = [{"floor_id": "F0", "courses": [{"course": 0, "walls": [{"wall_id": "W1", "logs": [
        {"number": 1, "length_mm": 6000}, {"number": 2, "length_mm": 2000}]}]}]}]
    afi = pdf_text(pp.assembly_pdf(project_name="Mökki", version=2, status="draft", job_number="TYO-1", sequence=seq, draft=True))
    aen = pdf_text(pp.assembly_pdf(project_name="Mökki", version=2, status="draft", job_number="TYO-1", sequence=seq, draft=True,
                                   lang="en"))
    ade = pdf_text(pp.assembly_pdf(project_name="Mökki", version=2, status="draft", job_number="TYO-1", sequence=seq, draft=True,
                                   lang="de"))
    assert "KOKOONPANO-OHJE" in afi and "Hirsikerta 1" in afi and "0001, 0002" in afi
    assert "ASSEMBLY INSTRUCTIONS" in aen and "Log course 1" in aen and "0001, 0002" in aen
    assert "MONTAGEANLEITUNG" in ade and "Bohlenlage 1" in ade


# ------------------------------------------------------------------ white label: brändäys

def test_branding_validation(client, mfr, db):
    h = mfr["h"]
    s = slug()
    assert client.get("/api/org/branding", headers=h).json()["published"] is False
    bad = [{"primary_color": "red"}, {"primary_color": "#12345"}, {"accent_color": "#GGGGGG"}, {"slug": "A"}, {"slug": "-ab"},
           {"slug": "a b c"}, {"custom_domain": "https://x.example.com"}, {"custom_domain": "x.example.com/path"},
           {"custom_domain": "192.168.0.1"}, {"custom_domain": "localhost"}, {"custom_domain": "x.example.com:8080"},
           {"custom_domain": "foo.local"}, {"logo_url": "http://x.example.com/l.png"}, {"logo_url": "https://127.0.0.1/l.png"},
           {"logo_url": "https://user:pw@x.example.com/l.png"}, {"logo_url": "javascript:alert(1)"},
           {"logo_url": "https://x.example.com/<script>"}, {"email_signature": "<script>alert(1)</script>"},
           {"email_signature": "x" * 1001}, {"brand_name": ""}, {"brand_name": "x" * 101}, {"unknown": 1}]
    for b in bad:
        r = client.patch("/api/org/branding", json=b, headers=h)
        assert r.status_code == 422, (b, r.text)
    ok = client.patch("/api/org/branding", json={
        "slug": s, "primary_color": "#1A2B3C", "secondary_color": "#ffffff", "accent_color": "#00FF00",
        "brand_name": "Lapin Hirsi", "custom_domain": "Suunnittele.Example.FI",
        "email_signature": "Terveisin,\nLapin Hirsi <info@example.fi>"}, headers=h)
    assert ok.status_code == 200, ok.text
    j = ok.json()
    assert j["primary_color"] == "#1a2b3c" and j["custom_domain"] == "suunnittele.example.fi" and j["custom_domain_verified"] is False
    assert j["published"] is False
    # julkaisu vaatii slugin
    h2 = login(client, *make_user("owner")[:2])
    assert client.patch("/api/org/branding", json={"published": True}, headers=h2).status_code == 422
    # uniikkius
    h3 = login(client, *make_user("owner")[:2])
    assert code(client.patch("/api/org/branding", json={"slug": s}, headers=h3)) == "SLUG_TAKEN"
    # SEC-042: vahvistamaton väite ei varaa verkkotunnusta; vahvistettu varaa
    assert client.patch("/api/org/branding", json={"custom_domain": "suunnittele.example.fi"}, headers=h3).status_code == 200
    db.execute(text("update organizations set custom_domain_verified = true where id = :o"), {"o": mfr["org_id"]})
    db.commit()
    h4 = login(client, *make_user("owner")[:2])
    assert code(client.patch("/api/org/branding", json={"custom_domain": "suunnittele.example.fi"}, headers=h4)) == "DOMAIN_TAKEN"
    db.execute(text("update organizations set custom_domain_verified = false where id = :o"), {"o": mfr["org_id"]})
    db.commit()
    # vain omistaja kirjoittaa; designer lukee mutta ei kirjoita
    email, pw, _ = make_user("designer", org_id=mfr["org_id"])
    hd = login(client, email, pw)
    assert client.get("/api/org/branding", headers=hd).status_code == 200
    assert client.patch("/api/org/branding", json={"brand_name": "X"}, headers=hd).status_code == 403
    email, pw, _ = make_user("viewer", org_id=mfr["org_id"])
    hv = login(client, email, pw)
    assert client.get("/api/org/branding", headers=hv).status_code == 403
    assert client.patch("/api/org/locale", json={"language": "en"}, headers=hd).status_code == 403
    # audit-loki
    n = db.scalar(text("select count(*) from audit_logs where action = 'org.branding' and organization_id = :o"), {"o": mfr["org_id"]})
    assert n >= 1


def test_logo_upload_validation_and_serving(client, mfr):
    h = mfr["h"]
    s = slug()
    client.patch("/api/org/branding", json={"slug": s, "published": True}, headers=h)
    assert client.post("/api/org/branding/logo", json={"content_type": "image/svg+xml", "data_base64": PNG}, headers=h).status_code == 422
    r = client.post("/api/org/branding/logo", json={"content_type": "image/jpeg", "data_base64": PNG}, headers=h)   # tyyppi ei täsmää
    assert code(r) == "LOGO_INVALID"
    assert code(client.post("/api/org/branding/logo", json={"content_type": "image/png", "data_base64": "%%%notbase64%%%"},
                            headers=h)) == "LOGO_INVALID"
    svg = base64.b64encode(b"<svg onload=alert(1)></svg>").decode()
    assert code(client.post("/api/org/branding/logo", json={"content_type": "image/png", "data_base64": svg}, headers=h)) == "LOGO_INVALID"
    big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 250_000).decode()
    assert code(client.post("/api/org/branding/logo", json={"content_type": "image/png", "data_base64": big}, headers=h)) in (
        "LOGO_INVALID", "VALIDATION_ERROR")
    ok = client.post("/api/org/branding/logo", json={"content_type": "image/png", "data_base64": PNG}, headers=h)
    assert ok.status_code == 200 and ok.json()["logo_uploaded"] is True and ok.json()["logo_url"] is None
    pub = client.get(f"/api/public/orgs/{s}/branding").json()
    assert pub["logo_url"].startswith(f"/api/public/orgs/{s}/logo?v=")
    r = client.get(f"/api/public/orgs/{s}/logo")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.content[:4] == b"\x89PNG"
    assert r.headers["X-Content-Type-Options"] == "nosniff" and "sandbox" in r.headers["Content-Security-Policy"]
    # BUG-052: ulkoista logo_url:ia ei tueta; ladattu logo säilyy
    assert client.patch("/api/org/branding", json={"logo_url": "https://cdn.example.com/a.png"}, headers=h).status_code == 422
    assert client.get(f"/api/public/orgs/{s}/logo").status_code == 200
    assert client.delete("/api/org/branding/logo", headers=h).json()["logo_url"] is None


def test_public_branding_exposes_only_public_fields(client, mfr, db):
    h = mfr["h"]
    s = slug()
    dom = f"{s}.example.org"
    client.patch("/api/org/branding", json={
        "slug": s, "brand_name": "Julkinen Nimi", "primary_color": "#112233", "custom_domain": dom,
        "email_signature": "SALAINEN-ALLEKIRJOITUS"}, headers=h)
    # julkaisematon → 404 (ei eroa tuntemattomasta)
    assert client.get(f"/api/public/orgs/{s}/branding").status_code == 404
    assert client.get(f"/api/branding?slug={s}").status_code == 404
    assert client.get("/api/branding?slug=ei-ole-olemassa").status_code == 404
    client.patch("/api/org/branding", json={"published": True}, headers=h)
    for url in (f"/api/public/orgs/{s}/branding", f"/api/branding?slug={s}"):
        r = client.get(url)
        assert r.status_code == 200, r.text
        j = r.json()
        assert set(j) == {"slug", "name", "logo_url", "colors", "language", "country", "embed_enabled"}
        assert set(j["colors"]) == {"primary", "secondary", "accent"}
        assert j["name"] == "Julkinen Nimi" and j["colors"]["primary"] == "#112233" and j["embed_enabled"] is False
        assert "SALAINEN" not in r.text and str(mfr["org_id"]) not in r.text and mfr["email"] not in r.text
        assert dom not in r.text and "custom_domain" not in r.text
        assert client.get(url, headers={"Origin": "https://any.example.org"}).headers["Access-Control-Allow-Origin"] == "*"
    # verkkotunnushaku vain vahvistetulle verkkotunnukselle (operaattori asettaa; API ei voi)
    assert client.get(f"/api/branding?domain={dom}").status_code == 404
    db.execute(text("update organizations set custom_domain_verified = true where id = :o"), {"o": mfr["org_id"]})
    db.commit()
    r = client.get(f"/api/branding?domain={dom.upper()}")
    assert r.status_code == 200 and r.json()["slug"] == s
    # verkkotunnuksen muutto nollaa vahvistuksen
    client.patch("/api/org/branding", json={"custom_domain": f"uusi-{dom}"}, headers=h)
    assert client.get(f"/api/branding?domain={dom}").status_code == 404
    assert client.get(f"/api/branding?domain=uusi-{dom}").status_code == 404
    # parametrivalidointi
    assert client.get("/api/branding").status_code == 422
    assert client.get(f"/api/branding?slug={s}&domain={dom}").status_code == 422
    assert client.get("/api/branding?domain=http://x").status_code == 404
    # julkaisun peruutus
    client.patch("/api/org/branding", json={"published": False}, headers=h)
    assert client.get(f"/api/public/orgs/{s}/branding").status_code == 404


def test_public_endpoints_are_rate_limited(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "PUBLIC_REQUESTS_PER_MINUTE_PER_IP", 3)
    codes = [client.get("/api/public/orgs/nope/branding").status_code for _ in range(5)]
    assert codes == [404, 404, 404, 429, 429]
    r = client.get("/api/public/orgs/nope/branding")
    assert r.headers["Retry-After"] and r.json()["detail"]["code"] == "RATE_LIMITED"


# ------------------------------------------------------------------ upotus: asetukset, CORS, CSP

def test_embed_settings_validation_and_public_csp_config(client, mfr):
    h = mfr["h"]
    s = slug()
    # ei slugia / ei originia → ei käyttöön
    assert client.patch("/api/org/embed", json={"enabled": True, "allowed_origins": [ORIGIN]}, headers=h).status_code == 422
    client.patch("/api/org/branding", json={"slug": s, "published": True}, headers=h)
    assert client.patch("/api/org/embed", json={"enabled": True}, headers=h).status_code == 422
    bad = ["*", "https://*.example.com", "http://shop.example.com", "https://shop.example.com/path", "https://shop.example.com?x=1",
           "shop.example.com", "ftp://shop.example.com", "https://1.2.3.4", "https://user@shop.example.com",
           "https://a b.example.com", "javascript:alert(1)", "https://shop.example.com;script-src *"]
    for o in bad:
        r = client.patch("/api/org/embed", json={"allowed_origins": [o]}, headers=h)
        assert r.status_code == 422, (o, r.text)
    assert client.patch("/api/org/embed", json={"allowed_origins": [f"https://s{i}.example.com" for i in range(21)]},
                        headers=h).status_code == 422
    ok = client.patch("/api/org/embed", json={"enabled": True, "allowed_origins": ["HTTPS://Shop.Example.com/", ORIGIN, "http://localhost:3000"]},
                      headers=h)
    assert ok.status_code == 200, ok.text
    assert ok.json()["allowed_origins"] == [ORIGIN, "http://localhost:3000"]            # normalisoitu, ei duplikaatteja
    pub = client.get(f"/api/public/orgs/{s}/embed").json()
    assert pub["enabled"] is True
    assert pub["csp_frame_ancestors"] == f"frame-ancestors 'self' {ORIGIN} http://localhost:3000"
    # pois käytöstä → frame-ancestors 'none'
    client.patch("/api/org/embed", json={"enabled": False}, headers=h)
    assert client.get(f"/api/public/orgs/{s}/embed").json()["csp_frame_ancestors"] == "frame-ancestors 'none'"
    # vain valmistaja
    ch = login(client, *make_user("owner", kind="customer")[:2])
    assert client.get("/api/org/embed", headers=ch).status_code == 403
    assert client.patch("/api/org/embed", json={"enabled": False}, headers=ch).status_code == 403
    # tuntematon organisaatio
    assert client.get("/api/public/orgs/ei-ole-olemassa/embed").status_code == 404


def test_cors_allowlist_per_org(client, mfr_embed):
    s = mfr_embed["slug"]
    url = f"/api/public/embed/{s}/sessions"
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type,x-embed-session"}
    r = client.options(url, headers={"Origin": ORIGIN, **pre})
    assert r.status_code == 204 and r.headers["Access-Control-Allow-Origin"] == ORIGIN and "Origin" in r.headers["Vary"]
    assert "X-Embed-Session" in r.headers["Access-Control-Allow-Headers"] and "Access-Control-Allow-Credentials" not in r.headers
    r = client.options(url, headers={"Origin": ORIGIN2, **pre})                         # ei allowlistillä
    assert r.status_code == 403 and "Access-Control-Allow-Origin" not in r.headers
    r = client.options(url, headers={"Origin": "null", **pre})
    assert r.status_code == 403 and "Access-Control-Allow-Origin" not in r.headers
    r = client.options("/api/public/embed/ei-ole/sessions", headers={"Origin": ORIGIN, **pre})
    assert r.status_code == 403
    # varsinainen pyyntö: ACAO vain sallitulle originille
    ok = start_session(client, s)
    assert ok.status_code == 201 and ok.headers["Access-Control-Allow-Origin"] == ORIGIN
    no = start_session(client, s, origin=ORIGIN2)
    assert no.status_code == 403 and code(no) == "ORIGIN_NOT_ALLOWED" and "Access-Control-Allow-Origin" not in no.headers
    # ei Origin-otsaketta → session aloitus kielletty
    assert code(client.post(url, json={})) == "ORIGIN_NOT_ALLOWED"
    # pois käytöstä → allowlist tyhjä (preflight 403) ja reitit 404 (SEC-044: ei eroa tuntemattomasta)
    client.patch("/api/org/embed", json={"enabled": False}, headers=mfr_embed["h"])
    assert client.options(url, headers={"Origin": ORIGIN, **pre}).status_code == 403
    assert code(start_session(client, s)) == "NOT_FOUND"
    # julkinen brändäys: avoin GET-CORS; muut reitit käyttävät CORS_ORIGINS-listaa (ei jokeria)
    r = client.options("/api/branding", headers={"Origin": "https://random.example.net", "Access-Control-Request-Method": "GET"})
    assert r.status_code == 204 and r.headers["Access-Control-Allow-Origin"] == "*" and "POST" not in r.headers["Access-Control-Allow-Methods"]
    r = client.options("/api/projects", headers={"Origin": "https://random.example.net", "Access-Control-Request-Method": "GET"})
    assert "Access-Control-Allow-Origin" not in r.headers
    r = client.options("/api/projects", headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"})
    assert r.headers["Access-Control-Allow-Origin"] == "http://localhost:3000"


# ------------------------------------------------------------------ upotus: anonyymi sessio

def test_embed_session_lifecycle_tools_and_isolation(client, mfr_embed, db):
    s = mfr_embed["slug"]
    r = start_session(client, s, language="en")
    assert r.status_code == 201, r.text
    j = r.json()
    tok = j["session_token"]
    assert tok.startswith("es_") and j["header"] == "X-Embed-Session" and j["language"] == "en"
    assert j["limits"]["locked"] is False and j["limits"]["tool_calls_used"] == 0 and j["spec"]["floors"]
    # token vain tiivisteenä kannassa
    assert db.scalar(text("select count(*) from embed_sessions where token_hash = :t"), {"t": tok}) == 0
    assert db.scalar(text("select count(*) from embed_sessions where token_hash = encode(sha256(convert_to(:t,'UTF8')),'hex')"),
                     {"t": tok}) == 1
    # projekti ei näy organisaation projektilistalla, mutta on organisaation (source=embed)
    pid = db.scalar(text("select project_id from embed_sessions where token_hash = encode(sha256(convert_to(:t,'UTF8')),'hex')"), {"t": tok})
    assert str(pid) not in [p["id"] for p in client.get("/api/projects", headers=mfr_embed["h"]).json()]
    assert client.get(f"/api/projects/{pid}", headers=mfr_embed["h"]).status_code == 200
    # tila ja työkalut
    assert client.get(f"/api/public/embed/{s}/session", headers=eh(tok)).status_code == 200
    names = {t["name"] for t in client.get(f"/api/public/embed/{s}/session/tools", headers=eh(tok)).json()}
    assert "create_building" in names and "set_roof_pitch" in names
    assert not names & {"calculate_costs", "generate_quotation", "calculate_materials", "optimize_raw_material",
                        "create_purchase_order_draft", "generate_production_plan", "export_manufacturing_data", "set_lock",
                        "create_project"}
    r = client.post(f"/api/public/embed/{s}/session/tools/create_building", json={"width_mm": 6000, "depth_mm": 8000}, headers=eh(tok))
    assert r.status_code == 200, r.text
    assert r.json()["limits"]["tool_calls_used"] == 1 and "event_id" not in r.json()
    assert not (keys_in(r.json()) & {"cost_cents", "cost_eur", "margin_pct", "unit_cost_eur", "internal_notes", "internal_lines"})
    # kielletyt työkalut
    for name in ("calculate_costs", "generate_quotation", "set_lock", "create_project", "export_manufacturing_data",
                 "calculate_materials", "ei_ole_olemassa"):
        rr = client.post(f"/api/public/embed/{s}/session/tools/{name}", json={}, headers=eh(tok))
        assert rr.status_code == 403 and code(rr) == "FORBIDDEN", (name, rr.text)
    # virheelliset argumentit → 422, työkalun sääntö-virhe ei kaada
    assert client.post(f"/api/public/embed/{s}/session/tools/create_building", json={"width_mm": -1}, headers=eh(tok)).status_code == 422
    # virheelliset tokenit
    for bad in (None, "", "es_" + "x" * 20, "xxx", "es_" + "a" * 200):
        hh = {"Origin": ORIGIN, **({"X-Embed-Session": bad} if bad is not None else {})}
        assert code(client.get(f"/api/public/embed/{s}/session", headers=hh)) == "EMBED_SESSION_INVALID", bad
    # sama token toiselle organisaatiolle → invalid; toinen origin → kielletty
    other = client.post  # noqa: F841
    email, pw, _ = make_user("owner")
    h2 = login(client, email, pw)
    s2 = slug()
    client.patch("/api/org/branding", json={"slug": s2}, headers=h2)
    client.patch("/api/org/embed", json={"enabled": True, "allowed_origins": [ORIGIN, ORIGIN2]}, headers=h2)
    assert code(client.get(f"/api/public/embed/{s2}/session", headers=eh(tok))) == "EMBED_SESSION_INVALID"
    client.patch("/api/org/embed", json={"allowed_origins": [ORIGIN, ORIGIN2]}, headers=mfr_embed["h"])
    assert code(client.get(f"/api/public/embed/{s}/session", headers=eh(tok, ORIGIN2))) == "ORIGIN_NOT_ALLOWED"
    # tunnistamaton pääsy muihin reitteihin: token ei ole Bearer
    assert client.get("/api/projects", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    assert client.get(f"/api/projects/{pid}", headers={"X-Embed-Session": tok}).status_code == 401
    # vanheneminen
    db.execute(text("update embed_sessions set expires_at = now() - interval '2 hours' where project_id = :p"), {"p": pid})
    db.commit()
    assert code(client.get(f"/api/public/embed/{s}/session", headers=eh(tok))) == "EMBED_SESSION_EXPIRED"
    from app.services.embed import purge_expired
    db.expire_all()
    assert purge_expired(db) >= 1
    assert db.scalar(text("select count(*) from projects where id = :p"), {"p": pid}) == 0


def test_embed_limits(client, mfr_embed, monkeypatch):
    from app.config import get_settings
    st = get_settings()
    s = mfr_embed["slug"]
    # IP-kohtainen sessiorajoitus
    monkeypatch.setattr(st, "EMBED_SESSIONS_PER_HOUR_PER_IP", 2)
    assert [start_session(client, s).status_code for _ in range(3)] == [201, 201, 429]
    monkeypatch.setattr(st, "EMBED_SESSIONS_PER_HOUR_PER_IP", 0)
    # organisaation päiväkiintiö
    from app.db import SessionLocal
    db = SessionLocal()
    used = db.scalar(text("select count(*) from embed_sessions where organization_id = :o"), {"o": mfr_embed["org_id"]})
    db.close()
    monkeypatch.setattr(st, "EMBED_SESSIONS_PER_DAY_PER_ORG", used + 1)
    assert start_session(client, s).status_code == 201
    r = start_session(client, s)
    assert r.status_code == 429 and code(r) == "EMBED_LIMIT" and r.headers["Retry-After"]
    monkeypatch.setattr(st, "EMBED_SESSIONS_PER_DAY_PER_ORG", 0)
    # työkalukutsujen enimmäismäärä / sessio
    tok = start_session(client, s).json()["session_token"]
    monkeypatch.setattr(st, "EMBED_TOOL_CALLS_PER_SESSION", 2)
    monkeypatch.setattr(st, "EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION", 0)
    call = lambda: client.post(f"/api/public/embed/{s}/session/tools/set_roof_pitch", json={"pitch_deg": 25}, headers=eh(tok))  # noqa: E731
    client.post(f"/api/public/embed/{s}/session/tools/create_building", json={"width_mm": 6000, "depth_mm": 8000}, headers=eh(tok))
    assert call().status_code == 200
    r = call()
    assert r.status_code == 429 and code(r) == "EMBED_LIMIT"
    # minuuttiraja / sessio
    tok = start_session(client, s).json()["session_token"]
    monkeypatch.setattr(st, "EMBED_TOOL_CALLS_PER_SESSION", 0)
    monkeypatch.setattr(st, "EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION", 2)
    call = lambda: client.post(f"/api/public/embed/{s}/session/tools/list_templates", json={}, headers=eh(tok))  # noqa: E731
    assert [call().status_code for _ in range(3)] == [200, 200, 429]


def test_embed_quote_request_becomes_lead_without_costs(client, mfr_embed, db):
    s = mfr_embed["slug"]
    tok = start_session(client, s, language="de").json()["session_token"]
    client.post(f"/api/public/embed/{s}/session/tools/create_building", json={"width_mm": 6000, "depth_mm": 8000}, headers=eh(tok))
    url = f"/api/public/embed/{s}/session/quote-request"
    body = {"name": "Maija Mökkeilijä", "email": "maija@example.test", "phone": "+358 40 123 4567", "message": "Haluan tarjouksen.",
            "country": "SE", "consent": True}
    assert code(client.post(url, json={**body, "consent": False}, headers=eh(tok))) == "CONSENT_REQUIRED"
    for bad in ({"email": "ei-sahkoposti"}, {"email": "a@b"}, {"phone": "abc"}, {"name": ""}, {"country": "SWE"},
                {"email": "x\x00@example.test"}, {"extra": 1}):
        assert client.post(url, json={**body, **bad}, headers=eh(tok)).status_code == 422, bad
    assert code(client.post(url, json={**body, "country": "ZZ"}, headers=eh(tok))) == "COUNTRY_NOT_SUPPORTED"
    r = client.post(url, json=body, headers=eh(tok))
    assert r.status_code == 201, r.text
    assert set(r.json()) == {"status", "reference", "created_at"}                      # ei vuoda mitään sisäistä
    # sessio lukittu: ei muutoksia, ei toista liidiä
    assert code(client.post(f"/api/public/embed/{s}/session/tools/set_roof_pitch", json={"pitch_deg": 20}, headers=eh(tok))) == "EMBED_SESSION_LOCKED"
    assert code(client.post(url, json=body, headers=eh(tok))) == "EMBED_SESSION_LOCKED"
    assert client.get(f"/api/public/embed/{s}/session", headers=eh(tok)).json()["limits"]["locked"] is True
    # valmistaja näkee liidin (yhteystiedot, ei hintoja); muut organisaatiot eivät
    leads = client.get("/api/leads", headers=mfr_embed["h"])
    assert leads.status_code == 200 and leads.headers["X-Total-Count"] == "1"
    l = leads.json()[0]
    assert l["contact_email"] == "maija@example.test" and l["country"] == "SE" and l["language"] == "de" and l["status"] == "new"
    assert l["consent_at"] and l["project_id"] and l["spec_hash"]
    assert not (keys_in(l) & {"cost_cents", "margin_pct", "price", "total_excl_vat_eur", "unit_cost_eur"})
    assert client.get(f"/api/projects/{l['project_id']}", headers=mfr_embed["h"]).status_code == 200
    other = login(client, *make_user("owner")[:2])
    assert client.get("/api/leads", headers=other).json() == []
    assert client.get(f"/api/leads/{l['id']}", headers=other).status_code == 404
    assert client.patch(f"/api/leads/{l['id']}", json={"status": "closed"}, headers=other).status_code == 404
    cust = login(client, *make_user("owner", kind="customer")[:2])
    assert client.get("/api/leads", headers=cust).status_code == 403
    r = client.patch(f"/api/leads/{l['id']}", json={"status": "in_progress"}, headers=mfr_embed["h"])
    assert r.status_code == 200 and r.json()["status"] == "in_progress"
    assert client.patch(f"/api/leads/{l['id']}", json={"status": "weird"}, headers=mfr_embed["h"]).status_code == 422
    assert client.get("/api/leads?status=new", headers=mfr_embed["h"]).json() == []
    # välityskirjaus: vain kirjaus, ei veloitusta
    ref = client.get("/api/org/referrals", headers=mfr_embed["h"]).json()
    assert len(ref) == 1 and ref[0]["source"] == "embed" and ref[0]["commission_pct"] is None and ref[0]["charged"] is False
    # PII ei audit-lokiin
    data = db.scalar(text("select data::text from audit_logs where action = 'embed.lead_create' and organization_id = :o"),
                     {"o": mfr_embed["org_id"]})
    assert "maija" not in data and "Maija" not in data and "358" not in data


def test_embed_lead_rate_limits(client, mfr_embed, monkeypatch):
    from app.config import get_settings
    st = get_settings()
    s = mfr_embed["slug"]
    monkeypatch.setattr(st, "EMBED_LEADS_PER_HOUR_PER_IP", 1)
    body = {"name": "A", "email": "a@example.test", "consent": True}
    t1 = start_session(client, s).json()["session_token"]
    t2 = start_session(client, s).json()["session_token"]
    assert client.post(f"/api/public/embed/{s}/session/quote-request", json=body, headers=eh(t1)).status_code == 201
    assert client.post(f"/api/public/embed/{s}/session/quote-request", json=body, headers=eh(t2)).status_code == 429


# ------------------------------------------------------------------ markkinapaikka

def listed_mfr(client, name_suffix, country="FI", ships=("FI",), languages=("fi",), accepts=True, listed=True):
    email, pw, org = make_user("owner")
    h = login(client, email, pw)
    s = slug()
    client.patch("/api/org/branding", json={"slug": s, "brand_name": f"Hirsi {name_suffix}"}, headers=h)
    client.patch("/api/org/locale", json={"country": country}, headers=h)
    client.patch("/api/org/settings", json={"accepts_quote_requests": accepts}, headers=h)
    r = client.patch("/api/org/marketplace-profile", json={
        "listed": listed, "description": f"Kuvaus {name_suffix}", "website": "https://hirsi.example.com",
        "ships_to_countries": list(ships), "languages": list(languages)}, headers=h)
    assert r.status_code == 200, r.text
    return {"h": h, "slug": s, "org_id": org, "email": email}


def test_marketplace_profile_validation(client, mfr):
    h = mfr["h"]
    assert client.patch("/api/org/marketplace-profile", json={"listed": True}, headers=h).status_code == 422     # ei slugia
    client.patch("/api/org/branding", json={"slug": slug()}, headers=h)
    for bad in ({"ships_to_countries": ["ZZ"]}, {"ships_to_countries": ["FIN"]}, {"languages": ["fr"]},
                {"website": "http://x.example.com"}, {"description": "x" * 2001}, {"ships_to_countries": ["fi"] * 41}):
        r = client.patch("/api/org/marketplace-profile", json=bad, headers=h)
        assert r.status_code == 422, (bad, r.text)
    r = client.patch("/api/org/marketplace-profile", json={"listed": True, "ships_to_countries": ["se", "SE", "fi"],
                                                           "languages": ["sv", "sv", "fi"]}, headers=h)
    assert r.json()["ships_to_countries"] == ["SE", "FI"] and r.json()["languages"] == ["sv", "fi"] and r.json()["listed"] is True
    cust = login(client, *make_user("owner", kind="customer")[:2])
    assert client.patch("/api/org/marketplace-profile", json={"listed": False}, headers=cust).status_code == 403
    email, pw, _ = make_user("designer", org_id=mfr["org_id"])
    assert client.get("/api/org/marketplace-profile", headers=login(client, email, pw)).status_code == 200
    assert client.patch("/api/org/marketplace-profile", json={"listed": False}, headers=login(client, email, pw)).status_code == 403


def test_public_manufacturer_directory_filters_and_no_leak(client):
    tag = uuid.uuid4().hex[:6]
    a = listed_mfr(client, f"A{tag}", country="FI", ships=("FI", "SE"), languages=("fi", "sv"))
    b = listed_mfr(client, f"B{tag}", country="DE", ships=("DE", "AT"), languages=("de", "en"))
    hidden = listed_mfr(client, f"C{tag}", ships=("FI",), listed=False)
    noslug_email, noslug_pw, noslug_org = make_user("owner")            # ei slugia → ei hakemistoon
    r = client.get(f"/api/public/manufacturers?q={tag}")
    assert r.status_code == 200 and r.headers["X-Total-Count"] == "2"
    assert [m["slug"] for m in r.json()] == [a["slug"], b["slug"]]
    for m in r.json():
        assert set(m) == {"slug", "name", "country", "description", "website", "ships_to_countries", "languages",
                          "accepts_quote_requests", "logo_url", "colors"}
    assert hidden["slug"] not in r.text and a["email"] not in r.text and str(a["org_id"]) not in r.text
    assert [m["slug"] for m in client.get(f"/api/public/manufacturers?q={tag}&country=SE").json()] == [a["slug"]]
    assert [m["slug"] for m in client.get(f"/api/public/manufacturers?q={tag}&country=at").json()] == [b["slug"]]
    assert client.get(f"/api/public/manufacturers?q={tag}&country=EE").json() == []
    assert [m["slug"] for m in client.get(f"/api/public/manufacturers?q={tag}&language=en").json()] == [b["slug"]]
    assert client.get(f"/api/public/manufacturers?q={tag}&language=fr").status_code == 422
    assert client.get("/api/public/manufacturers?country=SWE").status_code == 422
    assert [m["slug"] for m in client.get(f"/api/public/manufacturers?q={tag}&limit=1&offset=1").json()] == [b["slug"]]
    assert client.get("/api/public/manufacturers?limit=1000").status_code == 422
    # LIKE-jokerit escapataan
    assert client.get("/api/public/manufacturers?q=%25").json() == []
    # yksittäinen profiili
    one = client.get(f"/api/public/manufacturers/{a['slug']}")
    assert one.status_code == 200 and one.json()["name"] == f"Hirsi A{tag}"
    assert client.get(f"/api/public/manufacturers/{hidden['slug']}").status_code == 404
    assert client.get("/api/public/manufacturers/Ei Kelpaa").status_code == 404
    # brändäyksen väritiedot mukaan vain julkaistulle
    assert one.json()["logo_url"] is None and one.json()["colors"] is None
    client.patch("/api/org/branding", json={"published": True, "primary_color": "#abcdef"}, headers=a["h"])
    assert client.get(f"/api/public/manufacturers/{a['slug']}").json()["colors"]["primary"] == "#abcdef"
    # listauksen poisto
    client.patch("/api/org/marketplace-profile", json={"listed": False}, headers=a["h"])
    assert client.get(f"/api/public/manufacturers/{a['slug']}").status_code == 404


def test_consumer_quote_request_filtered_by_country_and_referral_recorded(client, db):
    tag = uuid.uuid4().hex[:6]
    se = listed_mfr(client, f"SE{tag}", country="SE", ships=("SE", "NO"), languages=("sv",))
    de = listed_mfr(client, f"DE{tag}", country="DE", ships=("DE",), languages=("de",))
    anywhere = listed_mfr(client, f"ANY{tag}", ships=())                       # ei ilmoita toimitusmaita → ei rajausta
    consumer_email, pw, corg = make_user("owner", kind="customer")
    ch = login(client, consumer_email, pw)
    assert client.patch("/api/org/locale", json={"country": "NO"}, headers=ch).status_code == 200
    # kuluttajan valmistajalista maan mukaan suodatettuna
    ids = [m["id"] for m in client.get("/api/manufacturers?country=NO", headers=ch).json()]
    assert str(se["org_id"]) in ids and str(de["org_id"]) not in ids and str(anywhere["org_id"]) not in ids
    row = next(m for m in client.get("/api/manufacturers?country=no", headers=ch).json() if m["id"] == str(se["org_id"]))
    assert row["ships_to_countries"] == ["SE", "NO"] and row["languages"] == ["sv"] and row["slug"] == se["slug"]
    assert client.get("/api/manufacturers?country=NOR", headers=ch).status_code == 422
    # projekti perii organisaation maan (NO); DE-valmistaja ei toimita Norjaan
    p = mk_project(client, ch)
    r = client.post("/api/quote-requests", json={"project_id": p["id"], "manufacturer_org_id": str(de["org_id"])}, headers=ch)
    assert r.status_code == 422 and code(r) == "COUNTRY_NOT_SERVED" and r.json()["detail"]["details"]["country"] == "NO"
    # SE-valmistaja toimittaa Norjaan
    r = client.post("/api/quote-requests", json={"project_id": p["id"], "manufacturer_org_id": str(se["org_id"]),
                                                 "message": "Hei"}, headers=ch)
    assert r.status_code == 201, r.text
    # valmistajan kopio perii tontin maan → tarjouksen ALV Norjan profiilista (25), valuutta EUR (sisäinen)
    copy_id = r.json()["project_id"]
    pr = client.get(f"/api/projects/{copy_id}", headers=se["h"]).json()
    assert pr["project"]["country"] == "NO"
    q = mk_quote(client, se["h"], copy_id).json()["data"]
    assert q["country"] == "NO" and q["vat_pct"] == "25.00" and q["currency"] == "EUR"
    # ei rajausta, kun toimitusmaita ei ole ilmoitettu
    p2 = mk_project(client, ch, name="Toinen", country="FI")
    assert client.post("/api/quote-requests", json={"project_id": p2["id"], "manufacturer_org_id": str(anywhere["org_id"])},
                       headers=ch).status_code == 201
    # välityskirjaus (vain kirjaus; ei maksua / provisiota)
    ref = client.get("/api/org/referrals", headers=se["h"]).json()
    assert len(ref) == 1 and ref[0]["source"] == "marketplace" and ref[0]["country"] == "NO"
    assert ref[0]["commission_pct"] is None and ref[0]["charged"] is False and ref[0]["quote_request_id"]
    assert db.scalar(text("select count(*) from marketplace_referrals where commission_pct is not null")) == 0
    # muut eivät näe kirjauksia
    assert client.get("/api/org/referrals", headers=de["h"]).json() == []
    assert client.get("/api/org/referrals", headers=ch).status_code == 403


# ------------------------------------------------------------------ AI: kieli

def test_simulator_replies_in_user_language(client, mfr):
    h = mfr["h"]
    p = mk_project(client, h)
    chat = lambda msg, **hh: client.post(f"/api/projects/{p['id']}/chat", json={"message": msg}, headers={**h, **hh})  # noqa: E731
    fi = chat("lähetä tilaus").json()
    assert fi["reply"].startswith("(Simulaattoritila") and "En lähetä tilauksia" in fi["reply"]
    en = chat("please send the order", **{"Accept-Language": "en"}).json()
    assert en["reply"].startswith("(Simulator mode") and "I do not send orders" in en["reply"] and "Simulaattoritila" not in en["reply"]
    en2 = chat("Is it safe? snow load", **{"Accept-Language": "en"}).json()
    assert "does not replace a qualified structural designer" in en2["reply"] and "any country's building regulations" in en2["reply"]
    sv = chat("bärförmåga?", **{"Accept-Language": "sv"}).json()
    assert sv["reply"].startswith("(Simulatorläge") and "ersätter inte en behörig" in sv["reply"]
    de = chat("Tragfähigkeit prüfen", **{"Accept-Language": "de"}).json()
    assert "ersetzt keinen qualifizierten" in de["reply"]
    # englanninkielinen komento suoritetaan (työkalut ennallaan)
    e = chat("set roof pitch to 25 degrees", **{"Accept-Language": "en"}).json()
    assert e["tool_calls"] and e["tool_calls"][0]["name"] == "set_roof_pitch" and e["tool_calls"][0]["args"]["pitch_deg"] == 25
    assert "Finnish" in e["reply"]                                              # huomautus suomenkielisistä yksityiskohdista
    h_ = chat("calculate materials", **{"Accept-Language": "en"}).json()
    assert h_["tool_calls"][0]["name"] == "calculate_materials"
    # tuntematon komento: englanninkielinen ohje
    assert "I did not recognise the command" in chat("blah blah", **{"Accept-Language": "en"}).json()["reply"]
    # käyttäjän kieliasetus ohittaa otsakkeen
    client.patch("/api/auth/me", json={"language": "de"}, headers=h)
    assert "Simulatormodus" in chat("lähetä tilaus", **{"Accept-Language": "en"}).json()["reply"]


def test_claude_prompt_has_language_block_and_compliance_ban():
    from app.ai import build_context, run_chat
    from app.ai.prompts import SYSTEM_PROMPT, language_block
    from app.ai.testing import FakeExecutor, sample_spec_dict
    assert "Maakohtaiset rakennusmääräykset ja määräystenmukaisuus" in SYSTEM_PROMPT
    assert "et väitä rakennuksen" in SYSTEM_PROMPT and "täyttävän minkään maan rakennusmääräyksiä" in SYSTEM_PROMPT
    assert "Vastaat aina suomeksi" not in SYSTEM_PROMPT
    seen = []

    class Msgs:
        def create(self, **kw):
            seen.append(kw)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text="Done.")], stop_reason="end_turn",
                                   usage=SimpleNamespace(input_tokens=1, output_tokens=1, cache_read_input_tokens=0,
                                                         cache_creation_input_tokens=0))

    client = SimpleNamespace(beta=SimpleNamespace(messages=Msgs()), messages=Msgs())
    out = run_chat("hello", [], build_context(sample_spec_dict()), FakeExecutor(),
                   settings={"client": client, "lang": "en",
                             "country": {"code": "SE", "name": "Sweden", "currency": "SEK"}})
    assert out["mode"] == "claude" and out["reply"] == "Done."
    system = seen[0]["system"]
    assert system[0]["text"] == SYSTEM_PROMPT                                  # pääkehote vakiona (välimuisti)
    assert "englanti" in system[1]["text"] and "SE (Sweden)" in system[1]["text"] and "EI TIEDOSSA" in system[1]["text"]
    assert "ruotsi" in language_block("sv") and "saksa" in language_block("de") and "suomi" in language_block("fi")
    assert language_block("xx").startswith("## Kieli ja maa") and "suomi" in language_block("xx")


# ------------------------------------------------------------------ migraatio 0008

def test_0008_upgrade_defaults_and_downgrade():
    from alembic import command
    from sqlalchemy import create_engine
    MIG_DB = os.environ.get("TEST_MIGRATION_DATABASE_URL", "postgresql+psycopg://postgres@localhost:55432/lappilog_mig")
    reset_db(MIG_DB)
    cfg = alembic_cfg(MIG_DB)
    command.upgrade(cfg, "0007")
    eng = create_engine(MIG_DB)
    org, usr, pid = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        c.execute(text("insert into organizations (id, name, kind) values (:o,'M','manufacturer')"), {"o": org})
        c.execute(text("insert into users (id, email, password_hash) values (:u,'a@example.test','x')"), {"u": usr})
        c.execute(text("insert into projects (id, organization_id, name, manufacturer, current_version) values (:p,:o,'P','vaara',1)"),
                  {"p": pid, "o": org})
    command.upgrade(cfg, "0008")
    with eng.begin() as c:
        row = c.execute(text("select language, country, display_currency, slug, custom_domain, custom_domain_verified from organizations")).one()
        assert tuple(row) == ("fi", "FI", None, None, None, False)
        assert c.scalar(text("select language from users")) is None
        assert tuple(c.execute(text("select country, source from projects")).one()) == (None, "app")
        for t in ("org_branding", "org_embed_settings", "embed_sessions", "embed_leads", "manufacturer_profiles",
                  "marketplace_referrals"):
            assert c.scalar(text("select to_regclass(:t)"), {"t": t}) is not None, t
        # rajoitteet
        from sqlalchemy.exc import DBAPIError, IntegrityError
        for sql in ("update organizations set language = 'fr'", "update organizations set country = 'fin'",
                    "update organizations set display_currency = 'USD'", "update organizations set slug = 'A_b'",
                    "update users set language = 'xx'", "update projects set source = 'x'", "update projects set country = 'x'"):
            with pytest.raises((IntegrityError, DBAPIError)):
                with c.begin_nested():
                    c.execute(text(sql))
        c.execute(text("update organizations set slug = 'abc-1', custom_domain = 'a.example.fi'"))
        c.execute(text("insert into projects (id, organization_id, name, manufacturer, current_version, source) "
                       "values (gen_random_uuid(), :o, 'E', 'vaara', 1, 'embed')"), {"o": org})
    command.downgrade(cfg, "0007")
    with eng.begin() as c:
        assert c.scalar(text("select to_regclass('embed_sessions')")) is None
        cols = {r[0] for r in c.execute(text("select column_name from information_schema.columns where table_name = 'organizations'"))}
        assert not cols & {"language", "country", "slug", "custom_domain", "display_currency", "custom_domain_verified"}
        assert "language" not in {r[0] for r in c.execute(text("select column_name from information_schema.columns where table_name = 'users'"))}
        assert c.scalar(text("select count(*) from projects")) == 1                  # upotusprojekti poistettu
    command.upgrade(cfg, "head")
    eng.dispose()

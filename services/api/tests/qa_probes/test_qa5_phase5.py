"""QA-katselmointi vaihe 5 (docs/QA_PHASE5.md): julkiset ja anonyymit pinnat (embed, brändäys, liidit, hakemisto, CORS, i18n).

Vahvistetut virheet ovat xfail(strict=True) ja viittaavat löydökseen (BUG-0xx / SEC-0xx); kun virhe korjataan, xfail
on poistettava. Muut testit dokumentoivat todennetun, turvallisen käytöksen. Ajo:
  cd services/api && TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:55432/lappilog_qa5 \
    TEST_MIGRATION_DATABASE_URL=postgresql+psycopg://postgres@localhost:55432/lappilog_qa5_mig \
    .venv/bin/pytest -q tests/qa_probes/test_qa5_phase5.py
"""
from __future__ import annotations

import base64
import re
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from conftest import login, make_user  # noqa: E402
from test_phase5 import (ORIGIN, ORIGIN2, PNG, code, eh, keys_in, mfr, mfr_embed, slug,  # noqa: E402,F401
                         start_session)

B = "/api/public/embed"


@pytest.fixture()
def nolimits(monkeypatch):
    from app.config import get_settings
    st = get_settings()
    for k in ("EMBED_SESSIONS_PER_HOUR_PER_IP", "EMBED_SESSIONS_PER_DAY_PER_ORG", "EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION",
              "PUBLIC_REQUESTS_PER_MINUTE_PER_IP", "EMBED_LEADS_PER_HOUR_PER_IP"):
        monkeypatch.setattr(st, k, 0)
    return st


def tool(client, s, tok, name, args=None, origin=ORIGIN):
    return client.post(f"{B}/{s}/session/tools/{name}", json=args or {}, headers=eh(tok, origin))


# ------------------------------------------------------------------ token ja sessio

def test_session_token_entropy_and_uniqueness(client, mfr_embed, nolimits):
    s = mfr_embed["slug"]
    toks = [start_session(client, s).json()["session_token"] for _ in range(12)]
    assert len(set(toks)) == 12
    for t in toks:
        assert re.fullmatch(r"es_[A-Za-z0-9_-]{43}", t), t       # 32 tavua satunnaista (256 bittiä)


def test_session_origin_variants_rejected(client, mfr_embed, nolimits):
    s = mfr_embed["slug"]
    for o in ("null", "http://shop.example.com", "https://shop.example.com/", "https://SHOP.example.com",
              "https://shop.example.com:443", "https://evil.example.com", "https://shop.example.com.evil.com", "*", ""):
        r = start_session(client, s, origin=o)
        assert r.status_code == 403 and code(r) == "ORIGIN_NOT_ALLOWED", (o, r.status_code)
        assert "access-control-allow-origin" not in r.headers, o


def test_no_cors_reflection_or_credentials_for_embed(client, mfr_embed):
    s = mfr_embed["slug"]
    pre = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-embed-session"}
    for o in ("null", "https://shop.example.com.evil.com", "http://shop.example.com", "https://evil.test"):
        r = client.options(f"{B}/{s}/sessions", headers={"Origin": o, **pre})
        assert r.status_code == 403 and "access-control-allow-origin" not in r.headers, o
    r = client.options(f"{B}/{s}/sessions", headers={"Origin": ORIGIN, **pre})
    assert r.headers["access-control-allow-origin"] == ORIGIN and "access-control-allow-credentials" not in r.headers


def test_expired_and_locked_session(client, mfr_embed, db, nolimits):
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    tool(client, s, tok, "create_building", {"width_mm": 6000, "depth_mm": 8000})
    body = {"name": "A", "email": "a@example.test", "consent": True}
    assert client.post(f"{B}/{s}/session/quote-request", json=body, headers=eh(tok)).status_code == 201
    assert code(tool(client, s, tok, "set_roof_pitch", {"pitch_deg": 20})) == "EMBED_SESSION_LOCKED"
    assert code(client.post(f"{B}/{s}/session/quote-request", json=body, headers=eh(tok))) == "EMBED_SESSION_LOCKED"
    tok2 = start_session(client, s).json()["session_token"]
    db.execute(text("update embed_sessions set expires_at = now() - interval '1 minute' where token_hash = encode(sha256(convert_to(:t,'UTF8')),'hex')"), {"t": tok2})
    db.commit()
    assert code(client.post(f"{B}/{s}/session/quote-request", json=body, headers=eh(tok2))) == "EMBED_SESSION_EXPIRED"
    assert code(tool(client, s, tok2, "set_roof_pitch", {"pitch_deg": 20})) == "EMBED_SESSION_EXPIRED"


def test_embed_tool_allowlist_has_no_quote_cost_order_production(client, mfr_embed, nolimits):
    from app.services.embed import EMBED_TOOLS
    banned = {"calculate_costs", "generate_quotation", "calculate_materials", "optimize_raw_material", "generate_logs",
              "generate_drawings", "create_purchase_order_draft", "generate_production_plan", "export_manufacturing_data",
              "set_lock", "create_project"}
    assert not (EMBED_TOOLS & banned)
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    for n in sorted(banned):
        assert code(tool(client, s, tok, n)) == "FORBIDDEN", n


def test_list_components_and_templates_leak_no_internal_costs(client, mfr_embed, nolimits):
    """Komponenttihaku sisältää vain julkisista lähteistä merkityt vähittäishinnat (price_eur + price_status); ei kustannuksia/kateita.
    HUOM (SEC-047, info): price_eur näkyy anonyymille vaikka UI väittää 'ei hintoja'."""
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    for n, a in (("list_components", {"category": "windows"}), ("list_components", {"category": "wall_stain"}),
                 ("list_templates", {})):
        r = tool(client, s, tok, n, a)
        assert r.status_code == 200, (n, r.text)
        bad = [k for k in keys_in(r.json()) if re.search(r"cost|margin|unit_cost|internal|supplier", k, re.I)]
        assert not bad, (n, bad)
    items = tool(client, s, tok, "list_components", {"category": "windows"}).json()["result"]["items"]
    assert all(i.get("price_eur") is None or str(i.get("price_status", "")).startswith("public_retail") for i in items)


def test_embed_state_has_no_internal_identifiers(client, mfr_embed, nolimits):
    s = mfr_embed["slug"]
    j = start_session(client, s).json()
    bad = [k for k in keys_in(j) if re.search(r"org|member|user|email|price|cost|margin", k, re.I)]
    assert not bad, bad
    assert str(mfr_embed["org_id"]) not in str(j)


@pytest.mark.xfail(strict=True, reason="BUG-046: embed-reitti sallii confirm_locked/confirm_replace (source='ui'); anonyymille ne pitäisi hylätä")
def test_embed_rejects_confirm_args(client, mfr_embed, nolimits):
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    tool(client, s, tok, "create_building", {"width_mm": 6000, "depth_mm": 8000})
    assert code(tool(client, s, tok, "create_from_template", {"template_id": "aitta"})) == "CONFIRM_REQUIRED"
    r = tool(client, s, tok, "create_from_template", {"template_id": "aitta", "confirm_replace": True})
    assert r.status_code in (403, 422), (r.status_code, r.text[:200])      # todellisuus: 200, suunnitelma korvattu


@pytest.mark.xfail(strict=True, reason="BUG-047: epäonnistuneet työkalukutsut eivät kasvata tool_calls-laskuria (rollback), joten session kutsukatto ei rajaa niitä")
def test_failed_tool_calls_count_against_session_cap(client, mfr_embed, nolimits, monkeypatch):
    nolimits.EMBED_TOOL_CALLS_PER_SESSION  # noqa: B018
    monkeypatch.setattr(nolimits, "EMBED_TOOL_CALLS_PER_SESSION", 3)
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    codes = [tool(client, s, tok, "create_building", {"width_mm": -1}).status_code for _ in range(6)]
    assert 429 in codes, codes


def test_session_growth_bounded_by_tool_call_cap(client, mfr_embed, nolimits, db):
    """Resurssiraja: spec-koko ei kasva rajattomasti 300 kutsulla (mitataan: lisätään huoneita/ikkunoita)."""
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    tool(client, s, tok, "create_building", {"width_mm": 20000, "depth_mm": 20000})
    last = 0
    for i in range(40):
        r = tool(client, s, tok, "add_window", {"wall_id": "x", "width_mm": 500, "height_mm": 500, "position_mm": 100 + i * 10})
        last = len(r.content)
    assert last < 2_000_000


# ------------------------------------------------------------------ julkinen tietosisältö, välimuisti, kielet

def test_public_endpoints_leak_no_org_id_email_or_internal(client, mfr_embed, db):
    org_id = str(mfr_embed["org_id"])
    s = mfr_embed["slug"]
    client.patch("/api/org/branding", json={"email_signature": "Terveisin\nTesti", "custom_domain": "x.example.fi"}, headers=mfr_embed["h"])
    client.patch("/api/org/marketplace-profile", json={"listed": True, "ships_to_countries": ["FI"], "languages": ["fi"]}, headers=mfr_embed["h"])
    for url in (f"/api/branding?slug={s}", f"/api/public/orgs/{s}/branding", f"/api/public/orgs/{s}/embed",
                "/api/public/manufacturers?q=Testi", f"/api/public/manufacturers/{s}"):
        r = client.get(url)
        assert r.status_code == 200, (url, r.text)
        body = r.text
        assert org_id not in body and mfr_embed["email"] not in body and "signature" not in body.lower(), url
        assert not [k for k in keys_in(r.json()) if re.search(r"cost|price|margin|email|org_id|member|verified", k, re.I)], url


@pytest.mark.xfail(strict=True, reason="BUG-048: /api/countries on Cache-Control: public mutta sisältö riippuu Accept-Languagesta ilman Vary-otsaketta")
def test_countries_cache_varies_on_accept_language(client):
    r = client.get("/api/countries", headers={"Accept-Language": "de"})
    assert "max-age" in r.headers.get("cache-control", "")
    assert "accept-language" in r.headers.get("vary", "").lower()


def test_language_headers_cannot_inject(client):
    for al in ("fi\r\nX-Evil: 1", "en;q=0.5, xx\x00", "en" + "-x" * 300, "*", "de;q=abc,sv"):
        try:
            r = client.get("/api/nope", headers={"Accept-Language": al.replace("\r\n", " ")})
        except Exception:
            continue
        assert r.headers.get("content-language") in ("fi", "en", "sv", "de")
        assert "x-evil" not in r.headers
    r = client.get("/api/nope?lang=de%0d%0aX-Evil:1")
    assert r.headers.get("content-language") == "fi" and "x-evil" not in r.headers


def test_validation_error_does_not_echo_input_in_message(client, mfr):
    r = client.patch("/api/org/branding", json={"primary_color": "<script>alert(1)</script>"}, headers=mfr["h"])
    assert r.status_code == 422
    assert "<script>" not in r.json()["detail"]["message"]


# ------------------------------------------------------------------ brändäys

def test_branding_color_css_injection_rejected(client, mfr):
    for v in ("#fff;}body{display:none}", "red", "#12345", "url(x)", "#gggggg", "#abcdef\n}", "expression(1)", "#abcdef;"):
        r = client.patch("/api/org/branding", json={"primary_color": v}, headers=mfr["h"])
        assert r.status_code == 422, (v, r.status_code)
    r = client.patch("/api/org/branding", json={"primary_color": " #ABCDEF "}, headers=mfr["h"])
    assert r.status_code == 200 and r.json()["primary_color"] == "#abcdef"


def test_logo_validation_and_serving_headers(client, mfr):
    h = mfr["h"]
    s = slug()
    client.patch("/api/org/branding", json={"slug": s, "published": True}, headers=h)
    svg = base64.b64encode(b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>").decode()
    for ct in ("image/svg+xml", "text/html", "image/gif"):
        assert client.post("/api/org/branding/logo", json={"content_type": ct, "data_base64": svg}, headers=h).status_code == 422
    # SVG/HTML väitettynä PNG:ksi
    assert code(client.post("/api/org/branding/logo", json={"content_type": "image/png", "data_base64": svg}, headers=h)) == "LOGO_INVALID"
    # polyglot: PNG-allekirjoitus + HTML hyväksytään tallennettaessa, mutta palvelu on turvallinen
    poly = base64.b64encode(b"\x89PNG\r\n\x1a\n<html><script>alert(1)</script></html>").decode()
    assert client.post("/api/org/branding/logo", json={"content_type": "image/png", "data_base64": poly}, headers=h).status_code == 200
    r = client.get(f"/api/public/orgs/{s}/logo")
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert r.headers["x-content-type-options"] == "nosniff" and "sandbox" in r.headers["content-security-policy"]
    # liian suuri
    big = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 250_000).decode()
    assert client.post("/api/org/branding/logo", json={"content_type": "image/png", "data_base64": big}, headers=h).status_code == 422
    # julkaisun peruutus poistaa logon
    client.patch("/api/org/branding", json={"published": False}, headers=h)
    assert client.get(f"/api/public/orgs/{s}/logo").status_code == 404


def test_unverified_domain_not_resolvable_publicly(client, mfr):
    s = slug()
    d = f"{s}.example.fi"
    client.patch("/api/org/branding", json={"slug": s, "published": True, "custom_domain": d}, headers=mfr["h"])
    assert client.get(f"/api/branding?domain={d}").status_code == 404


@pytest.mark.xfail(strict=True, reason="SEC-042: vahvistamaton custom_domain-väite varaa verkkotunnuksen (DOMAIN_TAKEN) oikealta omistajalta")
def test_unverified_domain_claim_does_not_block_real_owner(client, mfr):
    d = f"squat{uuid.uuid4().hex[:8]}.example.fi"
    assert client.patch("/api/org/branding", json={"custom_domain": d}, headers=mfr["h"]).status_code == 200
    e, p, _ = make_user("owner")
    h2 = login(client, e, p)
    assert client.patch("/api/org/branding", json={"custom_domain": d}, headers=h2).status_code == 200


@pytest.mark.xfail(strict=True, reason="SEC-043: varatut tunnukset (api, admin, www, embed, app…) ovat otettavissa slugiksi (brändin kaappaus)")
def test_reserved_slugs_rejected(client, mfr):
    for s in ("api", "admin", "www", "embed", "login"):
        assert client.patch("/api/org/branding", json={"slug": s}, headers=mfr["h"]).status_code == 422, s


def test_slug_unique_case_insensitive(client, mfr):
    s = slug()
    assert client.patch("/api/org/branding", json={"slug": s}, headers=mfr["h"]).status_code == 200
    e, p, _ = make_user("owner")
    h2 = login(client, e, p)
    r = client.patch("/api/org/branding", json={"slug": s.upper()}, headers=h2)
    assert r.status_code == 409 and code(r) == "SLUG_TAKEN"


@pytest.mark.xfail(strict=True, reason="SEC-044: tuntemattoman ja olemassa olevan (julkaisemattoman) slugin ero (404 vs 403 EMBED_DISABLED) paljastaa organisaation")
def test_embed_unknown_vs_unpublished_slug_indistinguishable(client, mfr):
    s = slug()
    client.patch("/api/org/branding", json={"slug": s}, headers=mfr["h"])          # ei julkaistu, ei upotusta
    a = client.post(f"{B}/{s}/sessions", json={}, headers={"Origin": ORIGIN})
    b = client.post(f"{B}/{slug()}/sessions", json={}, headers={"Origin": ORIGIN})
    assert (a.status_code, code(a)) == (b.status_code, code(b))


# ------------------------------------------------------------------ liidit

def lead_body(**kw):
    return {"name": "Maija", "email": "maija@example.test", "consent": True, **kw}


def test_lead_requires_consent_and_validates_contact(client, mfr_embed, nolimits):
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    url = f"{B}/{s}/session/quote-request"
    assert code(client.post(url, json=lead_body(consent=False), headers=eh(tok))) == "CONSENT_REQUIRED"
    assert code(client.post(url, json={"name": "A", "email": "a@example.test"}, headers=eh(tok))) == "CONSENT_REQUIRED"
    for bad in ({"email": "a@b"}, {"email": "a b@example.test"}, {"email": "<a@example.test>"}, {"phone": "<script>"},
                {"name": "A" * 201}, {"message": "x" * 2001}, {"country": "ZZ"}, {"extra": 1}):
        r = client.post(url, json=lead_body(**bad), headers=eh(tok))
        assert r.status_code in (422,), (bad, r.status_code, r.text[:120])
    assert client.post(url, json=lead_body(), headers=eh(tok)).status_code == 201


@pytest.mark.xfail(strict=True, reason="BUG-049: consent hyväksyy pydantic-koersion ('yes', 1, 'on'); suostumuksen pitäisi olla tiukasti boolean true")
def test_consent_must_be_strict_boolean(client, mfr_embed, nolimits):
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    r = client.post(f"{B}/{s}/session/quote-request", json=lead_body(consent="yes"), headers=eh(tok))
    assert r.status_code == 422


def test_lead_access_control_and_isolation(client, mfr_embed, nolimits, db):
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    r = client.post(f"{B}/{s}/session/quote-request", json=lead_body(), headers=eh(tok))
    assert r.status_code == 201
    lid = db.scalar(text("select id from embed_leads where organization_id = :o"), {"o": mfr_embed["org_id"]})
    org = mfr_embed["org_id"]
    roles = {}
    for role in ("designer", "viewer", "production", "customer"):
        e, p, _ = make_user(role, org_id=org)
        roles[role] = login(client, e, p)
    assert client.get("/api/leads", headers=roles["designer"]).status_code == 200
    for role in ("viewer", "production", "customer"):
        assert client.get("/api/leads", headers=roles[role]).status_code == 403, role
        assert client.get(f"/api/leads/{lid}", headers=roles[role]).status_code == 403, role
        assert client.patch(f"/api/leads/{lid}", json={"status": "closed"}, headers=roles[role]).status_code == 403, role
    # toinen organisaatio (valmistaja ja asiakas) ei näe
    for kind in ("manufacturer", "customer"):
        e, p, _ = make_user("owner", kind=kind)
        h = login(client, e, p)
        assert client.get(f"/api/leads/{lid}", headers=h).status_code in (403, 404)
        assert client.patch(f"/api/leads/{lid}", json={"status": "closed"}, headers=h).status_code in (403, 404)
        got = client.get("/api/leads", headers=h)
        assert got.status_code in (403, 200) and (got.status_code == 403 or got.json() == [])
    # audit ei sisällä yhteystietoja
    d = db.scalar(text("select string_agg(data::text, ' ') from audit_logs where action = 'embed.lead_create'"))
    assert "maija@example.test" not in (d or "") and "Maija" not in (d or "")


def test_lead_cross_session_token_cannot_reach_other_org(client, mfr_embed, nolimits):
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    e, p, _ = make_user("owner")
    h2 = login(client, e, p)
    s2 = slug()
    client.patch("/api/org/branding", json={"slug": s2}, headers=h2)
    client.patch("/api/org/embed", json={"enabled": True, "allowed_origins": [ORIGIN]}, headers=h2)
    r = client.post(f"{B}/{s2}/session/quote-request", json=lead_body(), headers=eh(tok))
    assert code(r) == "EMBED_SESSION_INVALID"


# ------------------------------------------------------------------ hakemisto

def test_directory_hides_unlisted_unpublished_and_customer_orgs(client, mfr_embed):
    s = mfr_embed["slug"]
    h = mfr_embed["h"]
    assert client.get(f"/api/public/manufacturers/{s}").status_code == 404           # ei opt-in
    client.patch("/api/org/marketplace-profile", json={"listed": True, "ships_to_countries": ["SE"]}, headers=h)
    assert client.get(f"/api/public/manufacturers/{s}").status_code == 200
    assert s in [m["slug"] for m in client.get("/api/public/manufacturers?country=SE&limit=100").json()]
    assert s not in [m["slug"] for m in client.get("/api/public/manufacturers?country=NO&limit=100").json()]
    client.patch("/api/org/marketplace-profile", json={"listed": False}, headers=h)
    assert client.get(f"/api/public/manufacturers/{s}").status_code == 404
    # asiakasorganisaatio ei pääse hakemistoon vaikka asettaisi profiilin suoraan kantaan
    e, p, org = make_user("owner", kind="customer")
    hc = login(client, e, p)
    sc = slug()
    client.patch("/api/org/branding", json={"slug": sc}, headers=hc)
    assert client.patch("/api/org/marketplace-profile", json={"listed": True}, headers=hc).status_code == 403


def test_directory_pagination_and_like_escaping(client):
    assert client.get("/api/public/manufacturers?limit=1000").status_code == 422
    assert client.get("/api/public/manufacturers?offset=-1").status_code == 422
    assert client.get("/api/public/manufacturers?country=F1").status_code == 422
    assert client.get("/api/public/manufacturers?language=xx").status_code == 422
    r = client.get("/api/public/manufacturers?q=%25")             # '%' ei toimi jokerina
    assert r.status_code == 200 and r.headers["x-total-count"] == "0"
    assert client.get("/api/public/manufacturers?q=" + "a" * 101).status_code == 422


# ------------------------------------------------------------------ maaprofiilit ja ALV

def test_vat_priority_and_bounds(client, mfr):
    from test_phase5 import mk_project, mk_quote
    h = mfr["h"]
    p = mk_project(client, h, country="DE")
    d = mk_quote(client, h, p["id"]).json()["data"]
    assert d["vat_source"] == "country_profile" and d["vat_pct"] == "19.00" and d["vat_status"] == "provisional"
    assert "VAT_RATE_PROVISIONAL" in d["warnings"]
    d2 = mk_quote(client, h, p["id"], vat_pct="7").json()["data"]
    assert d2["vat_source"] == "request" and "VAT_RATE_PROVISIONAL" not in d2["warnings"]
    for v in ("-5", "1000", "NaN", "Infinity", "24.999"):
        assert mk_quote(client, h, p["id"], vat_pct=v).status_code == 422, v
    for fx in ("0", "-1", "1e30", "NaN"):
        assert mk_quote(client, h, p["id"], display_currency="SEK", fx_rate=fx).status_code == 422, fx


# ------------------------------------------------------------------ nopeusrajat, DoS, ylläpito

@pytest.mark.xfail(strict=True, reason="SEC-045: kaikki frame-ancestors-haut (Next proxy -> API) tulevat samasta IP:stä; julkinen IP-raja (120/min) nääntyy yhden hyökkääjän slug-tulvasta -> kaikki upotukset fail closed")
def test_embed_config_not_starvable_by_shared_ip_quota(client, mfr_embed, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "PUBLIC_REQUESTS_PER_MINUTE_PER_IP", 30)
    s = mfr_embed["slug"]
    xff = {"X-Forwarded-For": "10.0.0.7"}                 # Next-palvelimen osoite (sama kaikille pyynnöille)
    for _ in range(40):                                    # hyökkääjän /embed/<satunnainen> -sivupyynnöt
        client.get(f"/api/public/orgs/{slug()}/embed", headers=xff)
    r = client.get(f"/api/public/orgs/{s}/embed", headers=xff)
    assert r.status_code == 200, r.status_code             # todellisuus: 429 -> proxy asettaa frame-ancestors 'none'


@pytest.mark.xfail(strict=True, reason="BUG-050: IP-rajat avaimena täysi IPv6-osoite; yksi /64-lohko ohittaa sessiorajan (10/h) ja kuluttaa organisaation päiväkiintiön")
def test_session_rate_limit_aggregates_ipv6_prefix(client, mfr_embed, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "EMBED_SESSIONS_PER_DAY_PER_ORG", 0)
    s = mfr_embed["slug"]
    res = [client.post(f"{B}/{s}/sessions", json={}, headers={"Origin": ORIGIN, "X-Forwarded-For": f"2001:db8:1:2::{i:x}"}).status_code
           for i in range(1, 16)]
    assert 429 in res, res


@pytest.mark.xfail(strict=True, reason="BUG-051: embed_cleanup-ajastettua työtä ei ole infra/-määrityksissä; vanhentuneet sessiot ja luonnosprojektit kertyvät rajatta")
def test_embed_cleanup_is_scheduled_in_infra():
    root = Path(__file__).resolve().parents[4]
    txt = "".join(p.read_text() for p in list((root / "infra").rglob("*.bicep")) + list((root / ".github").rglob("*.yml")))
    assert "embed_cleanup" in txt


def test_failed_calls_still_hit_minute_rate(client, mfr_embed, monkeypatch):
    from app.config import get_settings
    st = get_settings()
    monkeypatch.setattr(st, "EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION", 3)
    monkeypatch.setattr(st, "EMBED_SESSIONS_PER_HOUR_PER_IP", 0)
    monkeypatch.setattr(st, "PUBLIC_REQUESTS_PER_MINUTE_PER_IP", 0)
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    codes = [tool(client, s, tok, "create_building", {"width_mm": -1}).status_code for _ in range(5)]
    assert codes[:3] == [422, 422, 422] and codes[3] == 429


def test_xff_spoof_only_effective_without_trusted_proxy(client, mfr_embed, monkeypatch):
    """Dokumentoi: TRUSTED_PROXY_HOPS=1 luottaa XFF:n viimeiseen arvoon; ilman ingressiä (suora altistus) sessiorajan voi kiertää."""
    from app.config import get_settings
    st = get_settings()
    monkeypatch.setattr(st, "TRUSTED_PROXY_HOPS", 0)
    monkeypatch.setattr(st, "EMBED_SESSIONS_PER_HOUR_PER_IP", 2)
    monkeypatch.setattr(st, "EMBED_SESSIONS_PER_DAY_PER_ORG", 0)
    s = mfr_embed["slug"]
    res = [client.post(f"{B}/{s}/sessions", json={}, headers={"Origin": ORIGIN, "X-Forwarded-For": f"9.9.9.{i}"}).status_code for i in range(4)]
    assert res == [201, 201, 429, 429]

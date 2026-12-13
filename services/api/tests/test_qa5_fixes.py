"""Vaihe 5 QA-korjausten omat testit (docs/QA_PHASE5.md): SEC-042/043/046/048/049, BUG-050/052/053/054."""
from __future__ import annotations

import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import login, make_user  # noqa: E402
from test_phase5 import ORIGIN, ORIGIN2, code, eh, mfr, mfr_embed, slug, start_session  # noqa: E402,F401
from test_phase5 import PNG  # noqa: E402

B = "/api/public/embed"


def lead_body(**kw):
    return {"name": "Maija", "email": "maija@example.test", "consent": True, **kw}


@pytest.fixture()
def settings(monkeypatch):
    from app.config import get_settings
    st = get_settings()
    for k in ("PUBLIC_REQUESTS_PER_MINUTE_PER_IP", "EMBED_SESSIONS_PER_HOUR_PER_IP", "EMBED_API_REQUESTS_PER_MINUTE_PER_IP",
              "EMBED_LEADS_PER_HOUR_PER_IP", "EMBED_TOOL_CALLS_PER_MINUTE_PER_SESSION"):
        monkeypatch.setattr(st, k, 0)
    return st


# ------------------------------------------------------------------ SEC-042: verkkotunnuksen vahvistus

def test_domain_verification_flow(client, mfr, db, monkeypatch):
    from app.services import intl as isvc
    h = mfr["h"]
    d = f"dv{uuid.uuid4().hex[:8]}.example.fi"
    j = client.patch("/api/org/branding", json={"custom_domain": d}, headers=h).json()
    v = j["domain_verification"]
    assert v["status"] == "pending" and v["record_type"] == "TXT" and v["record_name"] == f"_lappilog-verify.{d}"
    assert v["record_value"].startswith("lappilog-verify=") and len(v["record_value"]) > 30
    # sama verkkotunnus uudelleen ei vaihda haastetta
    assert client.patch("/api/org/branding", json={"custom_domain": d}, headers=h).json()["domain_verification"] == v
    # DNS-tarkistus ei ole kytketty → 501
    monkeypatch.setattr(isvc, "txt_lookup", None)
    assert code(client.post("/api/org/branding/domain/verify", headers=h)) == "DOMAIN_VERIFICATION_UNAVAILABLE"
    # väärä TXT → ei vahvistettu
    monkeypatch.setattr(isvc, "txt_lookup", lambda name: ["lappilog-verify=wrong"])
    assert client.post("/api/org/branding/domain/verify", headers=h).json()["verified"] is False
    monkeypatch.setattr(isvc, "txt_lookup", lambda name: [f'"{v["record_value"]}"'])
    r = client.post("/api/org/branding/domain/verify", headers=h)
    assert r.status_code == 200 and r.json()["verified"] is True
    assert client.get("/api/org/branding", headers=h).json()["custom_domain_verified"] is True
    # toinen organisaatio ei saa vahvistettua verkkotunnusta
    e, p, _ = make_user("owner")
    h2 = login(client, e, p)
    assert code(client.patch("/api/org/branding", json={"custom_domain": d}, headers=h2)) == "DOMAIN_TAKEN"
    # vain omistaja
    e, p, _ = make_user("designer", org_id=mfr["org_id"])
    assert client.post("/api/org/branding/domain/verify", headers=login(client, e, p)).status_code == 403


def test_domain_verification_not_in_public_json(client, mfr_embed):
    s = mfr_embed["slug"]
    client.patch("/api/org/branding", json={"custom_domain": f"p{uuid.uuid4().hex[:6]}.example.fi", "published": True},
                 headers=mfr_embed["h"])
    assert "lappilog-verify" not in client.get(f"/api/public/orgs/{s}/branding").text


# ------------------------------------------------------------------ SEC-043: karenssi

def test_released_slug_is_quarantined_for_others_but_not_for_owner(client, mfr, db):
    h = mfr["h"]
    old, new = slug(), slug()
    assert client.patch("/api/org/branding", json={"slug": old}, headers=h).status_code == 200
    assert client.patch("/api/org/branding", json={"slug": new}, headers=h).status_code == 200
    e, p, _ = make_user("owner")
    h2 = login(client, e, p)
    assert code(client.patch("/api/org/branding", json={"slug": old}, headers=h2)) == "SLUG_TAKEN"
    # entinen omistaja saa takaisin
    assert client.patch("/api/org/branding", json={"slug": old}, headers=h).status_code == 200
    # karenssi päättyy → vapaa (new vapautui edellisessä vaihdossa)
    db.execute(text("update slug_reservations set reserved_until = now() - interval '1 day' where slug = :s"), {"s": new})
    db.commit()
    assert client.patch("/api/org/branding", json={"slug": new}, headers=h2).status_code == 200


def test_reserved_words_and_brand_name_control_chars(client, mfr):
    h = mfr["h"]
    for bad in ("static", "app", "www", "marketplace"):
        assert client.patch("/api/org/branding", json={"slug": bad}, headers=h).status_code == 422, bad
    for bad in ("Pankki‮Oy", "Nimi​", "A\u0000B", "x y", "﻿Nimi"):     # SEC-048
        assert client.patch("/api/org/branding", json={"brand_name": bad}, headers=h).status_code == 422, repr(bad)
    assert client.patch("/api/org/branding", json={"brand_name": "Lapin Hirsi Ääkköset"}, headers=h).status_code == 200


# ------------------------------------------------------------------ BUG-052 / BUG-054

def test_external_logo_url_rejected_but_null_allowed(client, mfr):
    h = mfr["h"]
    assert client.patch("/api/org/branding", json={"logo_url": "https://cdn.example.com/l.png"}, headers=h).status_code == 422
    assert client.patch("/api/org/branding", json={"logo_url": None}, headers=h).status_code == 200


def test_origin_default_port_normalized():
    from app import intl_validation as iv
    assert iv.check_origin("https://x.example.fi:443") == "https://x.example.fi"
    assert iv.check_origin("https://x.example.fi:8443") == "https://x.example.fi:8443"
    assert iv.check_origins(["https://x.example.fi:443", "https://x.example.fi"]) == ["https://x.example.fi"]


def test_embed_settings_store_normalized_origin(client, mfr_embed):
    r = client.patch("/api/org/embed", json={"allowed_origins": ["https://shop.example.com:443"]}, headers=mfr_embed["h"])
    assert r.status_code == 200 and r.json()["allowed_origins"] == ["https://shop.example.com"]


# ------------------------------------------------------------------ BUG-050

def test_ip_key_ipv6_prefix():
    from app.routers.auth import _ip_key
    assert _ip_key("2001:db8:1:2::1") == _ip_key("2001:db8:1:2:ffff::9") == "2001:db8:1:2::/64"
    assert _ip_key("2001:db8:1:3::1") != _ip_key("2001:db8:1:2::1")
    assert _ip_key("::ffff:1.2.3.4") == "1.2.3.4" and _ip_key("1.2.3.4") == "1.2.3.4" and _ip_key("unknown") == "unknown"


# ------------------------------------------------------------------ SEC-046: per-IP ja per-origin -kiintiöt

def test_one_ip_cannot_exhaust_org_daily_quota(client, mfr_embed, settings, monkeypatch):
    monkeypatch.setattr(settings, "EMBED_SESSIONS_PER_DAY_PER_ORG", 6)
    monkeypatch.setattr(settings, "EMBED_SESSIONS_PER_DAY_PER_IP_PER_ORG", 3)
    s = mfr_embed["slug"]
    hostile = [client.post(f"{B}/{s}/sessions", json={}, headers={"Origin": ORIGIN, "X-Forwarded-For": "7.7.7.7"}).status_code
               for _ in range(5)]
    assert hostile == [201, 201, 201, 429, 429]
    # aito kävijä toisesta osoitteesta pääsee läpi
    ok = client.post(f"{B}/{s}/sessions", json={}, headers={"Origin": ORIGIN, "X-Forwarded-For": "8.8.8.8"})
    assert ok.status_code == 201


def test_one_origin_cannot_exhaust_org_daily_quota(client, mfr_embed, settings, monkeypatch):
    s = mfr_embed["slug"]
    client.patch("/api/org/embed", json={"allowed_origins": [ORIGIN, ORIGIN2]}, headers=mfr_embed["h"])
    monkeypatch.setattr(settings, "EMBED_SESSIONS_PER_DAY_PER_ORG", 10)
    monkeypatch.setattr(settings, "EMBED_SESSIONS_PER_DAY_PER_ORIGIN", 2)
    monkeypatch.setattr(settings, "EMBED_SESSIONS_PER_DAY_PER_IP_PER_ORG", 0)
    codes = [client.post(f"{B}/{s}/sessions", json={}, headers={"Origin": ORIGIN, "X-Forwarded-For": f"5.5.5.{i}"}).status_code
             for i in range(4)]
    assert codes == [201, 201, 429, 429]
    assert client.post(f"{B}/{s}/sessions", json={}, headers={"Origin": ORIGIN2, "X-Forwarded-For": "5.5.6.1"}).status_code == 201


def test_lead_quota_per_ip_per_day(client, mfr_embed, settings, monkeypatch):
    monkeypatch.setattr(settings, "EMBED_LEADS_PER_DAY_PER_IP", 1)
    s = mfr_embed["slug"]
    xff = {"X-Forwarded-For": "6.6.6.6"}
    t1 = start_session(client, s).json()["session_token"]
    t2 = start_session(client, s).json()["session_token"]
    assert client.post(f"{B}/{s}/session/quote-request", json=lead_body(), headers={**eh(t1), **xff}).status_code == 201
    r = client.post(f"{B}/{s}/session/quote-request", json=lead_body(), headers={**eh(t2), **xff})
    assert r.status_code == 429 and code(r) == "EMBED_LIMIT"


def test_lead_quota_per_origin_per_day(client, mfr_embed, settings, monkeypatch):
    monkeypatch.setattr(settings, "EMBED_LEADS_PER_DAY_PER_ORIGIN", 1)
    monkeypatch.setattr(settings, "EMBED_LEADS_PER_DAY_PER_IP", 0)
    s = mfr_embed["slug"]
    t1 = start_session(client, s).json()["session_token"]
    t2 = start_session(client, s).json()["session_token"]
    assert client.post(f"{B}/{s}/session/quote-request", json=lead_body(), headers=eh(t1)).status_code == 201
    assert code(client.post(f"{B}/{s}/session/quote-request", json=lead_body(), headers=eh(t2))) == "EMBED_LIMIT"


# ------------------------------------------------------------------ BUG-053: työkalukutsut eivät kuluta julkista rajaa

def test_embed_tool_calls_do_not_consume_public_page_limit(client, mfr_embed, settings, monkeypatch):
    monkeypatch.setattr(settings, "PUBLIC_REQUESTS_PER_MINUTE_PER_IP", 5)
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    for _ in range(12):
        r = client.get(f"{B}/{s}/session", headers=eh(tok))
        assert r.status_code == 200
    # sivulataus (julkinen) on edelleen rajattu 5/min: session aloitus kulutti jo yhden
    codes = [client.get(f"/api/public/orgs/{s}/branding").status_code for _ in range(6)]
    assert 429 in codes


def test_embed_api_bucket_is_configurable(client, mfr_embed, settings, monkeypatch):
    monkeypatch.setattr(settings, "EMBED_API_REQUESTS_PER_MINUTE_PER_IP", 3)
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    codes = [client.get(f"{B}/{s}/session", headers=eh(tok)).status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


# ------------------------------------------------------------------ SEC-049: liidien elinkaari

def _lead(client, s, mfr_embed, **kw):
    tok = start_session(client, s).json()["session_token"]
    r = client.post(f"{B}/{s}/session/quote-request", json=lead_body(phone="+358 40 1234567", message="Viesti", **kw), headers=eh(tok))
    assert r.status_code == 201, r.text
    return r.json()


def test_owner_deletes_lead_personal_data(client, mfr_embed, settings, db):
    s = mfr_embed["slug"]
    _lead(client, s, mfr_embed)
    lid = db.scalar(text("select id from embed_leads where organization_id = :o"), {"o": mfr_embed["org_id"]})
    org = mfr_embed["org_id"]
    ed, pd, _ = make_user("designer", org_id=org)
    hd = login(client, ed, pd)
    assert client.delete(f"/api/leads/{lid}", headers=hd).status_code == 403           # vain owner
    r = client.delete(f"/api/leads/{lid}", headers=mfr_embed["h"])
    assert r.status_code == 200 and r.json()["anonymized"] is True
    j = client.get(f"/api/leads/{lid}", headers=mfr_embed["h"]).json()
    assert j["contact_name"] == "[poistettu]" and j["contact_phone"] is None and j["message"] is None
    assert "maija@example.test" not in str(j)
    assert client.delete(f"/api/leads/{lid}", headers=mfr_embed["h"]).status_code == 200          # idempotentti
    # toinen organisaatio ei voi poistaa
    e, p, _ = make_user("owner")
    assert client.delete(f"/api/leads/{lid}", headers=login(client, e, p)).status_code in (403, 404)
    n = db.scalar(text("select count(*) from audit_logs where action = 'lead.anonymize' and entity_id = :i"), {"i": str(lid)})
    assert n == 1


def test_lead_retention_anonymizes_old_leads(client, mfr_embed, settings, db, monkeypatch):
    from app import embed_cleanup
    s = mfr_embed["slug"]
    _lead(client, s, mfr_embed)
    _lead(client, s, mfr_embed)
    ids = db.scalars(text("select id from embed_leads where organization_id = :o order by created_at"), {"o": mfr_embed["org_id"]}).all()
    db.execute(text("update embed_leads set created_at = now() - interval '800 days' where id = :i"), {"i": ids[0]})
    db.commit()
    monkeypatch.setattr(settings, "LEAD_RETENTION_MONTHS", 24)
    sessions, leads = embed_cleanup.run(db)
    assert leads == 1
    rows = {str(r[0]): r for r in db.execute(text("select id, contact_email, anonymized_at from embed_leads where organization_id = :o"),
                                             {"o": mfr_embed["org_id"]})}
    assert rows[str(ids[0])][2] is not None and "maija" not in rows[str(ids[0])][1]
    assert rows[str(ids[1])][2] is None
    # säilytysaika 0 = ei automaattista
    monkeypatch.setattr(settings, "LEAD_RETENTION_MONTHS", 0)
    db.execute(text("update embed_leads set created_at = now() - interval '900 days' where id = :i"), {"i": ids[1]})
    db.commit()
    assert embed_cleanup.run(db)[1] == 0


def test_cleanup_purges_expired_sessions_in_batches(client, mfr_embed, settings, db):
    from app import embed_cleanup
    s = mfr_embed["slug"]
    for _ in range(3):
        start_session(client, s)
    db.execute(text("update embed_sessions set expires_at = now() - interval '3 hours' where organization_id = :o"), {"o": mfr_embed["org_id"]})
    db.commit()
    sessions, _ = embed_cleanup.run(db)
    assert sessions >= 3
    assert db.scalar(text("select count(*) from embed_sessions where organization_id = :o"), {"o": mfr_embed["org_id"]}) == 0


def test_ip_hash_is_salted_hmac(client, mfr_embed, settings, monkeypatch):
    from app.services.embed import hash_ip
    monkeypatch.setattr(settings, "EMBED_IP_HASH_SALT", "salt-a")
    a = hash_ip("1.2.3.4")
    monkeypatch.setattr(settings, "EMBED_IP_HASH_SALT", "salt-b")
    b = hash_ip("1.2.3.4")
    import hashlib
    assert a != b and len(a) == 64 and a != hashlib.sha256(b"embed-ip:1.2.3.4").hexdigest()
    # tuotannossa ilman suolaa ei tallenneta mitään
    monkeypatch.setattr(settings, "EMBED_IP_HASH_SALT", "")
    monkeypatch.setattr(settings, "APP_ENV", "production")
    assert hash_ip("1.2.3.4") is None


# ------------------------------------------------------------------ BUG-046/047: lisätapaukset

def test_embed_rejects_confirm_locked_and_replace_with_clear_error(client, mfr_embed, settings):
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    for a in ("confirm_locked", "confirm_replace"):
        r = client.post(f"{B}/{s}/session/tools/create_building", json={"width_mm": 6000, "depth_mm": 8000, a: True}, headers=eh(tok))
        assert r.status_code == 403 and code(r) == "ARG_NOT_ALLOWED", a


def test_failed_call_counter_persisted_and_success_still_counts(client, mfr_embed, settings, db, monkeypatch):
    monkeypatch.setattr(settings, "EMBED_TOOL_CALLS_PER_SESSION", 4)
    s = mfr_embed["slug"]
    tok = start_session(client, s).json()["session_token"]
    client.post(f"{B}/{s}/session/tools/create_building", json={"width_mm": -1}, headers=eh(tok))
    ok = client.post(f"{B}/{s}/session/tools/create_building", json={"width_mm": 6000, "depth_mm": 8000}, headers=eh(tok))
    assert ok.status_code == 200 and ok.json()["limits"]["tool_calls_used"] == 2

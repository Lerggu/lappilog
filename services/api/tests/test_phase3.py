"""Vaihe 3: asiakasportaali (kutsut, jaot), tarjouspyynnöt, tilaukset, toimitukset, hankintaluonnos, jälleenmyyjät.

Kattaa tilakoneet, roolit, luottamusrajat (D-011), kutsutokenin vanhenemisen/kertakäyttöisyyden ja PRODUCTION_BLOCKED (§14).
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from conftest import login, make_user

ACK = {"acknowledge_example_prices": True}
SECRET = "SISAINEN-HUOMAUTUS-EI-ASIAKKAALLE"
FORBIDDEN_KEYS = {"cost_cents", "unit_cost_eur", "margin_pct", "margin_cents", "margin_overridden", "general_margin_pct",
                  "internal_notes", "costs", "internal_lines", "internal_total_eur", "reviewed_by", "created_by",
                  "sent_by", "decided_by", "unit_price_eur"}


def P(pid):
    return f"/api/projects/{pid}"


def code(r):
    try:
        return r.json()["detail"]["code"]
    except Exception:
        return None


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


def assert_no_internal(r):
    assert r.status_code in (200, 201), r.text
    assert not (keys_in(r.json()) & FORBIDDEN_KEYS), keys_in(r.json()) & FORBIDDEN_KEYS
    assert SECRET not in r.text


def invite(client, h, **body):
    body.setdefault("email", f"k{uuid.uuid4().hex[:8]}@example.test")
    r = client.post("/api/invitations", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def accept(client, inv, password="salasana-pitka-1", **kw):
    r = client.post(f"/api/invite/{inv['token']}/accept", json={"password": password, **kw})
    return r


def accepted_customer(client, h, **inv_body):
    inv = invite(client, h, **inv_body)
    r = accept(client, inv)
    assert r.status_code == 201, r.text
    return inv, r.json(), {"Authorization": f"Bearer {r.json()['token']}"}


def new_project(client, h, name="Testi §17"):
    r = client.post("/api/projects", json={"name": name, "template": "test_building"}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def sent_quotation(client, h, pid, send_to=None, **body):
    """send_to: asiakasorganisaatio (BUG-023), pakollinen vain jos projekti on jaettu usealle."""
    r = client.post(P(pid) + "/quotations", json={"internal_notes": SECRET, **body}, headers=h)
    assert r.status_code == 201, r.text
    qid = r.json()["id"]
    assert client.post(f"{P(pid)}/quotations/{qid}/review", headers=h).status_code == 200
    assert client.post(f"{P(pid)}/quotations/{qid}/send", json={"customer_org_id": send_to} if send_to else {},
                       headers=h).status_code == 200
    return qid


@pytest.fixture()
def mfr(client):
    email, pw, org = make_user("owner")
    return {"h": login(client, email, pw), "org_id": org, "email": email, "pw": pw}


@pytest.fixture()
def designer(client, mfr):
    email, pw, _ = make_user("designer", org_id=mfr["org_id"])
    return login(client, email, pw)


@pytest.fixture()
def unblocked(monkeypatch):
    """Simuloi vahvistettu tuotantodata: kirjasto on oikeasti aina production_blocked (simuloidut arvot)."""
    from app.services import sales
    monkeypatch.setattr(sales, "production_reasons", lambda db, project: [])


# ------------------------------------------------------------------ kutsut

def test_invitation_token_hashed_single_use_and_login(client, mfr, db):
    inv = invite(client, mfr["h"], name="Asiakas Testi")
    assert inv["status"] == "pending" and inv["link"].endswith("/invite/" + inv["token"])
    from app.db.models import PortalInvitation
    row = db.scalar(select(PortalInvitation).where(PortalInvitation.id == uuid.UUID(inv["id"])))
    assert row.token_hash != inv["token"] and len(row.token_hash) == 64 and inv["token"] not in json.dumps(row.__dict__, default=str)
    assert "token" not in client.get("/api/invitations", headers=mfr["h"]).json()[0]
    pre = client.get(f"/api/invite/{inv['token']}")
    assert pre.status_code == 200 and pre.json()["email"] == inv["email"] and "token" not in pre.json()
    assert client.post(f"/api/invite/{inv['token']}/accept", json={"password": "lyhyt"}).status_code == 422
    r = accept(client, inv)
    assert r.status_code == 201
    body = r.json()
    assert body["role"] == "customer" and body["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"}).json()
    assert me["role"] == "customer" and me["user"]["email"] == inv["email"]
    assert client.post("/api/auth/login", json={"email": inv["email"], "password": "salasana-pitka-1"}).status_code == 200
    r2 = accept(client, inv)                                    # kertakäyttöinen
    assert r2.status_code == 410 and code(r2) == "INVITATION_USED"
    assert client.get(f"/api/invite/{inv['token']}").status_code == 410
    assert client.get("/api/invitations?status=accepted", headers=mfr["h"]).json()[0]["created_org_id"] == \
        body["organization"]["id"]
    from app.db.models import Organization
    assert db.get(Organization, uuid.UUID(body["organization"]["id"])).kind == "customer"


def test_invitation_expiry_revoke_unknown_and_email_in_use(client, mfr, db):
    from app.db import SessionLocal
    from app.db.models import PortalInvitation
    inv = invite(client, mfr["h"], expires_days=1)
    s = SessionLocal()
    s.execute(text("update portal_invitations set expires_at = now() - interval '1 minute' where id = :i"), {"i": inv["id"]})
    s.commit()
    s.close()
    r = accept(client, inv)
    assert r.status_code == 410 and code(r) == "INVITATION_EXPIRED"
    assert client.get("/api/invitations?status=expired", headers=mfr["h"]).json()[0]["id"] == inv["id"]
    inv2 = invite(client, mfr["h"])
    d = client.delete(f"/api/invitations/{inv2['id']}", headers=mfr["h"])
    assert d.status_code == 200 and d.json()["status"] == "revoked"
    r = accept(client, inv2)
    assert r.status_code == 410 and code(r) == "INVITATION_REVOKED"
    assert client.delete(f"/api/invitations/{inv2['id']}", headers=mfr["h"]).status_code == 409
    assert client.post("/api/invite/" + "x" * 43 + "/accept", json={"password": "salasana-pitka-1"}).status_code == 404
    assert client.get("/api/invite/lyhyt").status_code == 404
    # SEC-035: kutsun luonti on yhtenäinen (ei EMAIL_IN_USE); olemassa olevan tilin hyväksyntä vaatii tilin salasanan
    other = invite(client, mfr["h"], email=mfr["email"])
    r = accept(client, other)                                       # väärä salasana → yleinen 401, ei tilitietoa
    assert r.status_code == 401 and code(r) == "INVITATION_CANNOT_ACCEPT"
    r = accept(client, other, password=mfr["pw"])                   # oikea salasana, mutta tili on jo organisaatiossa
    assert r.status_code == 409 and code(r) == "ACCOUNT_IN_ORGANIZATION"
    assert client.get(f"/api/invite/{other['token']}").status_code == 200       # kutsu ei kulunut
    # uusi kutsu samalle osoitteelle mitätöi edellisen avoimen
    a = invite(client, mfr["h"], email="sama@example.test")
    b = invite(client, mfr["h"], email="sama@example.test")
    assert accept(client, a).status_code == 410 and accept(client, b).status_code == 201


def test_invitation_roles_and_limits(client, mfr, designer, monkeypatch):
    # viewer ei voi kutsua; customer-org ei voi kutsua; reseller-kutsu vain valmistajan owner
    email, pw, _ = make_user("viewer", org_id=mfr["org_id"])
    assert client.post("/api/invitations", json={"email": "a@example.test"}, headers=login(client, email, pw)).status_code == 403
    r = client.post("/api/invitations", json={"email": "r@example.test", "purpose": "reseller", "organization_name": "R Oy",
                                              "commission_pct": "5"}, headers=designer)
    assert r.status_code == 403
    cemail, cpw, _ = make_user("owner", kind="customer")
    assert client.post("/api/invitations", json={"email": "a@example.test"}, headers=login(client, cemail, cpw)).status_code == 403
    assert client.post("/api/invitations", json={"email": "ei-sahkoposti"}, headers=mfr["h"]).status_code == 422
    assert client.post("/api/invitations", json={"email": "a@example.test", "expires_days": 31}, headers=mfr["h"]).status_code == 422
    assert client.post("/api/invitations", json={"email": "a@example.test", "project_id": str(uuid.uuid4())},
                       headers=mfr["h"]).status_code == 404
    assert client.post("/api/invitations", json={"email": "a@example.test", "kind": "organization"},
                       headers=mfr["h"]).status_code == 422                       # organization_name puuttuu
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "INVITATIONS_PER_HOUR_PER_ORG", 2)
    invite(client, mfr["h"])
    invite(client, mfr["h"])
    r = client.post("/api/invitations", json={"email": "c@example.test"}, headers=mfr["h"])
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_invite_accept_failures_rate_limited(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "INVITE_ACCEPT_MAX_FAILURES_PER_IP", 3)
    for _ in range(3):
        assert client.post("/api/invite/" + "y" * 43 + "/accept", json={"password": "salasana-pitka-1"}).status_code == 404
    r = client.post("/api/invite/" + "y" * 43 + "/accept", json={"password": "salasana-pitka-1"})
    assert r.status_code == 429 and code(r) == "INVITE_LOCKED"


def test_invitations_pagination_and_isolation(client, mfr):
    for _ in range(3):
        invite(client, mfr["h"])
    r = client.get("/api/invitations?limit=2", headers=mfr["h"])
    assert len(r.json()) == 2 and r.headers["X-Total-Count"] == "3"
    assert len(client.get("/api/invitations?limit=2&offset=2", headers=mfr["h"]).json()) == 1
    assert client.get("/api/invitations?limit=500", headers=mfr["h"]).status_code == 422
    e2, p2, _ = make_user("owner")
    h2 = login(client, e2, p2)
    assert client.get("/api/invitations", headers=h2).json() == []
    first = client.get("/api/invitations", headers=mfr["h"]).json()[0]["id"]
    assert client.delete(f"/api/invitations/{first}", headers=h2).status_code == 404


# ------------------------------------------------------------------ portaali: jako, luottamusraja, päätös

def test_portal_isolation_and_trust_boundary(client, mfr):
    pid = new_project(client, mfr["h"])
    hidden = new_project(client, mfr["h"], "Ei jaettu")
    inv, body, ch = accepted_customer(client, mfr["h"], project_id=pid)
    org = body["organization"]["id"]
    lst = client.get("/api/portal/projects", headers=ch)
    assert [p["id"] for p in lst.json()] == [pid] and lst.headers["X-Total-Count"] == "1"
    assert lst.json()[0]["quotations_count"] == 0
    d = client.get(f"/api/portal/projects/{pid}", headers=ch)
    assert d.status_code == 200 and d.json()["spec"] and d.json()["access"] == "customer"
    assert client.get(f"/api/portal/projects/{pid}/model", headers=ch).status_code == 200
    assert client.get(f"/api/portal/projects/{hidden}", headers=ch).status_code == 404
    # asiakas ei pääse henkilökunnan reiteille
    for path in (f"/api/projects/{pid}", f"/api/projects/{pid}/materials", f"/api/projects/{pid}/events",
                 f"/api/projects/{pid}/versions", f"/api/projects/{pid}/quotations", f"/api/projects/{pid}/purchase-orders"):
        assert client.get(path, headers=ch).status_code == 404, path
    assert client.get("/api/projects", headers=ch).json() == []
    assert client.post("/api/projects", json={"name": "x"}, headers=ch).status_code == 403
    assert client.post(f"{P(pid)}/tools/set_roof_pitch", json={"pitch_deg": 20}, headers=ch).status_code in (403, 404)
    # toinen asiakas ei näe ensimmäisen jakoa
    _, _, ch2 = accepted_customer(client, mfr["h"])
    assert client.get("/api/portal/projects", headers=ch2).json() == []
    assert client.get(f"/api/portal/projects/{pid}", headers=ch2).status_code == 404
    # tarjous: luonnos/tarkastettu ei näy, lähetetty näkyy asiakasversiona ilman sisäisiä kenttiä
    r = client.post(P(pid) + "/quotations", json={"internal_notes": SECRET, "margin_pct": "22"}, headers=mfr["h"])
    qid = r.json()["id"]
    assert client.get(f"/api/portal/projects/{pid}/quotations", headers=ch).json() == []
    assert client.get(f"/api/portal/projects/{pid}/quotations/{qid}", headers=ch).status_code == 404
    client.post(f"{P(pid)}/quotations/{qid}/review", headers=mfr["h"])
    assert client.get(f"/api/portal/projects/{pid}/quotations/{qid}", headers=ch).status_code == 404
    client.post(f"{P(pid)}/quotations/{qid}/send", headers=mfr["h"])
    one = client.get(f"/api/portal/projects/{pid}/quotations/{qid}", headers=ch)
    assert_no_internal(one)
    assert one.json()["variant"] == "customer" and one.json()["status"] == "sent"
    lst = client.get(f"/api/portal/projects/{pid}/quotations", headers=ch)
    assert_no_internal(lst) and len(lst.json()) == 1 and lst.headers["X-Total-Count"] == "1"
    assert client.get(f"/api/portal/projects/{pid}/quotations/{qid}/pdf", headers=ch).headers["content-type"] == "application/pdf"
    assert client.get("/api/portal/projects", headers=ch).json()[0]["quotations_count"] == 1
    assert client.get(f"/api/portal/projects/{pid}/quotations/{qid}", headers=ch2).status_code == 404
    # sisäinen variantti ei ole saatavilla
    assert client.get(f"/api/portal/projects/{pid}/quotations/{qid}?variant=internal", headers=ch).status_code == 200  # parametri ohitetaan
    assert_no_internal(client.get(f"/api/portal/projects/{pid}/quotations/{qid}?variant=internal", headers=ch))
    # jaon peruutus sulkee pääsyn
    sh = client.get(f"{P(pid)}/shares", headers=mfr["h"]).json()
    assert len(sh) == 1 and sh[0]["customer_org_id"] == org
    assert client.delete(f"{P(pid)}/shares/{sh[0]['id']}", headers=mfr["h"]).status_code == 200
    assert client.get(f"/api/portal/projects/{pid}", headers=ch).status_code == 404
    assert client.delete(f"{P(pid)}/shares/{sh[0]['id']}", headers=mfr["h"]).status_code == 404
    # uudelleenjako
    assert client.post(f"{P(pid)}/shares", json={"customer_org_id": org}, headers=mfr["h"]).status_code == 201
    assert client.get(f"/api/portal/projects/{pid}", headers=ch).status_code == 200
    # ei-linkattu org ei ole jaettavissa
    other_org = make_user("owner", kind="customer")[2]
    assert client.post(f"{P(pid)}/shares", json={"customer_org_id": str(other_org)}, headers=mfr["h"]).status_code == 404


def test_customer_decides_quotation(client, mfr, db):
    pid = new_project(client, mfr["h"])
    _, body, ch = accepted_customer(client, mfr["h"], project_id=pid)
    org_id = uuid.UUID(body["organization"]["id"])
    qid = sent_quotation(client, mfr["h"], pid)
    base = f"/api/portal/projects/{pid}/quotations/{qid}"
    # katselija-rooli samassa asiakasorganisaatiossa ei voi päättää
    e, p, _ = make_user("viewer", org_id=org_id)
    vh = login(client, e, p)
    assert client.get(base, headers=vh).status_code == 200
    assert client.post(base + "/accept", json=ACK, headers=vh).status_code == 403
    assert client.post(f"/api/portal/projects/{pid}/comments", json={"body": "hei"}, headers=vh).status_code == 403
    # esimerkkihintakuittaus vaaditaan edelleen
    r = client.post(base + "/accept", json={}, headers=ch)
    assert r.status_code == 409 and code(r) == "EXAMPLE_PRICES"
    r = client.post(base + "/accept", json={"acknowledge_example_prices": True, "note": "Hyväksytty"}, headers=ch)
    assert r.status_code == 200, r.text
    assert_no_internal(r)
    assert r.json()["status"] == "accepted" and r.json()["decided_via"] == "customer"
    # toinen päätös estetty
    assert code(client.post(base + "/reject", json={}, headers=ch)) == "INVALID_STATE"
    # henkilökunnan näkymä: decided_via + audit
    v = client.get(f"{P(pid)}/quotations/{qid}", headers=mfr["h"]).json()
    assert v["status"] == "accepted" and v["decided_via"] == "customer" and v["decision_note"] == "Hyväksytty"
    from app.db.models import AuditLog
    rows = db.scalars(select(AuditLog).where(AuditLog.entity_id == qid, AuditLog.action.in_(
        ["quotation.accept", "quotation.portal_decision"])).order_by(AuditLog.id)).all()
    assert [r.action for r in rows] == ["quotation.accept", "quotation.portal_decision"]
    assert rows[0].data["via"] == "customer" and rows[1].data["actor_org_id"] == str(org_id)
    assert str(rows[0].organization_id) == str(mfr["org_id"])


def test_customer_reject_and_stale(client, mfr):
    pid = new_project(client, mfr["h"])
    _, _, ch = accepted_customer(client, mfr["h"], project_id=pid)
    q1 = sent_quotation(client, mfr["h"], pid)
    r = client.post(f"/api/portal/projects/{pid}/quotations/{q1}/reject", json={"note": "Liian kallis"}, headers=ch)
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    q2 = sent_quotation(client, mfr["h"], pid)
    assert client.post(f"{P(pid)}/tools/set_roof_pitch", json={"pitch_deg": 22}, headers=mfr["h"]).status_code == 200
    r = client.post(f"/api/portal/projects/{pid}/quotations/{q2}/accept", json=ACK, headers=ch)
    assert r.status_code == 409 and code(r) == "STALE"


def test_comments_thread(client, mfr, designer):
    pid = new_project(client, mfr["h"])
    _, _, ch = accepted_customer(client, mfr["h"], project_id=pid)
    r = client.post(f"/api/portal/projects/{pid}/comments", json={"body": "  Voisiko ikkunaa siirtää?  "}, headers=ch)
    assert r.status_code == 201 and r.json()["author_kind"] == "customer" and r.json()["body"] == "Voisiko ikkunaa siirtää?"
    assert client.post(f"/api/portal/projects/{pid}/comments", json={"body": "   "}, headers=ch).status_code == 422
    assert client.post(f"{P(pid)}/comments", json={"body": "Kyllä, siirretään."}, headers=designer).status_code == 201
    both = client.get(f"/api/portal/projects/{pid}/comments", headers=ch)
    assert [c["author_kind"] for c in both.json()] == ["customer", "staff"] and both.headers["X-Total-Count"] == "2"
    assert len(client.get(f"{P(pid)}/comments?limit=1", headers=mfr["h"]).json()) == 1
    _, _, ch2 = accepted_customer(client, mfr["h"])
    assert client.get(f"/api/portal/projects/{pid}/comments", headers=ch2).status_code == 404
    assert client.post(f"/api/portal/projects/{pid}/comments", json={"body": "x"}, headers=ch2).status_code == 404
    assert client.post(f"{P(pid)}/comments", json={"body": "x"}, headers=ch).status_code == 403   # ei henkilökunnan reitti


# ------------------------------------------------------------------ tarjouspyyntö (kuluttaja) → tarjous → tilaus

def consumer(client):
    e, p, org = make_user("owner", kind="customer")
    return login(client, e, p), org


def test_quote_request_flow_and_order_lifecycle(client, mfr, designer, unblocked, db):
    ch, corg = consumer(client)
    src = new_project(client, ch, "Kuluttajan mökki")
    # valmistaja ei vielä ota vastaan pyyntöjä → 404 (ei paljasteta)
    assert client.get("/api/manufacturers", headers=ch).json() == []
    r = client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(mfr["org_id"])}, headers=ch)
    assert r.status_code == 404
    assert client.patch("/api/org/settings", json={"accepts_quote_requests": True}, headers=designer).status_code == 403
    assert client.patch("/api/org/settings", json={"accepts_quote_requests": True}, headers=mfr["h"]).status_code == 200
    assert [m["id"] for m in client.get("/api/manufacturers", headers=ch).json()] == [str(mfr["org_id"])]
    assert client.get("/api/manufacturers", headers=mfr["h"]).status_code == 403
    r = client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(mfr["org_id"]),
                                                 "message": "Haluaisin tarjouksen."}, headers=ch)
    assert r.status_code == 201, r.text
    qr = r.json()
    assert qr["status"] == "new" and qr["number"].startswith("TPY-") and qr["manufacturer"]["id"] == str(mfr["org_id"])
    assert qr["project_id"] != src                                   # kopio valmistajan organisaatiossa
    assert code(client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(mfr["org_id"])},
                            headers=ch)) == "ALREADY_REQUESTED"
    # valmistajan jono
    q = client.get("/api/quote-requests", headers=mfr["h"])
    assert q.headers["X-Total-Count"] == "1" and q.json()[0]["id"] == qr["id"]
    assert q.json()[0]["requester_organization"] and q.json()[0]["message"] == "Haluaisin tarjouksen."
    assert client.get("/api/quote-requests?status=closed", headers=mfr["h"]).json() == []
    # pyytäjä ei näe valmistajan jonoa eikä toisen pyytäjä toisen pyyntöjä
    ch_other, _ = consumer(client)
    assert client.get("/api/quote-requests", headers=ch_other).json() == []
    assert client.get(f"/api/quote-requests/{qr['id']}", headers=ch_other).status_code == 404
    assert client.get(f"/api/quote-requests/{qr['id']}", headers=ch).status_code == 200
    # valmistaja: käsittelyyn
    assert client.post(f"/api/quote-requests/{qr['id']}/start", headers=ch).status_code == 403
    s = client.post(f"/api/quote-requests/{qr['id']}/start", headers=designer)
    assert s.status_code == 200 and s.json()["status"] == "in_progress"
    assert code(client.post(f"/api/quote-requests/{qr['id']}/start", headers=designer)) == "INVALID_STATE"
    # tarjous kopioon → send → quoted
    mpid = qr["project_id"]
    qid = sent_quotation(client, mfr["h"], mpid)
    d = client.get(f"/api/quote-requests/{qr['id']}", headers=mfr["h"]).json()
    assert d["status"] == "quoted" and d["quotation_id"] == qid
    mine = client.get(f"/api/quote-requests/{qr['id']}", headers=ch)
    assert_no_internal(mine)
    assert mine.json()["quotation"]["id"] == qid
    # pyytäjä näkee kopion portaalissa ja hyväksyy itse
    assert [p["id"] for p in client.get("/api/portal/projects", headers=ch).json()] == [mpid]
    r = client.post(f"/api/portal/projects/{mpid}/quotations/{qid}/accept", json=ACK, headers=ch)
    assert r.status_code == 200 and r.json()["decided_via"] == "customer"
    closed = client.get(f"/api/quote-requests/{qr['id']}", headers=mfr["h"]).json()
    assert closed["status"] == "closed" and closed["closed_reason"] == "accepted"
    assert code(client.post(f"/api/quote-requests/{qr['id']}/close", json={}, headers=designer)) == "INVALID_STATE"

    # --- tilaus ---
    assert client.post(f"{P(mpid)}/quotations/{qid}/order", json={}, headers=ch).status_code in (403, 404)
    o = client.post(f"{P(mpid)}/quotations/{qid}/order", json={"delivery_address": {"katu": "Mökkitie 1", "kaupunki": "Rovaniemi"}},
                    headers=designer)
    assert o.status_code == 201, o.text
    order = o.json()
    assert order["status"] == "draft" and order["number"].startswith("TLK-") and order["net_cents"] > 0
    assert order["gross_cents"] == order["net_cents"] + order["vat_cents"]
    assert order["reseller"] is None and order["commission_cents"] == 0
    oid = order["id"]
    assert code(client.post(f"{P(mpid)}/quotations/{qid}/order", json={}, headers=designer)) == "ORDER_EXISTS"
    # draft ei näy asiakkaalle
    assert client.get("/api/orders", headers=ch).json() == []
    assert client.get(f"/api/orders/{oid}", headers=ch).status_code == 404
    # vain owner vahvistaa
    assert client.post(f"/api/orders/{oid}/confirm", json={}, headers=designer).status_code == 403
    assert code(client.post(f"/api/orders/{oid}/start-work", headers=mfr["h"])) == "INVALID_STATE"
    assert code(client.post(f"/api/orders/{oid}/confirm", json={}, headers=mfr["h"])) == "EXAMPLE_PRICES"
    c = client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=mfr["h"])
    assert c.status_code == 200 and c.json()["status"] == "confirmed"
    # asiakas näkee vahvistetun tilauksen asiakasnäkymänä
    cl = client.get("/api/orders", headers=ch)
    assert cl.status_code == 200 and cl.json()[0]["id"] == oid and cl.headers["X-Total-Count"] == "1"
    cust = client.get(f"/api/orders/{oid}", headers=ch)
    assert_no_internal(cust)
    assert not ({"commission_cents", "commission_pct", "reseller", "spec_hash", "purchase_order_id", "production_blockers"}
                & keys_in(cust.json()))
    assert client.get(f"/api/orders/{oid}", headers=ch_other).status_code == 404
    # toimitus
    assert client.post(f"/api/orders/{oid}/shipments", json={"planned_date": "2999-01-01"}, headers=mfr["h"]).status_code == 422
    sh = client.post(f"/api/orders/{oid}/shipments", json={"planned_date": (datetime.now().date() + timedelta(days=30)).isoformat()},
                     headers=designer)
    assert sh.status_code == 201 and sh.json()["status"] == "planned"
    assert sh.json()["delivery_address"]["kaupunki"] == "Rovaniemi"      # oletus tilauksen osoite
    sid = sh.json()["id"]
    assert code(client.post(f"/api/orders/{oid}/shipments/{sid}/deliver", headers=designer)) == "INVALID_STATE"
    assert client.patch(f"/api/orders/{oid}/shipments/{sid}", json={"tracking_note": "Rahtiauto"}, headers=designer).status_code == 200
    assert client.post(f"/api/orders/{oid}/shipments/{sid}/dispatch", json={"note": "Lähti"}, headers=designer).json()["status"] == "dispatched"
    # tuotantoon, toimitettu, valmis
    assert client.post(f"/api/orders/{oid}/start-work", json={}, headers=mfr["h"]).json()["status"] == "in_production"
    assert client.post(f"/api/orders/{oid}/shipments/{sid}/deliver", headers=designer).json()["status"] == "delivered"
    assert code(client.post(f"/api/orders/{oid}/complete", json={}, headers=mfr["h"])) == "INVALID_STATE"
    assert client.post(f"/api/orders/{oid}/mark-delivered", json={}, headers=mfr["h"]).json()["status"] == "delivered"
    done = client.post(f"/api/orders/{oid}/complete", json={}, headers=mfr["h"])
    assert done.json()["status"] == "completed"
    assert code(client.post(f"/api/orders/{oid}/cancel", json={"note": "myöhäistä"}, headers=mfr["h"])) == "INVALID_STATE"
    # historia asiakkaalle
    hist = client.get(f"/api/orders/{oid}", headers=ch).json()
    assert [e["to_status"] for e in hist["events"]] == ["draft", "confirmed", "in_production", "delivered", "completed"]
    assert hist["shipments"][0]["status"] == "delivered"
    assert [e["to_status"] for e in hist["shipments"][0]["events"]] == ["planned", "planned", "dispatched", "delivered"]
    assert len(client.get(f"/api/orders/{oid}/shipments", headers=ch).json()) == 1
    # audit kattaa siirrot
    from app.db.models import AuditLog
    acts = [r.action for r in db.scalars(select(AuditLog).where(AuditLog.entity_id == oid).order_by(AuditLog.id))]
    assert acts == ["order.create", "order.confirm", "order.start_production", "order.mark_delivered", "order.complete"]
    qacts = [r.action for r in db.scalars(select(AuditLog).where(AuditLog.entity_id == qr["id"]).order_by(AuditLog.id))]
    assert qacts == ["quote_request.create", "quote_request.start", "quote_request.quoted", "quote_request.close"]


def test_order_blocked_stale_cancel_and_roles(client, mfr, designer, monkeypatch):
    pid = new_project(client, mfr["h"])
    qid = sent_quotation(client, mfr["h"], pid)
    # tilaus vaatii hyväksytyn tarjouksen
    assert code(client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=mfr["h"])) == "INVALID_STATE"
    assert client.post(f"{P(pid)}/quotations/{qid}/accept", json=ACK, headers=mfr["h"]).status_code == 200
    assert client.get(f"{P(pid)}/quotations/{qid}", headers=mfr["h"]).json()["decided_via"] == "staff"
    o = client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=designer).json()
    oid = o["id"]
    # luonnostilaus sallittu mutta production_blocked estää vahvistuksen (§14): 409 + syyt
    assert o["production_blocked"] is True and o["production_blockers"]
    r = client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=mfr["h"])
    assert r.status_code == 409 and code(r) == "PRODUCTION_BLOCKED"
    reasons = r.json()["detail"]["details"]["reasons"]
    assert reasons and {"code", "severity", "message"} <= set(reasons[0])
    assert client.get(f"/api/orders/{oid}", headers=mfr["h"]).json()["status"] == "draft"
    from app.db.models import AuditLog
    from app.db import SessionLocal
    s = SessionLocal()
    assert s.scalar(select(AuditLog.id).where(AuditLog.entity_id == oid, AuditLog.action == "order.confirm.refused")) is not None
    s.close()
    assert code(client.post(f"/api/orders/{oid}/start-work", json={}, headers=mfr["h"])) == "INVALID_STATE"
    # vanhentuminen: suunnitelma muuttuu tarjouksen jälkeen → STALE ennen estotarkistusta
    assert client.post(f"{P(pid)}/tools/set_roof_pitch", json={"pitch_deg": 25}, headers=mfr["h"]).status_code == 200
    assert code(client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=mfr["h"])) == "STALE"
    # peruutus: syy pakollinen, designer ei voi
    assert client.post(f"/api/orders/{oid}/cancel", json={}, headers=mfr["h"]).status_code == 422
    assert client.post(f"/api/orders/{oid}/cancel", json={"note": "Asiakas perui"}, headers=designer).status_code == 403
    c = client.post(f"/api/orders/{oid}/cancel", json={"note": "Asiakas perui"}, headers=mfr["h"])
    assert c.json()["status"] == "cancelled" and c.json()["cancel_reason"] == "Asiakas perui"
    # peruttu ei estä uutta tilausta samasta tarjouksesta
    assert client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=mfr["h"]).status_code == 201
    # projektia ei voi poistaa, kun sillä on tilauksia
    assert code(client.delete(P(pid), headers=mfr["h"])) == "PROJECT_HAS_ORDERS"
    # viewer ei näe provisiota/sisäisiä
    e, p, _ = make_user("viewer", org_id=mfr["org_id"])
    v = client.get("/api/orders", headers=login(client, e, p))
    assert v.status_code == 200 and not ({"commission_cents", "reseller", "spec_hash"} & keys_in(v.json()))
    # eri organisaatio ei pääse tilaukseen
    e2, p2, _ = make_user("owner")
    assert client.get(f"/api/orders/{oid}", headers=login(client, e2, p2)).status_code == 404
    assert client.post(f"/api/orders/{oid}/cancel", json={"note": "xxx"}, headers=login(client, e2, p2)).status_code == 404


def test_cancel_cancels_open_shipments_and_shipments_need_confirmed(client, mfr, unblocked):
    pid = new_project(client, mfr["h"])
    qid = sent_quotation(client, mfr["h"], pid)
    client.post(f"{P(pid)}/quotations/{qid}/accept", json=ACK, headers=mfr["h"])
    oid = client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=mfr["h"]).json()["id"]
    assert code(client.post(f"/api/orders/{oid}/shipments", json={}, headers=mfr["h"])) == "INVALID_STATE"
    assert client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=mfr["h"]).status_code == 200
    sid = client.post(f"/api/orders/{oid}/shipments", json={}, headers=mfr["h"]).json()["id"]
    assert client.post(f"/api/orders/{oid}/cancel", json={"note": "Peruttu"}, headers=mfr["h"]).json()["status"] == "cancelled"
    shs = client.get(f"/api/orders/{oid}/shipments", headers=mfr["h"]).json()
    assert shs[0]["id"] == sid and shs[0]["status"] == "cancelled"
    assert code(client.post(f"/api/orders/{oid}/shipments/{sid}/dispatch", headers=mfr["h"])) == "INVALID_STATE"
    assert client.get(f"/api/orders/{oid}/shipments/{uuid.uuid4()}", headers=mfr["h"]).status_code in (404, 405)


def test_purchase_order_draft_from_order_never_sent(client, mfr, designer, unblocked):
    pid = new_project(client, mfr["h"])
    qid = sent_quotation(client, mfr["h"], pid)
    client.post(f"{P(pid)}/quotations/{qid}/accept", json=ACK, headers=mfr["h"])
    oid = client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=mfr["h"]).json()["id"]
    r = client.post(f"/api/orders/{oid}/purchase-order-draft", json={"delivery_address": "Tehdastie 1, Rovaniemi",
                                                                     "notes": "Kiireetön"}, headers=designer)
    assert r.status_code == 201, r.text
    po = r.json()
    assert po["status"] == "draft" and po["sent"] is False and po["number"].startswith("TIL-")
    assert client.get(f"/api/orders/{oid}", headers=mfr["h"]).json()["purchase_order_id"] == po["purchase_order_id"]
    assert code(client.post(f"/api/orders/{oid}/purchase-order-draft", json={}, headers=designer)) == "PURCHASE_ORDER_EXISTS"
    pos = client.get(f"{P(pid)}/purchase-orders", headers=mfr["h"]).json()
    assert pos[0]["sent"] is False
    # lähetetyksi merkintä: vain owner, vain approved-tilasta, ei lähetystä
    pid_po = po["purchase_order_id"]
    assert client.post(f"/api/purchase-orders/{pid_po}/mark-sent", headers=designer).status_code == 403
    assert code(client.post(f"/api/purchase-orders/{pid_po}/mark-sent", headers=mfr["h"])) == "INVALID_STATE"
    assert client.post(f"/api/purchase-orders/{pid_po}/approve", headers=mfr["h"]).status_code == 200
    assert client.get(f"{P(pid)}/purchase-orders", headers=mfr["h"]).json()[0]["sent"] is False
    m = client.post(f"/api/purchase-orders/{pid_po}/mark-sent", headers=mfr["h"])
    assert m.status_code == 200 and m.json()["status"] == "sent" and m.json()["sent"] is True and m.json()["sent_at"]
    assert code(client.post(f"/api/purchase-orders/{pid_po}/mark-sent", headers=mfr["h"])) == "INVALID_STATE"
    assert code(client.post(f"/api/purchase-orders/{pid_po}/approve", headers=mfr["h"])) == "INVALID_STATE"
    e2, p2, _ = make_user("owner")
    assert client.post(f"/api/purchase-orders/{pid_po}/mark-sent", headers=login(client, e2, p2)).status_code == 404
    # peruttu tilaus: ei uutta hankintaluonnosta
    client.post(f"/api/orders/{oid}/cancel", json={"note": "Peruttu"}, headers=mfr["h"])


# ------------------------------------------------------------------ jälleenmyyjät

def make_reseller(client, mfr, pct="12.50", name="Jälleenmyyjä Oy"):
    inv = invite(client, mfr["h"], purpose="reseller", organization_name=name, commission_pct=pct)
    r = accept(client, inv)
    assert r.status_code == 201, r.text
    return r.json(), {"Authorization": f"Bearer {r.json()['token']}"}


def test_commission_rounding_rule():
    from app.services.sales import commission_cents
    assert commission_cents(12345, Decimal("12.5")) == 1543        # 1543,125 → 1543
    assert commission_cents(12347, Decimal("12.5")) == 1543        # 1543,375 → 1543
    assert commission_cents(1000, Decimal("0.05")) == 1            # 0,5 → 1 (ROUND_HALF_UP)
    assert commission_cents(1000, Decimal("0")) == 0
    assert commission_cents(999_999_999, Decimal("100")) == 999_999_999


def test_reseller_flow_commission_and_isolation(client, mfr, designer, unblocked):
    # kutsu: vain valmistajan owner; provisio pakollinen
    assert client.post("/api/invitations", json={"email": "x@example.test", "purpose": "reseller", "organization_name": "X"},
                       headers=mfr["h"]).status_code == 422
    body, rh = make_reseller(client, mfr, "12.50", "Pohjoinen Myynti Oy")
    assert body["role"] == "owner" and body["organization"]["name"] == "Pohjoinen Myynti Oy"
    me = client.get("/api/org", headers=rh).json()
    assert me["kind"] == "reseller"
    rorg = body["organization"]["id"]
    body2, rh2 = make_reseller(client, mfr, "8", "Etelän Myynti Oy")
    # sopimukset
    ag = client.get("/api/resellers", headers=mfr["h"])
    assert ag.headers["X-Total-Count"] == "2" and {a["commission_pct"] for a in ag.json()} == {"12.50", "8.00"}
    mine = client.get("/api/resellers", headers=rh).json()
    assert len(mine) == 1 and mine[0]["commission_pct"] == "12.50" and mine[0]["active"] is True
    assert client.get("/api/resellers", headers=client_headers_customer(client, mfr)).status_code in (403, 401)
    # jälleenmyyjä luo asiakkaan ja projektin omassa organisaatiossaan; ei sisäisiä kustannuksia
    cust = client.post("/api/customers", json={"name": "Loma-asiakas"}, headers=rh).json()
    assert client.get("/api/customers", headers=rh2).json() == []
    src = new_project(client, rh, "Asiakkaan sauna")
    cost = client.get(f"/api/projects/{src}/materials", headers=rh).json()
    assert "internal_total_eur" not in json.dumps(cost) and "internal_lines" not in json.dumps(cost)
    assert client.get(f"/api/projects/{src}", headers=rh2).status_code == 404
    # tarjouspyyntö ilman sopimusta (toinen jälleenmyyjä sopimus on, mutta eri valmistajalle) → 404 valmistajaa ei ole
    other_m = make_user("owner")[2]
    r = client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(other_m)}, headers=rh)
    assert r.status_code == 403 and code(r) == "NO_AGREEMENT"     # valmistaja on olemassa, sopimusta ei
    assert client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(uuid.uuid4())},
                       headers=rh).status_code == 404
    r = client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(mfr["org_id"]),
                                                 "customer_id": cust["id"], "message": "Asiakas haluaa tarjouksen"}, headers=rh)
    assert r.status_code == 201, r.text
    qr = r.json()
    assert qr["customer_name"] == "Loma-asiakas"
    # toisen jälleenmyyjän asiakas ei kelpaa
    assert client.post("/api/quote-requests", json={"project_id": new_project(client, rh2), "manufacturer_org_id":
                       str(mfr["org_id"]), "customer_id": cust["id"]}, headers=rh2).status_code == 404
    jono = client.get("/api/quote-requests", headers=mfr["h"]).json()
    assert jono[0]["reseller"]["name"] == "Pohjoinen Myynti Oy" and jono[0]["customer_name"] == "Loma-asiakas"
    assert all(x["id"] != qr["id"] for x in client.get("/api/quote-requests", headers=rh2).json())
    assert client.get(f"/api/quote-requests/{qr['id']}", headers=rh2).status_code == 404
    # tarjous, lähetys, jälleenmyyjä hyväksyy asiakkaan puolesta
    mpid = qr["project_id"]
    qid = sent_quotation(client, mfr["h"], mpid)
    qv = client.get(f"/api/portal/projects/{mpid}/quotations/{qid}", headers=rh)
    assert_no_internal(qv)
    assert client.get(f"/api/portal/projects/{mpid}/quotations/{qid}", headers=rh2).status_code == 404
    assert client.get(f"{P(mpid)}/quotations", headers=rh).status_code == 404         # ei henkilökunnan reittiä
    d = client.post(f"/api/portal/projects/{mpid}/quotations/{qid}/accept", json=ACK, headers=rh)
    assert d.status_code == 200 and d.json()["decided_via"] == "reseller"
    order = client.post(f"{P(mpid)}/quotations/{qid}/order", json={}, headers=mfr["h"]).json()
    assert order["reseller"]["name"] == "Pohjoinen Myynti Oy" and order["commission_pct"] == "12.50"
    from app.services.sales import commission_cents
    assert order["commission_cents"] == commission_cents(order["net_cents"], Decimal("12.50")) > 0
    oid = order["id"]
    # luonnos ei näy jälleenmyyjälle; vahvistettu näkyy omana myyntinä provisiolla, ei sisäisillä
    assert client.get("/api/orders", headers=rh).json() == []
    assert client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=mfr["h"]).status_code == 200
    ro = client.get("/api/orders", headers=rh)
    assert ro.json()[0]["id"] == oid and ro.json()[0]["commission_cents"] == order["commission_cents"]
    assert not ({"reseller", "spec_hash", "purchase_order_id", "created_by"} & keys_in(ro.json()))
    assert_no_internal(ro)
    assert client.get("/api/orders", headers=rh2).json() == []
    assert client.get(f"/api/orders/{oid}", headers=rh2).status_code == 404
    assert client.get(f"/api/orders/{oid}", headers=rh).json()["commission_pct"] == "12.50"
    summ = client.get("/api/resellers/summary", headers=rh).json()
    assert summ["orders"] == 1 and summ["net_cents"] == order["net_cents"] and summ["commission_cents"] == order["commission_cents"]
    assert client.get("/api/resellers/summary", headers=rh2).json()["orders"] == 0
    assert client.get("/api/resellers/summary", headers=mfr["h"]).status_code == 403
    # valmistajan raportti
    rep = client.get("/api/reports/reseller-sales", headers=mfr["h"])
    assert rep.status_code == 200
    rows = {x["reseller"]: x for x in rep.json()["resellers"]}
    assert rows["Pohjoinen Myynti Oy"]["orders"] == 1 and rows["Pohjoinen Myynti Oy"]["commission_cents"] == order["commission_cents"]
    assert rows["Etelän Myynti Oy"]["orders"] == 0 and rep.json()["totals"]["net_cents"] == order["net_cents"]
    assert rep.headers["X-Total-Count"] == "2"
    assert client.get("/api/reports/reseller-sales?from=2999-01-01", headers=mfr["h"]).json()["totals"]["orders"] == 0
    assert client.get("/api/reports/reseller-sales", headers=rh).status_code == 403
    assert client.get("/api/reports/reseller-sales", headers=designer).status_code == 200
    # sopimuksen muutos: vain owner; epäaktiivinen → ei uusia pyyntöjä, vanha provisio jäädytetty
    agid = [a for a in client.get("/api/resellers", headers=mfr["h"]).json() if a["reseller"]["id"] == rorg][0]["id"]
    assert client.patch(f"/api/resellers/{agid}", json={"active": False}, headers=designer).status_code == 403
    assert client.patch(f"/api/resellers/{agid}", json={}, headers=mfr["h"]).status_code == 422
    assert client.patch(f"/api/resellers/{agid}", json={"commission_pct": "101"}, headers=mfr["h"]).status_code == 422
    p = client.patch(f"/api/resellers/{agid}", json={"active": False, "commission_pct": "20"}, headers=mfr["h"])
    assert p.status_code == 200 and p.json()["active"] is False
    assert client.get(f"/api/orders/{oid}", headers=rh).json()["commission_pct"] == "12.50"
    src2 = new_project(client, rh, "Toinen")
    r = client.post("/api/quote-requests", json={"project_id": src2, "manufacturer_org_id": str(mfr["org_id"])}, headers=rh)
    assert r.status_code == 403 and code(r) == "NO_AGREEMENT"


def client_headers_customer(client, mfr):
    _, _, ch = accepted_customer(client, mfr["h"])
    return ch


def test_reseller_invites_own_customer_and_shares(client, mfr):
    body, rh = make_reseller(client, mfr)
    pid = new_project(client, rh, "Jälleenmyyjän projekti")
    inv = invite(client, rh, project_id=pid)                   # jälleenmyyjä kutsuu oman asiakkaansa
    r = accept(client, inv)
    ch = {"Authorization": f"Bearer {r.json()['token']}"}
    assert [p["id"] for p in client.get("/api/portal/projects", headers=ch).json()] == [pid]
    # valmistaja ei näe jälleenmyyjän projektia, eikä asiakas valmistajan
    assert client.get(f"/api/projects/{pid}", headers=mfr["h"]).status_code == 404
    mp = new_project(client, mfr["h"])
    assert client.get(f"/api/portal/projects/{mp}", headers=ch).status_code == 404
    # jälleenmyyjä ei voi kutsua jälleenmyyjiä eikä jakaa valmistajan projektia
    assert client.post("/api/invitations", json={"email": "r@example.test", "purpose": "reseller", "organization_name": "Y",
                                                 "commission_pct": "1"}, headers=rh).status_code == 403
    assert client.post("/api/invitations", json={"email": "k@example.test", "project_id": mp}, headers=rh).status_code == 404
    # asiakas pyytää tarjousta jälleenmyyjän projektista → ei tuettu (vain valmistajan jakamat)
    r = client.post("/api/quote-requests", json={"project_id": pid}, headers=ch)
    assert r.status_code == 409 and code(r) == "NOT_SUPPORTED"


def test_customer_requests_quote_on_shared_project_and_rate_limit(client, mfr, monkeypatch):
    pid = new_project(client, mfr["h"])
    _, _, ch = accepted_customer(client, mfr["h"], project_id=pid)
    r = client.post("/api/quote-requests", json={"project_id": pid, "message": "Tarjous kiitos"}, headers=ch)
    assert r.status_code == 201 and r.json()["project_id"] == pid
    assert code(client.post("/api/quote-requests", json={"project_id": pid}, headers=ch)) == "ALREADY_REQUESTED"
    # peruutus pyytäjältä
    w = client.post(f"/api/quote-requests/{r.json()['id']}/withdraw", json={"note": "Ei enää"}, headers=ch)
    assert w.status_code == 200 and w.json()["status"] == "closed" and w.json()["closed_reason"] == "withdrawn"
    assert client.get(f"/api/quote-requests/{r.json()['id']}", headers=mfr["h"]).json()["status"] == "closed"
    # muulle kuin jaetulle projektille ei pyyntöä
    assert client.post("/api/quote-requests", json={"project_id": new_project(client, mfr["h"])}, headers=ch).status_code == 404
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "QUOTE_REQUESTS_PER_HOUR_PER_USER", 2)
    r2 = client.post("/api/quote-requests", json={"project_id": pid}, headers=ch)          # 2. (avoin pyyntö suljettu)
    assert r2.status_code == 201
    client.post(f"/api/quote-requests/{r2.json()['id']}/withdraw", json={}, headers=ch)
    r3 = client.post("/api/quote-requests", json={"project_id": pid}, headers=ch)
    assert r3.status_code == 429 and "Retry-After" in r3.headers
    # valmistajaorganisaatio ei lähetä pyyntöjä
    assert client.post("/api/quote-requests", json={"project_id": pid}, headers=mfr["h"]).status_code == 403
    # manufacturer close
    pid2 = new_project(client, mfr["h"])
    monkeypatch.setattr(get_settings(), "QUOTE_REQUESTS_PER_HOUR_PER_USER", 10)
    _, _, ch2 = accepted_customer(client, mfr["h"], project_id=pid2)
    q = client.post("/api/quote-requests", json={"project_id": pid2}, headers=ch2).json()
    c = client.post(f"/api/quote-requests/{q['id']}/close", json={"reason": "declined", "note": "Ei tuotteeseemme"}, headers=mfr["h"])
    assert c.status_code == 200 and c.json()["closed_reason"] == "declined"
    assert client.post(f"/api/quote-requests/{q['id']}/withdraw", json={}, headers=ch2).status_code == 409


# ------------------------------------------------------------------ migraatio: data downgrade

def test_downgrade_converts_phase3_values():
    from alembic import command
    from sqlalchemy import create_engine
    from conftest import alembic_cfg, reset_db
    url = os.environ.get("TEST_MIGRATION_DATABASE_URL", "postgresql+psycopg://postgres@localhost:55432/lappilog_mig")
    reset_db(url)
    cfg = alembic_cfg(url)
    command.upgrade(cfg, "head")
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("insert into organizations (id, name, kind) values ('00000000-0000-0000-0000-0000000000a1', 'R', 'reseller'),"
                       "('00000000-0000-0000-0000-0000000000a2', 'C', 'customer')"))
        c.execute(text("insert into users (id, email, password_hash) values ('00000000-0000-0000-0000-0000000000b1','a@x.test','x')"))
        c.execute(text("insert into memberships (id, user_id, organization_id, role) values "
                       "('00000000-0000-0000-0000-0000000000c1','00000000-0000-0000-0000-0000000000b1','00000000-0000-0000-0000-0000000000a2','customer')"))
    command.downgrade(cfg, "0003")
    with eng.connect() as c:
        assert c.execute(text("select kind from organizations where name = 'R'")).scalar() == "customer"
        assert c.execute(text("select count(*) from memberships")).scalar() == 0
        tables = {r[0] for r in c.execute(text("select table_name from information_schema.tables where table_schema='public'"))}
    assert not ({"orders", "shipments", "quote_requests", "portal_invitations", "project_shares", "reseller_agreements",
                 "order_events", "project_comments"} & tables)
    command.upgrade(cfg, "head")
    eng.dispose()


def test_audit_covers_invitation_share_shipment_and_agreement(client, mfr, unblocked, db):
    from app.db.models import AuditLog
    pid = new_project(client, mfr["h"])
    inv, body, ch = accepted_customer(client, mfr["h"], project_id=pid)
    qid = sent_quotation(client, mfr["h"], pid)
    client.post(f"/api/portal/projects/{pid}/quotations/{qid}/accept", json=ACK, headers=ch)
    oid = client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=mfr["h"]).json()["id"]
    client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=mfr["h"])
    sid = client.post(f"/api/orders/{oid}/shipments", json={}, headers=mfr["h"]).json()["id"]
    client.post(f"/api/orders/{oid}/shipments/{sid}/dispatch", headers=mfr["h"])
    client.post(f"/api/projects/{pid}/comments", json={"body": "hei"}, headers=mfr["h"])
    _, rh = make_reseller(client, mfr)
    got = {a for (a,) in db.execute(select(AuditLog.action).where(AuditLog.organization_id == mfr["org_id"]))}
    assert {"invitation.create", "invitation.accept", "quotation.portal_decision", "order.create", "order.confirm",
            "shipment.create", "shipment.dispatch", "comment.create"} <= got
    # kutsun audit ei sisällä sähköpostia tai tokenia selväkielisenä
    row = db.scalar(select(AuditLog).where(AuditLog.entity_id == inv["id"], AuditLog.action == "invitation.create"))
    assert inv["email"] not in json.dumps(row.data) and inv["token"] not in json.dumps(row.data)


def test_markup_in_free_text_is_returned_verbatim_and_pdf_escapes(client, mfr):
    """SEC-037: API palauttaa vapaatekstit sellaisenaan (JSON); PDF-generointi escapoi merkinnät (ei kaatumista)."""
    evil = '<script>alert(1)</script> <b>lihava</b> <para> &amp; </font>'
    pid = new_project(client, mfr["h"], "Mökki " + evil)
    _, _, ch = accepted_customer(client, mfr["h"], project_id=pid, name=evil)
    r = client.post(P(pid) + "/quotations", json={"customer_name": evil, "notes": evil, "terms": evil,
                                                  "delivery_scope": {"code": "pkg", "label": evil, "description": evil,
                                                                     "includes": [evil], "excludes": [evil]}},
                    headers=mfr["h"])
    assert r.status_code == 201, r.text
    qid = r.json()["id"]
    client.post(f"{P(pid)}/quotations/{qid}/review", headers=mfr["h"])
    assert client.post(f"{P(pid)}/quotations/{qid}/send", headers=mfr["h"]).status_code == 200
    one = client.get(f"/api/portal/projects/{pid}/quotations/{qid}", headers=ch).json()
    assert one["data"]["notes"] == evil and one["data"]["customer_name"] == evil
    c = client.post(f"/api/portal/projects/{pid}/comments", json={"body": evil}, headers=ch)
    assert c.status_code == 201 and c.json()["body"] == evil
    for path in (f"/api/portal/projects/{pid}/quotations/{qid}/pdf",):
        pdf = client.get(path, headers=ch)
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    staff_pdf = client.get(f"{P(pid)}/quotations/{qid}/pdf", headers=mfr["h"])
    assert staff_pdf.status_code == 200 and staff_pdf.content.startswith(b"%PDF")

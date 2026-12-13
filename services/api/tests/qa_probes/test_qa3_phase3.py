"""QA-katselmointi (docs/QA_COMPONENTS_PHASE3.md): vaihe 3 -luottamusrajat, kutsut, provisio, komponenttirajapinnat.

Probet on käännetty regressiotesteiksi korjausten (BUG-023…027, SEC-035, SEC-036) mukaisiksi; kukin testi viittaa löydökseen.
Ajo: cd services/api && TEST_DATABASE_URL=… TEST_MIGRATION_DATABASE_URL=… .venv/bin/pytest -q tests/qa_probes
"""
from __future__ import annotations

import sys
import threading
import uuid
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from conftest import login, make_user  # noqa: E402
from test_phase3 import (ACK, SECRET, P, accept, accepted_customer, assert_no_internal, code, invite, keys_in,  # noqa: E402,F401
                         mfr, designer, unblocked, new_project, sent_quotation)


@pytest.fixture(autouse=True)
def _reset_open_manufacturers():
    """Probet avaavat valmistajan tarjouspyynnöille; siivotaan, ettei muut testit (esim. /api/manufacturers) näe niitä."""
    yield
    from app.db import SessionLocal
    s = SessionLocal()
    s.execute(text("update organizations set accepts_quote_requests=false where accepts_quote_requests"))
    s.commit()
    s.close()


# ------------------------------------------------------------------ QA-A: sama projekti jaettu kahdelle asiakkaalle (BUG-023)
def test_shared_project_two_customers_isolated(client, mfr, unblocked):
    """BUG-023: B ei näe A:n kommentteja, tarjousta, tilausta eikä osoitetta, eikä voi päättää A:n tarjousta."""
    pid = new_project(client, mfr["h"])
    _, ab, a = accepted_customer(client, mfr["h"], project_id=pid, name="Asiakas A")
    _, bb, b = accepted_customer(client, mfr["h"], project_id=pid, name="Asiakas B")
    a_org, b_org = ab["organization"]["id"], bb["organization"]["id"]
    # kommentit: ketju per asiakasorganisaatio
    assert client.post(f"/api/portal/projects/{pid}/comments", json={"body": "A:n yksityinen kysymys"}, headers=a).status_code == 201
    assert not [c for c in client.get(f"/api/portal/projects/{pid}/comments", headers=b).json() if "A:n yksityinen" in c["body"]]
    # henkilökunnan kommentti vaatii vastaanottajan, kun jakoja on useita
    r = client.post(f"{P(pid)}/comments", json={"body": "Vastaus A:lle"}, headers=mfr["h"])
    assert r.status_code == 422 and code(r) == "CUSTOMER_REQUIRED"
    assert client.post(f"{P(pid)}/comments", json={"body": "Vastaus A:lle", "customer_org_id": a_org}, headers=mfr["h"]).status_code == 201
    assert [c["body"] for c in client.get(f"/api/portal/projects/{pid}/comments", headers=b).json()] == []
    assert len(client.get(f"/api/portal/projects/{pid}/comments", headers=a).json()) == 2
    assert len(client.get(f"{P(pid)}/comments", headers=mfr["h"]).json()) == 2                       # henkilökunta näkee kaikki
    assert len(client.get(f"{P(pid)}/comments?customer_org_id={b_org}", headers=mfr["h"]).json()) == 0
    # tarjous: lähetys vaatii vastaanottajan usean jaon projektilla
    r = client.post(P(pid) + "/quotations", json={}, headers=mfr["h"])
    q0 = r.json()["id"]
    client.post(f"{P(pid)}/quotations/{q0}/review", headers=mfr["h"])
    r = client.post(f"{P(pid)}/quotations/{q0}/send", json={}, headers=mfr["h"])
    assert r.status_code == 422 and code(r) == "CUSTOMER_REQUIRED"
    assert client.post(f"{P(pid)}/quotations/{q0}/send", json={"customer_org_id": str(uuid.uuid4())}, headers=mfr["h"]).status_code == 422
    assert client.post(f"{P(pid)}/quotations/{q0}/send", json={"customer_org_id": a_org}, headers=mfr["h"]).status_code == 200
    qid = q0
    assert client.get(f"/api/portal/projects/{pid}/quotations/{qid}", headers=b).status_code == 404
    assert client.get(f"/api/portal/projects/{pid}/quotations", headers=b).json() == []
    assert client.get("/api/portal/projects", headers=b).json()[0]["quotations_count"] == 0
    assert client.get("/api/portal/projects", headers=a).json()[0]["quotations_count"] == 1
    assert client.get(f"/api/portal/projects/{pid}/quotations/{qid}/pdf", headers=b).status_code == 404
    # B ei voi päättää A:n tarjousta
    assert client.post(f"/api/portal/projects/{pid}/quotations/{qid}/accept", json=ACK, headers=b).status_code == 404
    assert client.post(f"/api/portal/projects/{pid}/quotations/{qid}/reject", json={}, headers=b).status_code == 404
    assert client.get(f"{P(pid)}/quotations/{qid}", headers=mfr["h"]).json()["status"] == "sent"
    # A:n tilaus, osoite ja huomautukset eivät näy B:lle
    assert client.post(f"{P(pid)}/quotations/{qid}/accept", json=ACK, headers=mfr["h"]).status_code == 200
    o = client.post(f"{P(pid)}/quotations/{qid}/order", json={"customer_name": "Asiakas A Oy", "delivery_address":
                    {"katu": "A-tie 1", "kaupunki": "Oulu"}, "customer_notes": "A-huomautus"}, headers=mfr["h"]).json()
    assert o["customer_org_id"] == a_org
    assert client.post(f"/api/orders/{o['id']}/confirm", json=ACK, headers=mfr["h"]).status_code == 200
    assert client.get("/api/orders", headers=b).json() == []
    assert client.get(f"/api/orders/{o['id']}", headers=b).status_code == 404
    assert client.get(f"/api/orders/{o['id']}/shipments", headers=b).status_code == 404
    ra = client.get("/api/orders", headers=a).json()
    assert [x["id"] for x in ra] == [o["id"]] and ra[0]["delivery_address"]["katu"] == "A-tie 1"


# ------------------------------------------------------------------ QA-B: tilauksen huomautukset (BUG-024)
def test_order_internal_notes_not_visible_to_customer(client, mfr, unblocked):
    pid = new_project(client, mfr["h"])
    _, _, ch = accepted_customer(client, mfr["h"], project_id=pid)
    qid = sent_quotation(client, mfr["h"], pid)
    client.post(f"{P(pid)}/quotations/{qid}/accept", json=ACK, headers=mfr["h"])
    o = client.post(f"{P(pid)}/quotations/{qid}/order", json={"customer_notes": "Soita ennen toimitusta",
                    "internal_notes": "SISAINEN: asiakas on hankala, kate 30 %"}, headers=mfr["h"]).json()
    assert o["internal_notes"].startswith("SISAINEN") and o["customer_notes"] == "Soita ennen toimitusta"
    client.post(f"/api/orders/{o['id']}/confirm", json=ACK, headers=mfr["h"])
    for path in (f"/api/orders/{o['id']}", "/api/orders"):
        r = client.get(path, headers=ch)
        assert r.status_code == 200 and "SISAINEN" not in r.text and "internal_notes" not in r.text
    cust = client.get(f"/api/orders/{o['id']}", headers=ch).json()
    assert cust["customer_notes"] == "Soita ennen toimitusta" and cust["notes"] == cust["customer_notes"]
    ve, vp, _ = make_user("viewer", org_id=mfr["org_id"])
    assert "internal_notes" not in client.get(f"/api/orders/{o['id']}", headers=login(client, ve, vp)).text
    assert client.get(f"/api/orders/{o['id']}", headers=mfr["h"]).json()["internal_notes"].startswith("SISAINEN")
    # vanhentunut alias notes -> customer_notes; yhtäaikainen käyttö hylätään
    pid2 = new_project(client, mfr["h"])
    q2 = sent_quotation(client, mfr["h"], pid2)
    client.post(f"{P(pid2)}/quotations/{q2}/accept", json=ACK, headers=mfr["h"])
    assert client.post(f"{P(pid2)}/quotations/{q2}/order", json={"notes": "a", "customer_notes": "b"}, headers=mfr["h"]).status_code == 422
    assert client.post(f"{P(pid2)}/quotations/{q2}/order", json={"notes": "alias"}, headers=mfr["h"]).json()["customer_notes"] == "alias"


# ------------------------------------------------------------------ QA-C: kutsu ei paljasta tilejä (SEC-035)
def test_invitation_does_not_reveal_accounts_and_marks_unverified(client, mfr):
    victim_email, victim_pw, _ = make_user("owner")
    inv = invite(client, mfr["h"], email=victim_email)               # luonti on yhtenäinen (201), ei EMAIL_IN_USE
    r = accept(client, inv)
    assert r.status_code == 401 and code(r) == "INVITATION_CANNOT_ACCEPT" and "EMAIL_IN_USE" not in r.text
    assert accept(client, inv, password=victim_pw).status_code == 409                 # jo organisaatiossa
    # tili ilman jäsenyyttä: oikea salasana liittää jäsenyyden olemassa olevaan käyttäjään (ei uutta tiliä)
    from app.db import SessionLocal
    from app.db.models import Membership, User
    from app.auth import hash_password
    s = SessionLocal()
    free = f"vapaa{uuid.uuid4().hex[:8]}@example.test"
    s.add(User(email=free, password_hash=hash_password("oma-salasana-123"), display_name="Vapaa"))
    s.commit(); s.close()
    inv_free = invite(client, mfr["h"], email=free)
    ok = accept(client, inv_free, password="oma-salasana-123")
    assert ok.status_code == 201 and ok.json()["role"] == "customer"
    s = SessionLocal()
    n = s.scalar(select(__import__("sqlalchemy").func.count()).select_from(User).where(User.email == free))
    s.close()
    assert n == 1
    # uusi osoite: tili luodaan, mutta sähköposti on merkitty varmentamattomaksi ja valmistaja näkee merkinnän
    fresh = f"uusi{uuid.uuid4().hex[:8]}@example.test"
    inv2 = invite(client, mfr["h"], email=fresh)
    r2 = accept(client, inv2, password="kutsujan-valitsema-1")
    assert r2.status_code == 201 and r2.json()["user"]["email_verified"] is False
    assert client.post("/api/auth/login", json={"email": fresh, "password": "kutsujan-valitsema-1"}).status_code == 200
    row = [x for x in client.get("/api/invitations?status=accepted", headers=mfr["h"]).json() if x["id"] == inv2["id"]][0]
    assert row["account_email_verified"] is False and row["email_unverified_notice"] == "Sähköpostia ei vahvistettu"
    # väärän salasanan yritykset kuluttavat kirjautumisrajoitinta (5 → lukitus)
    codes = [accept(client, inv, password="arvaus-salasana-1").status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and 429 in codes


# ------------------------------------------------------------------ QA-D: X-Forwarded-For (SEC-036)
def test_invite_accept_rate_limit_not_bypassable_with_xff(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "INVITE_ACCEPT_MAX_FAILURES_PER_IP", 3)
    codes = []
    for i in range(8):      # vasemmanpuoleiset arvot ovat asiakkaan huijattavissa; luotettu proxy lisää oikean osoitteen loppuun
        r = client.post("/api/invite/" + "z" * 43 + "/accept", json={"password": "salasana-pitka-1"},
                        headers={"X-Forwarded-For": f"10.9.8.{i}, 203.0.113.7"})
        codes.append(r.status_code)
    assert codes[:3] == [404] * 3 and set(codes[3:]) == {429}
    # eri oikea asiakasosoite ei jaa rajaa
    r = client.post("/api/invite/" + "z" * 43 + "/accept", json={"password": "salasana-pitka-1"},
                    headers={"X-Forwarded-For": "10.9.8.1, 203.0.113.8"})
    assert r.status_code == 404
    # luotettuja hyppyjä 0: otsake ohitetaan kokonaan (suora yhteys)
    monkeypatch.setattr(get_settings(), "TRUSTED_PROXY_HOPS", 0)
    from app.ratelimit import reset_all
    reset_all()
    codes = [client.post("/api/invite/" + "z" * 43 + "/accept", json={"password": "salasana-pitka-1"},
                         headers={"X-Forwarded-For": f"10.1.1.{i}"}).status_code for i in range(5)]
    assert codes[:3] == [404] * 3 and 429 in codes[3:]


def test_client_ip_hops():
    from types import SimpleNamespace
    from app.config import get_settings
    from app.routers.auth import _client_ip
    def req(xff, host="10.0.0.9"):
        return SimpleNamespace(headers={"x-forwarded-for": xff} if xff is not None else {}, client=SimpleNamespace(host=host))
    s = get_settings()
    old = s.TRUSTED_PROXY_HOPS
    try:
        s.TRUSTED_PROXY_HOPS = 1
        assert _client_ip(req("1.1.1.1, 2.2.2.2")) == "2.2.2.2" and _client_ip(req("2.2.2.2")) == "2.2.2.2"
        assert _client_ip(req(None)) == "10.0.0.9"
        s.TRUSTED_PROXY_HOPS = 2
        assert _client_ip(req("9.9.9.9, 1.1.1.1, 2.2.2.2")) == "1.1.1.1"
        assert _client_ip(req("2.2.2.2")) == "10.0.0.9"              # ketju lyhyempi kuin luotettu polku → suora osoite
        s.TRUSTED_PROXY_HOPS = 0
        assert _client_ip(req("1.1.1.1")) == "10.0.0.9"
    finally:
        s.TRUSTED_PROXY_HOPS = old


# ------------------------------------------------------------------ QA-E: kilpailu: sama kutsu kahdesti rinnakkain
def test_accept_race_single_use(client, mfr):
    inv = invite(client, mfr["h"])
    res = []
    def go():
        res.append(client.post(f"/api/invite/{inv['token']}/accept", json={"password": "salasana-pitka-1"}).status_code)
    ts = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in ts]; [t.join() for t in ts]
    print("QA-E race statuses", sorted(res))
    assert res.count(201) == 1


def test_accept_race_same_email_two_orgs(client):
    """BUG-026: kaksi valmistajaa kutsuu saman sähköpostin; rinnakkainen hyväksyntä ei saa tuottaa 500:aa."""
    e1, p1, _ = make_user("owner"); e2, p2, _ = make_user("owner")
    h1, h2 = login(client, e1, p1), login(client, e2, p2)
    em = f"kaksi{uuid.uuid4().hex[:6]}@example.test"
    i1, i2 = invite(client, h1, email=em), invite(client, h2, email=em)
    res = []
    def go(i):
        try:
            res.append(client.post(f"/api/invite/{i['token']}/accept", json={"password": "salasana-pitka-1"}).status_code)
        except Exception as e:  # noqa
            res.append(type(e).__name__)
    ts = [threading.Thread(target=go, args=(i,)) for i in (i1, i2, i1, i2)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert all(isinstance(r, int) for r in res), res                  # ei käsittelemättömiä poikkeuksia (IntegrityError)
    assert res.count(201) == 1 and all(r in (201, 409, 410) for r in res), sorted(map(str, res))


# ------------------------------------------------------------------ QA-F: sisäisten kenttien vuoto
def _scan(r, label, bad):
    txt = r.text
    for w in bad:
        if w in txt:
            print("LEAK", label, w)
            return True
    return False


def test_internal_leak_sweep(client, mfr, designer, unblocked):
    pid = new_project(client, mfr["h"])
    _, _, ch = accepted_customer(client, mfr["h"], project_id=pid)
    ve, vp, _ = make_user("viewer", org_id=mfr["org_id"])
    vh = login(client, ve, vp)
    qid = sent_quotation(client, mfr["h"], pid, margin_pct="33")
    client.post(f"{P(pid)}/quotations/{qid}/accept", json=ACK, headers=mfr["h"])
    oid = client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=mfr["h"]).json()["id"]
    client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=mfr["h"])
    bad = [SECRET, "cost_cents", "unit_cost_eur", "margin_pct", "internal_notes", "margin_overridden", "general_margin"]
    leaks = []
    paths_customer = [f"/api/portal/projects/{pid}", f"/api/portal/projects/{pid}/model",
                      f"/api/portal/projects/{pid}/quotations", f"/api/portal/projects/{pid}/quotations/{qid}",
                      f"/api/orders/{oid}", f"/api/orders", "/api/components?limit=200", "/api/templates", "/api/quote-requests"]
    for p in paths_customer:
        r = client.get(p, headers=ch)
        assert r.status_code == 200, (p, r.status_code)
        if _scan(r, "customer " + p, bad): leaks.append(p)
    paths_viewer = [f"{P(pid)}", f"{P(pid)}/events", f"{P(pid)}/versions", f"{P(pid)}/model", f"{P(pid)}/quotations",
                    f"{P(pid)}/quotations/{qid}", f"{P(pid)}/materials", f"{P(pid)}/costs", f"{P(pid)}/purchase-orders",
                    f"/api/orders/{oid}", "/api/orders", "/api/quote-requests", f"{P(pid)}/comments", "/api/resellers"]
    for p in paths_viewer:
        r = client.get(p, headers=vh)
        if r.status_code >= 500: print("5xx", p, r.status_code)
        if r.status_code == 200 and _scan(r, "viewer " + p, bad): leaks.append("viewer " + p)
        print("viewer", p, r.status_code)
    # chat-/AI-tapahtumat
    print("leaks:", leaks)


# ------------------------------------------------------------------ QA-G: provisio, jälleenmyyjä
def test_commission_rounding_and_reseller_isolation(client, mfr, unblocked):
    from app.services.sales import commission_cents
    cases = [(1001, "12.5", 125), (1005, "12.5", 126), (3, "50", 2), (1, "50", 1), (0, "50", 0), (10000, "33.33", 3333),
             (999999999999, "100", 999999999999), (199, "0.5", 1), (100, "0.49", 0), (101, "0.50", 1)]
    for net, pct, exp in cases:
        got = commission_cents(net, Decimal(pct))
        print("commission", net, pct, got, "exp", exp)
        assert got == exp, (net, pct, got, exp)
    # negatiivinen netto (hyvityslasku?) ROUND_HALF_UP -> poispäin nollasta
    print("neg", commission_cents(-3, Decimal("50")))
    # reseller R1 / R2 eristys
    h = mfr["h"]
    r1 = invite(client, h, purpose="reseller", organization_name="Jälleenmyyjä 1 Oy", commission_pct="12.50")
    r2 = invite(client, h, purpose="reseller", organization_name="Jälleenmyyjä 2 Oy", commission_pct="5")
    a1, a2 = accept(client, r1).json(), accept(client, r2).json()
    h1, h2 = {"Authorization": f"Bearer {a1['token']}"}, {"Authorization": f"Bearer {a2['token']}"}
    src = new_project(client, h1, "R1 projekti")
    r = client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(mfr["org_id"])}, headers=h1)
    assert r.status_code == 201, r.text
    qr = r.json()
    # R2 yrittää lukea/perua R1:n pyynnön ja projektin
    assert client.get(f"/api/quote-requests/{qr['id']}", headers=h2).status_code == 404
    assert client.post(f"/api/quote-requests/{qr['id']}/withdraw", json={}, headers=h2).status_code == 404
    assert client.get(f"/api/portal/projects/{qr['project_id']}", headers=h2).status_code == 404
    assert client.get(f"/api/projects/{src}", headers=h2).status_code == 404
    # R2 pyytää tarjousta R1:n projektista (IDOR)
    rr = client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(mfr["org_id"])}, headers=h2)
    print("R2 quote on R1 project", rr.status_code)
    assert rr.status_code == 404
    # tarjous -> tilaus -> provisio
    mpid = qr["project_id"]
    qid = sent_quotation(client, h, mpid)
    assert client.post(f"/api/portal/projects/{mpid}/quotations/{qid}/accept", json=ACK, headers=h1).status_code == 200
    o = client.post(f"{P(mpid)}/quotations/{qid}/order", json={}, headers=h).json()
    exp = commission_cents(o["net_cents"], Decimal("12.50"))
    assert o["commission_cents"] == exp and o["commission_pct"] == "12.50"
    # sopimuksen muutos ei muuta olemassa olevaa; draft ei näy resellerille
    assert client.get("/api/orders", headers=h1).json() == []
    client.post(f"/api/orders/{o['id']}/confirm", json=ACK, headers=h)
    ag = client.get("/api/resellers", headers=h).json()
    ag1 = [x for x in ag if x["reseller"]["name"].startswith("Jälleenmyyjä 1")][0]
    assert client.patch(f"/api/resellers/{ag1['id']}", json={"commission_pct": "50"}, headers=h).status_code == 200
    ro = client.get(f"/api/orders/{o['id']}", headers=h1).json()
    assert ro["commission_cents"] == exp
    assert client.get(f"/api/orders/{o['id']}", headers=h2).status_code == 404
    assert client.get("/api/orders", headers=h2).json() == []
    rep = client.get("/api/reports/reseller-sales", headers=h1)
    print("reseller report access", rep.status_code)
    assert rep.status_code == 403
    sm = client.get("/api/resellers/summary", headers=h1).json()
    assert sm["commission_cents"] == exp
    # reseller ei näe valmistajan sopimuslistassa toisen jälleenmyyjän riviä
    rl = client.get("/api/resellers", headers=h1).json()
    assert all(x["reseller"]["name"].startswith("Jälleenmyyjä 1") for x in rl)
    assert client.patch(f"/api/resellers/{ag1['id']}", json={"commission_pct": "99"}, headers=h1).status_code == 403
    # korruptoitu prosentti
    for bad in ("100.01", "-1", "12.345", "abc"):
        rb = client.patch(f"/api/resellers/{ag1['id']}", json={"commission_pct": bad}, headers=h)
        print("pct", bad, rb.status_code)
        assert rb.status_code == 422, bad
    # reseller ei voi kutsua resellereitä
    assert client.post("/api/invitations", json={"email": "x@example.test", "purpose": "reseller", "organization_name": "X", "commission_pct": "5"}, headers=h1).status_code == 403


# ------------------------------------------------------------------ QA-H: tilakoneen kielletyt siirrot + PRODUCTION_BLOCKED ilman monkeypatchia
def test_production_blocked_not_bypassable(client, mfr):
    pid = new_project(client, mfr["h"])
    qid = sent_quotation(client, mfr["h"], pid)
    client.post(f"{P(pid)}/quotations/{qid}/accept", json=ACK, headers=mfr["h"])
    oid = client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=mfr["h"]).json()["id"]
    for body in ({}, ACK, {**ACK, "production_blocked": False, "force": True}):
        r = client.post(f"/api/orders/{oid}/confirm", json=body, headers=mfr["h"])
        print("confirm", body, r.status_code, code(r))
        assert r.status_code in (409, 422)
    # suora tilan muutos ei onnistu
    for path in (f"/api/orders/{oid}", ):
        assert client.patch(path, json={"status": "confirmed"}, headers=mfr["h"]).status_code in (404, 405)
    for act in ("start-work", "mark-delivered", "complete"):
        r = client.post(f"/api/orders/{oid}/{act}", json={}, headers=mfr["h"])
        assert r.status_code == 409, (act, r.status_code)
    # tyhjä projekti
    r = client.post("/api/projects", json={"name": "Tyhjä"}, headers=mfr["h"])
    epid = r.json()["id"]
    rq = client.post(P(epid) + "/quotations", json={}, headers=mfr["h"])
    print("empty-project quotation", rq.status_code, code(rq))
    # PO-merkintä: toisen org:n PO
    e2, p2, _ = make_user("owner")
    assert client.post(f"/api/purchase-orders/{uuid.uuid4()}/mark-sent", headers=login(client, e2, p2)).status_code == 404
    assert client.post("/api/purchase-orders/ei-uuid/mark-sent", headers=mfr["h"]).status_code == 404


# ------------------------------------------------------------------ QA-I: syötteiden rajat
def test_input_limits(client, mfr, unblocked):
    pid = new_project(client, mfr["h"])
    _, _, ch = accepted_customer(client, mfr["h"], project_id=pid)
    assert client.post(f"/api/portal/projects/{pid}/comments", json={"body": "x" * 2000}, headers=ch).status_code == 201
    assert client.post(f"/api/portal/projects/{pid}/comments", json={"body": "x" * 2001}, headers=ch).status_code == 422
    for q in ("limit=0", "limit=201", "offset=-1", "offset=100001", "limit=abc"):
        assert client.get(f"/api/portal/projects/{pid}/comments?{q}", headers=ch).status_code == 422, q
        assert client.get(f"/api/components?{q}", headers=ch).status_code == 422, q
    r = client.get("/api/components?limit=200&offset=100000", headers=ch)
    assert r.status_code == 200 and r.json()["items"] == []
    # komponenttihaku: kategoria, roskaparametrit
    for q in ("category=../../etc", "category=" + "a" * 41, "min_power_kw=-1", "min_power_kw=nan", "width_mm=1e9", "color=" + "x" * 61, "pitch_deg=91"):
        rr = client.get(f"/api/components?{q}", headers=ch)
        print("components", q[:30], rr.status_code)
        assert rr.status_code in (200, 422)
    print("nan", client.get("/api/components?min_power_kw=nan", headers=ch).status_code, client.get("/api/components?room_volume_m3=inf", headers=ch).status_code)
    assert client.get("/api/components/ei-ole", headers=ch).status_code == 404
    assert client.get("/api/components", headers={}).status_code == 401
    assert client.get("/api/templates", headers={}).status_code == 401
    # kutsun osoitteet / nimet
    r = client.post("/api/invitations", json={"email": "a" * 70 + "@example.test"}, headers=mfr["h"])
    print("long local part", r.status_code)
    r = client.post("/api/invitations", json={"email": "a@example.test", "name": "<script>alert(1)</script>"}, headers=mfr["h"])
    print("script name", r.status_code, r.json().get("name"))
    r = client.post("/api/invitations", json={"email": "a b@example.test"}, headers=mfr["h"])
    assert r.status_code == 422
    r = client.post("/api/invitations", json={"email": "a@@example.test"}, headers=mfr["h"])
    print("double at", r.status_code)
    # tarjouspyyntö-viestin raja
    ce, cp, _ = make_user("owner", kind="customer")
    chh = login(client, ce, cp)
    src = new_project(client, chh, "K")
    from app.db import SessionLocal
    s = SessionLocal(); s.execute(text("update organizations set accepts_quote_requests=true where id=:i"), {"i": str(mfr["org_id"])}); s.commit(); s.close()
    assert client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(mfr["org_id"]), "message": "m" * 2001}, headers=chh).status_code == 422


# ------------------------------------------------------------------ QA-J: lisäprobet
def test_extra_probes(client, mfr, unblocked):
    h = mfr["h"]
    # tyhjä projekti: tarjous 0 € -> lähetys -> hyväksyntä -> tilausluonnos
    epid = client.post("/api/projects", json={"name": "Tyhjä"}, headers=h).json()["id"]
    rq = client.post(P(epid) + "/quotations", json={}, headers=h)
    print("EMPTY quotation", rq.status_code, rq.json().get("total_excl_vat_eur"), rq.json().get("status"))
    qid = rq.json()["id"]
    print(" review", client.post(f"{P(epid)}/quotations/{qid}/review", headers=h).status_code,
          " send", client.post(f"{P(epid)}/quotations/{qid}/send", headers=h).status_code,
          " accept", client.post(f"{P(epid)}/quotations/{qid}/accept", json=ACK, headers=h).status_code)
    o = client.post(f"{P(epid)}/quotations/{qid}/order", json={}, headers=h)
    print(" order", o.status_code, o.json().get("net_cents") if o.status_code == 201 else code(o))
    # B ei voi hyväksyä A:lle osoitettua tarjousta (BUG-023)
    pid = new_project(client, h)
    _, ab, a = accepted_customer(client, h, project_id=pid, name="A")
    _, _, b = accepted_customer(client, h, project_id=pid, name="B")
    qid2 = sent_quotation(client, h, pid, send_to=ab["organization"]["id"])
    r = client.post(f"/api/portal/projects/{pid}/quotations/{qid2}/accept", json=ACK, headers=b)
    assert r.status_code == 404
    # portaalin projektivastaus: kenttälista
    d = client.get(f"/api/portal/projects/{pid}", headers=a).json()
    print("portal spec keys", sorted(d["spec"].keys()))
    # asetuksiltaan muokattu mutta seinätön projekti: pohjamalli korvaa ilman vahvistusta
    p2 = client.post("/api/projects", json={"name": "Asetukset"}, headers=h).json()["id"]
    print("set pitch", client.post(f"{P(p2)}/tools/set_roof_pitch", json={"pitch_deg": 45}, headers=h).status_code)
    r = client.post(f"{P(p2)}/chat", json={"message": "aloita rantasauna-mallista"}, headers=h)
    print("chat template on settings-only project:", r.status_code, str(r.json().get("reply"))[:120])
    sp = client.get(P(p2), headers=h).json()
    print(" pitch after", (sp.get("spec") or {}).get("roof", {}).get("pitch_deg"))
    # tools-reitti: viewer, customer
    ve, vp, _ = make_user("viewer", org_id=mfr["org_id"])
    vh = login(client, ve, vp)
    r = client.post(f"{P(p2)}/tools/create_from_template", json={"template_id": "aitta", "confirm_replace": True}, headers=vh)
    print("viewer create_from_template", r.status_code)
    r = client.post(f"{P(p2)}/tools/create_from_template", json={"template_id": "aitta"}, headers=h)
    print("owner create_from_template (non-empty) ->", r.status_code, code(r))
    # kommentti-spämmi: 20/min/käyttäjä (BUG-027); henkilökunnan vastaus ei kuulu asiakkaan kiintiöön
    codes = [client.post(f"/api/portal/projects/{pid}/comments", json={"body": f"spam {i}"}, headers=a).status_code
             for i in range(30)]
    assert codes.count(201) == 20 and codes.count(429) == 10, codes
    r = client.post(f"/api/portal/projects/{pid}/comments", json={"body": "x"}, headers=a)
    assert r.status_code == 429 and "Retry-After" in r.headers
    # A) tarjouspyyntö: duplikaatti-kilpailu
    ce, cp, _ = make_user("owner", kind="customer")
    ch = login(client, ce, cp)
    src = new_project(client, ch, "Kilpa")
    from app.db import SessionLocal
    s = SessionLocal(); s.execute(text("update organizations set accepts_quote_requests=true where id=:i"), {"i": str(mfr["org_id"])}); s.commit(); s.close()
    res = []
    def go():
        res.append(client.post("/api/quote-requests", json={"project_id": src, "manufacturer_org_id": str(mfr["org_id"])}, headers=ch).status_code)
    ts = [threading.Thread(target=go) for _ in range(5)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sorted(res) == [201, 409, 409, 409, 409], res                # BUG-025: vain yksi avoin pyyntö
    assert client.get("/api/quote-requests", headers=h).headers["X-Total-Count"] == "1"

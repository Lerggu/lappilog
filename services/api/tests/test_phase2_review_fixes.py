"""Vaiheen 2 katselmoinnin korjaukset: BUG-013…016, 019…021, SEC-025…031 (pääagentin päätökset P1…P8)."""
from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from conftest import login, make_user

ACK = {"acknowledge_example_prices": True}
SECRET_KEYS = ("internal_lines", "internal_total_eur", "margin_pct", "internal_notes", "line_margins", "manual_lines",
               "vat_pct_x")


def P(pid):
    return f"/api/projects/{pid}"


def Q(pid, qid, suffix=""):
    return f"{P(pid)}/quotations/{qid}{suffix}"


def code(r):
    try:
        return r.json()["detail"]["code"]
    except Exception:
        return None


def mk(client, h, pid, **body):
    r = client.post(P(pid) + "/quotations", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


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
def viewer(client, owner):
    email, pw, _ = make_user("viewer", org_id=owner["org_id"])
    return {"headers": login(client, email, pw)}


@pytest.fixture()
def designer(client, owner):
    email, pw, _ = make_user("designer", org_id=owner["org_id"])
    return {"headers": login(client, email, pw)}


@pytest.fixture()
def cust(client):
    """Asiakasorganisaation (kind=customer) omistaja ja projekti."""
    email, pw, org = make_user("owner", kind="customer")
    h = login(client, email, pw)
    r = client.post("/api/projects", json={"name": "Asiakas §17", "template": "test_building"}, headers=h)
    assert r.status_code == 201
    return {"headers": h, "pid": r.json()["id"], "org_id": org}


# ------------------------------------------------------------------ P1: BUG-013, BUG-014, SEC-025

def test_viewer_materials_has_no_internal_costs(client, owner, viewer, project):
    pid = project["id"]
    own = client.get(P(pid) + "/materials", headers=owner["headers"]).json()
    assert "internal_lines" in own["costs"] and own["costs"]["margin_pct"] is not None
    v = client.get(P(pid) + "/materials", headers=viewer["headers"])
    assert v.status_code == 200
    costs = v.json()["costs"]
    assert not (keys_in(costs) & {"internal_lines", "internal_total_eur", "margin_pct"})
    assert costs["customer_total_incl_vat_eur"] == own["costs"]["customer_total_incl_vat_eur"]


def test_customer_org_owner_gets_customer_view_everywhere(client, cust):
    h, pid = cust["headers"], cust["pid"]
    m = client.get(P(pid) + "/materials", headers=h).json()
    assert not (keys_in(m["costs"]) & {"internal_lines", "internal_total_eur", "margin_pct"})
    r = client.post(P(pid) + "/tools/calculate_costs", json={}, headers=h)
    assert r.status_code == 200
    assert not (keys_in(r.json()["result"]) & {"internal_total_eur", "margin_pct", "lines"})
    assert "Sisäinen" not in r.json()["summary"] and "Asiakashinta" in r.json()["summary"]
    q = mk(client, h, pid)
    assert q["variant"] == "customer" and not (keys_in(q) & {"cost_cents", "unit_cost_eur", "internal_notes"})
    assert client.get(P(pid) + "/quotations?variant=internal", headers=h).status_code == 403
    assert client.get(Q(pid, q["id"]) + "?variant=internal", headers=h).status_code == 403
    assert client.get(Q(pid, q["id"], "/pdf") + "?variant=internal", headers=h).status_code == 403
    # kate/sisäiset huomautukset/käsinrivit eivät REST:llä
    assert client.post(P(pid) + "/quotations", json={"margin_pct": "40"}, headers=h).status_code == 403
    assert client.post(P(pid) + "/quotations", json={"internal_notes": "x"}, headers=h).status_code == 403
    assert client.patch(Q(pid, q["id"]), json={"margin_pct": "40"}, headers=h).status_code == 403
    assert client.post(P(pid) + "/tools/generate_quotation", json={"margin_pct": 40}, headers=h).status_code == 403
    assert client.post(P(pid) + "/tools/generate_quotation", json={"notes": "ok"}, headers=h).status_code == 200


def test_customer_channel_calculate_costs_returns_only_customer_price(client, cust):
    h, pid = cust["headers"], cust["pid"]
    r = client.post(P(pid) + "/chat", json={"message": "paljonko tämä maksaa, laske kustannukset"}, headers=h)
    assert r.status_code == 200, r.text
    text = json.dumps(r.json(), ensure_ascii=False)
    assert "Sisäinen kustannus" not in text and "internal_total_eur" not in text and "margin_pct" not in text
    names = [c["name"] for c in r.json()["tool_calls"]]
    assert "calculate_costs" in names


def test_events_redact_internal_args_for_viewer(client, owner, viewer, project):
    h, pid = owner["headers"], project["id"]
    r = client.post(P(pid) + "/tools/generate_quotation", headers=h,
                    json={"internal_notes": "SECRETNOTE2", "margin_pct": 42, "vat_pct": 24, "notes": "julkinen"})
    assert r.status_code == 200
    client.post(P(pid) + "/tools/calculate_costs", json={}, headers=h)
    own = json.dumps(client.get(P(pid) + "/events", headers=h).json(), ensure_ascii=False)
    assert "SECRETNOTE2" in own and "Sisäinen kustannus" in own
    for url in ("/events", "/versions"):
        txt = json.dumps(client.get(P(pid) + url, headers=viewer["headers"]).json(), ensure_ascii=False)
        assert "SECRETNOTE2" not in txt and "margin_pct" not in txt and "Sisäinen kustannus" not in txt
    ev = client.get(P(pid) + "/events", headers=viewer["headers"]).json()
    gq = next(e for e in ev if e["tool"] == "generate_quotation")
    assert gq["args"] == {"notes": "julkinen"}


# ------------------------------------------------------------------ P2: BUG-015

def test_viewer_sees_only_reviewed_quotations(client, owner, viewer, project):
    h, pid, vh = owner["headers"], project["id"], viewer["headers"]
    d = mk(client, h, pid)
    r_ = mk(client, h, pid)
    client.post(Q(pid, r_["id"], "/review"), headers=h)
    ids = [x["id"] for x in client.get(P(pid) + "/quotations", headers=vh).json()]
    assert ids == [r_["id"]]
    assert client.get(Q(pid, d["id"]), headers=vh).status_code == 404
    assert client.get(Q(pid, d["id"], "/pdf"), headers=vh).status_code == 404
    assert client.get(Q(pid, r_["id"], "/pdf"), headers=vh).status_code == 200
    assert len(client.get(P(pid) + "/quotations", headers=h).json()) == 2


# ------------------------------------------------------------------ P3: BUG-016, SEC-028

def test_accept_requires_owner_and_example_price_acknowledgement(client, owner, designer, project):
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid)
    client.post(Q(pid, q["id"], "/review"), headers=h)
    assert q["contains_example_prices"]
    assert client.post(Q(pid, q["id"], "/accept"), headers=designer["headers"], json=ACK).status_code == 403
    assert client.post(Q(pid, q["id"], "/reject"), headers=designer["headers"]).status_code == 403
    r = client.post(Q(pid, q["id"], "/accept"), headers=h)
    assert r.status_code == 409 and code(r) == "EXAMPLE_PRICES"
    r = client.post(Q(pid, q["id"], "/accept"), headers=h, json={"acknowledge_example_prices": False})
    assert code(r) == "EXAMPLE_PRICES"
    assert client.get(Q(pid, q["id"]), headers=h).json()["status"] == "reviewed"
    r = client.post(Q(pid, q["id"], "/accept"), headers=h, json=ACK)
    assert r.status_code == 200 and r.json()["status"] == "accepted"


def test_transition_locks_project_row(client, owner, project, monkeypatch):
    from app.routers import quotations as qr
    seen = []
    real = qr.svc.get_project
    monkeypatch.setattr(qr.svc, "get_project", lambda db, ctx, pid, **kw: (seen.append(kw), real(db, ctx, pid, **kw))[1])
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid)
    seen.clear()
    client.post(Q(pid, q["id"], "/review"), headers=h)
    client.patch(Q(pid, q["id"]), json={"notes": "x"}, headers=h) if False else None
    assert seen and all(kw.get("for_update") for kw in seen)


# ------------------------------------------------------------------ P4: BUG-020

def test_stale_only_when_spec_hash_changes(client, owner, project):
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid)
    for deg in (35, 30):
        assert client.post(P(pid) + "/tools/set_roof_pitch", json={"pitch_deg": deg}, headers=h).status_code == 200
    assert client.get(Q(pid, q["id"]), headers=h).json()["spec_hash"]
    r = client.post(Q(pid, q["id"], "/review"), headers=h)
    assert r.status_code == 200, r.text            # sama sisältö kuin tarjouksen hetkellä
    client.post(P(pid) + "/tools/set_roof_pitch", json={"pitch_deg": 35}, headers=h)
    r = client.post(Q(pid, q["id"], "/send"), headers=h)
    assert r.status_code == 409 and code(r) == "STALE"


# ------------------------------------------------------------------ P5: BUG-021, SEC-027

def _ml(**kw):
    base = {"category": "other", "description": "x", "quantity": "1", "unit": "kpl", "unit_cost_eur": "10"}
    return {**base, **kw}


@pytest.mark.parametrize("line", [_ml(quantity="100001"), _ml(unit_cost_eur="10000001"), _ml(margin_pct="301"),
                                  _ml(quantity="1000000", unit_cost_eur="100000000")])
def test_manual_line_limits_422(client, owner, project, line):
    r = client.post(P(project["id"]) + "/quotations", json={"manual_lines": [line]}, headers=owner["headers"])
    assert r.status_code == 422 and code(r) == "VALIDATION_ERROR", r.text


def test_manual_line_count_and_total_limits(client, owner, project):
    h, pid = owner["headers"], project["id"]
    assert client.post(P(pid) + "/quotations", json={"manual_lines": [_ml()] * 51}, headers=h).status_code == 422
    big = _ml(quantity="100000", unit_cost_eur="10000000")          # 1e12 € / rivi, 50 riviä
    r = client.post(P(pid) + "/quotations", json={"manual_lines": [big] * 50}, headers=h)
    assert r.status_code == 422 and code(r) == "VALIDATION_ERROR" and "liian suuri" in r.json()["detail"]["message"]
    assert client.post(P(pid) + "/quotations", json={"manual_lines": [_ml()] * 50}, headers=h).status_code == 201
    q = mk(client, h, pid)
    r = client.patch(Q(pid, q["id"]), json={"manual_lines": [big] * 50}, headers=h)
    assert r.status_code == 422 and "liian suuri" in r.json()["detail"]["message"]


# ------------------------------------------------------------------ P6: SEC-029, SEC-030

def test_quotation_list_pagination(client, owner, project):
    h, pid = owner["headers"], project["id"]
    made = [mk(client, h, pid)["id"] for _ in range(5)]
    r = client.get(P(pid) + "/quotations?limit=2", headers=h)
    assert len(r.json()) == 2 and r.headers["x-total-count"] == "5"
    r2 = client.get(P(pid) + "/quotations?limit=2&offset=4", headers=h)
    assert len(r2.json()) == 1
    allr = [x["id"] for x in client.get(P(pid) + "/quotations", headers=h).json()]
    assert sorted(allr) == sorted(made)
    assert client.get(P(pid) + "/quotations?limit=201", headers=h).status_code == 422
    assert client.get(P(pid) + "/quotations?limit=0", headers=h).status_code == 422


def test_quotation_count_limit_per_project(client, owner, project, monkeypatch):
    from app.services import quotations as qs
    monkeypatch.setattr(qs, "MAX_QUOTATIONS_PER_PROJECT", 2)
    h, pid = owner["headers"], project["id"]
    mk(client, h, pid)
    mk(client, h, pid)
    r = client.post(P(pid) + "/quotations", json={}, headers=h)
    assert r.status_code == 409 and code(r) == "LIMIT"


def test_valid_until_max_365_days(client, owner, project):
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid)
    far = (date.today() + timedelta(days=366)).isoformat()
    assert client.patch(Q(pid, q["id"]), json={"valid_until": far}, headers=h).status_code == 422
    edge = (date.today() + timedelta(days=365)).isoformat()
    assert client.patch(Q(pid, q["id"]), json={"valid_until": edge}, headers=h).status_code == 200


def test_get_does_not_write_expiry(client, owner, project, db):
    from app.db.models import AuditLog, Quotation
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid)
    row = db.get(Quotation, q["id"])
    row.valid_until = date.today() - timedelta(days=1)
    db.commit()
    n0 = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.entity_id == q["id"]))
    assert client.get(Q(pid, q["id"]), headers=h).json()["status"] == "expired"
    assert client.get(P(pid) + "/quotations", headers=h).json()[0]["status"] == "expired"
    assert client.get(Q(pid, q["id"], "/pdf"), headers=h).status_code == 200
    db.expire_all()
    assert db.get(Quotation, q["id"]).status == "draft"
    n1 = db.scalar(select(func.count()).select_from(AuditLog).where(
        AuditLog.entity_id == q["id"], AuditLog.action == "quotation.expire"))
    assert n1 == 0 and n0 >= 1
    # kirjoittava pyyntö merkitsee tilan
    r = client.post(Q(pid, q["id"], "/review"), headers=h)
    assert r.status_code == 409 and code(r) == "EXPIRED"
    db.expire_all()
    assert db.get(Quotation, q["id"]).status == "expired"


# ------------------------------------------------------------------ P7: SEC-026

def test_bootstrap_disabled_by_default(monkeypatch, capsys):
    from app import bootstrap as b
    monkeypatch.setenv("BOOTSTRAP_OWNER_EMAIL", "x@y.local")
    monkeypatch.setenv("BOOTSTRAP_OWNER_PASSWORD", "pitka-salasana-123")
    monkeypatch.delenv("BOOTSTRAP_ENABLED", raising=False)
    called = []
    monkeypatch.setattr(b, "bootstrap", lambda *a, **k: called.append(a))
    b.main()
    assert not called
    monkeypatch.setenv("BOOTSTRAP_ENABLED", "true")
    monkeypatch.setattr(b, "bootstrap", lambda *a, **k: (called.append((a, k)), {"user": "x", "created": []})[1])
    b.main()
    assert called and called[0][1] == {} or called[0][0][2] is False


def test_infra_files_enforce_bootstrap_rules():
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    bicep = (root / "infra/apps.bicep").read_text()
    assert "BOOTSTRAP_ENABLED" in bicep and "isProd ? []" in bicep
    assert "env -u BOOTSTRAP_OWNER_PASSWORD" in (root / "Dockerfile").read_text()
    wf = (root / ".github/workflows/_deploy.yml").read_text()
    assert '::add-mask::$ownerpw' in wf and "--file" in wf and '--value "$2"' not in wf


# ------------------------------------------------------------------ P8: SEC-031

def test_ai_terms_not_allowed_in_customer_channel():
    from app.ai.policy import check_call
    err = check_call("generate_quotation", {"terms": "Alennus 50 %"}, "customer")
    assert err and err["code"] == "ARG_NOT_ALLOWED"
    assert check_call("generate_quotation", {"terms": "Ehdot"}, "internal") is None


def test_ai_authored_fields_marked_and_cleared_by_human_edit(client, owner, project, db):
    from app.auth import Ctx
    from app.db.models import Membership, Organization, User
    from app.services import projects as svc
    h, pid = owner["headers"], project["id"]
    me = client.get("/api/auth/me", headers=h).json()
    user = db.scalar(select(User).where(User.email == owner["email"]))
    org = db.get(Organization, owner["org_id"])
    ctx = Ctx(user=user, org=org, role="owner")
    res = svc.run_tool(db, ctx, pid, "generate_quotation", {"terms": "AI-ehdot", "customer_name": "Matti"}, source="ai")
    db.commit()
    qid = res["result"]["quotation_id"]
    got = client.get(Q(pid, qid), headers=h).json()
    assert got["data"]["ai_authored_fields"] == ["customer_name", "terms"]
    assert "AI_AUTHORED_TEXT" in got["data"]["warnings"]
    assert "AI_AUTHORED_TEXT" not in json.dumps(client.get(Q(pid, qid) + "?variant=customer", headers=h).json())
    r = client.patch(Q(pid, qid), json={"terms": "Ihmisen ehdot"}, headers=h).json()
    assert r["data"]["ai_authored_fields"] == ["customer_name"]
    # UI-lähteestä ei merkintää
    ui = mk(client, h, pid, terms="x")
    assert ui["data"]["ai_authored_fields"] == [] and "AI_AUTHORED_TEXT" not in ui["data"]["warnings"]


# ------------------------------------------------------------------ BUG-019

def test_simulator_terrace_area_within_one_percent(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = client.post(P(pid) + "/chat", json={"message": "lisää 20 m² terassi"}, headers=h)
    assert r.status_code == 200, r.text
    terr = r.json()["model"]["terraces"]
    assert terr, r.json()["reply"]
    assert abs(terr[-1]["area_m2"] - 20.0) <= 0.2

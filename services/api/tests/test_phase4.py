"""Vaihe 4: teollinen valmistus (tuotantotyöt, vapautusportti, konejonot, varasto, QR, laadunvalvonta, kuormat, reklamaatiot).

Kattaa tilakoneet, vapautusportin (ei ohitettavissa; hyväksyntöjen mitätöinti muutoksessa), varastotaseen ja ylijäämän
palautuksen, optimoinnin varastopätkillä (determinismi), QR-sisällön ja PDF:t, kuormajaon, roolit ja reklamaatioiden rajauksen.
Kirjasto on oikeasti aina production_blocked; "vihreä portti" simuloidaan monkeypatchilla (kuten test_phase3.unblocked).
"""
from __future__ import annotations

import uuid

import pytest
from logengine.model import MachiningKind
from logengine.production import Tolerances
from sqlalchemy import select

from conftest import login, make_user
from test_phase3 import (ACK, P, accept, accepted_customer, code, designer, invite, keys_in, mfr, new_project,  # noqa: F401
                         sent_quotation, unblocked)

J = "/api/production"
TOL = Tolerances(confirmed=True, length_mm=2.0, width_mm=1.0, height_mm=1.0, position_mm=2.0, source="testi")
ALL_OPS = [k.value for k in MachiningKind]


@pytest.fixture()
def green(monkeypatch, unblocked):
    """Simuloi vahvistetut tekniset tiedot: malli ei ole production_blocked ja toleranssit tunnetaan."""
    from app.services import production as prod
    from app.services import quality
    monkeypatch.setattr(prod, "load_tolerances", lambda m: TOL)
    monkeypatch.setattr(quality, "load_tolerances", lambda m: TOL)


def small_project(client, h, name="Pieni §17"):
    pid = new_project(client, h, name)
    r = client.post(f"{P(pid)}/tools/create_building", json={"width_mm": 2400, "depth_mm": 2400}, headers=h)
    assert r.status_code == 200, r.text
    return pid


def make_order(client, h, pid=None, confirm=True, customer_org=None):
    pid = pid or small_project(client, h)
    qid = sent_quotation(client, h, pid, send_to=customer_org)
    assert client.post(f"{P(pid)}/quotations/{qid}/accept", json=ACK, headers=h).status_code == 200
    oid = client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=h).json()["id"]
    if confirm:
        r = client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=h)
        assert r.status_code == 200, r.text
    return pid, oid


def new_job(client, h, oid, **kw):
    # BUG-039: puulaji (tai 'any') on pakollinen vapautukseen; oletuksena "any" ellei testi anna omaa
    r = client.post(f"{J}/jobs", json={"order_id": oid, "species": "any", **kw}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def verified_machine(client, h, **kw):
    body = {"name": f"CNC {uuid.uuid4().hex[:5]}", "kind": "joinery_cnc", "max_length_mm": 13000, "max_width_mm": 300,
            "max_height_mm": 400, "supported_operations": ALL_OPS, **kw}
    m = client.post(f"{J}/machines", json=body, headers=h)
    assert m.status_code == 201, m.text
    assert m.json()["status"] == "unverified"
    r = client.patch(f"{J}/machines/{m.json()['id']}", json={"status": "verified", "verification_source": "Testikäsikirja"},
                     headers=h)
    assert r.status_code == 200 and r.json()["status"] == "verified", r.text
    return r.json()


def approve_all(client, h, pid, machine_id):
    v = client.post(f"{J}/projects/{pid}/validations", json={"machine_profile_id": machine_id}, headers=h)
    assert v.status_code == 201 and v.json()["status"] == "passed", v.text
    assert v.json()["manual_checks"] == ["COLLISIONS"]
    a = client.post(f"{J}/validations/{v.json()['id']}/approve", json={"confirm_manual_checks": True}, headers=h)
    assert a.status_code == 200 and a.json()["approved"] is True, a.text
    s = client.post(f"{J}/projects/{pid}/approvals", json={"kind": "structural", "approver_name": "R. Suunnittelija",
                                                           "qualification": "RIL-pätevyys (testi)"}, headers=h)
    m = client.post(f"{J}/projects/{pid}/approvals", json={"kind": "manufacturing", "approver_name": "V. Teknikko"}, headers=h)
    assert s.status_code == 201 and m.status_code == 201, (s.text, m.text)
    return v.json(), s.json(), m.json()


def released_job(client, h, pid=None):
    pid, oid = make_order(client, h, pid)
    job = new_job(client, h, oid)
    mach = verified_machine(client, h)
    approve_all(client, h, pid, mach["id"])
    r = client.post(f"{J}/jobs/{job['id']}/release", json={}, headers=h)
    assert r.status_code == 200 and r.json()["status"] == "released", r.text
    return pid, oid, r.json(), mach


def reasons(r):
    return {x["code"] for x in r.json()["detail"]["details"]["reasons"]}


def labels(client, h, jid):
    r = client.get(f"{J}/jobs/{jid}/labels?limit=500", headers=h)
    assert r.status_code == 200
    return r.json()


def scan(client, h, token, step, expect=200):
    r = client.post(f"{J}/scan", json={"code": token, "step": step}, headers=h)
    assert r.status_code == expect, r.text
    return r.json()


# ------------------------------------------------------------------ koneprofiilit

def test_machine_profiles_generic_unverified_and_verification_rules(client, mfr, designer):
    r = client.post(f"{J}/machines", json={"name": "Katkaisusaha", "kind": "saw"}, headers=designer)
    assert r.status_code == 201
    m = r.json()
    assert m["status"] == "unverified" and m["adapter"] is None and m["max_length_mm"] is None
    assert code(client.post(f"{J}/machines", json={"name": "Katkaisusaha", "kind": "saw"}, headers=mfr["h"])) == "MACHINE_EXISTS"
    assert client.post(f"{J}/machines", json={"name": "x", "kind": "hundegger"}, headers=mfr["h"]).status_code == 422   # ei konekohtaisia
    assert client.post(f"{J}/machines", json={"name": "x", "kind": "saw", "supported_operations": ["lentää"]}, headers=mfr["h"]).status_code == 422
    assert client.post(f"{J}/machines", json={"name": "x", "kind": "saw", "max_length_mm": -5}, headers=mfr["h"]).status_code == 422
    mid = m["id"]
    # vahvistus: vain omistaja + lähde
    assert client.patch(f"{J}/machines/{mid}", json={"status": "verified", "verification_source": "käsikirja"}, headers=designer).status_code == 403
    assert client.patch(f"{J}/machines/{mid}", json={"status": "verified"}, headers=mfr["h"]).status_code == 422
    v = client.patch(f"{J}/machines/{mid}", json={"status": "verified", "verification_source": "Koneen käsikirja"}, headers=mfr["h"]).json()
    assert v["status"] == "verified" and v["verification_source"] == "Koneen käsikirja"
    # tekninen muutos palauttaa vahvistamattomaksi
    v = client.patch(f"{J}/machines/{mid}", json={"max_length_mm": 12500}, headers=designer).json()
    assert v["status"] == "unverified" and v["max_length_mm"] == 12500
    # nimen/aktiivisuuden muutos ei nollaa vahvistusta
    client.patch(f"{J}/machines/{mid}", json={"status": "verified", "verification_source": "Käsikirja 2"}, headers=mfr["h"])
    assert client.patch(f"{J}/machines/{mid}", json={"active": False}, headers=designer).json()["status"] == "verified"
    assert len(client.get(f"{J}/machines", headers=mfr["h"]).json()) == 1
    assert client.get(f"{J}/machines?active=true", headers=mfr["h"]).json() == []
    # muut organisaatiot eivät näe
    e, p, _ = make_user("owner")
    assert client.get(f"{J}/machines/{mid}", headers=login(client, e, p)).status_code == 404
    assert client.get(f"{J}/machines", headers=login(client, e, p)).json() == []


def test_adapter_interface_is_abstract_and_empty():
    from logengine.production import AdapterNotAvailable, MachineAdapter, get_adapter, registered_adapters
    assert registered_adapters() == []
    with pytest.raises(AdapterNotAvailable):
        get_adapter("weinmann")
    with pytest.raises(TypeError):
        MachineAdapter()


# ------------------------------------------------------------------ työ ja vapautusportti

def test_job_created_as_draft_and_release_refused_with_reasons(client, mfr, designer, unblocked):
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, designer, oid, note="Ensimmäinen erä")
    assert job["status"] == "draft" and job["number"].startswith("TYO-") and job["stale"] is False
    assert [s["kind"] for s in job["steps"]] == ["cutting", "planing", "machining", "quality", "packing", "loading"]
    assert all(s["estimate_basis"] == "simulated" and s["estimated_minutes"] > 0 for s in job["steps"])
    assert job["labels_total"] > 0 and job["release_check"]["ready"] is False
    assert code(client.post(f"{J}/jobs", json={"order_id": oid}, headers=mfr["h"])) == "JOB_EXISTS"
    r = client.post(f"{J}/jobs/{job['id']}/release", json={}, headers=mfr["h"])
    assert r.status_code == 409 and code(r) == "RELEASE_BLOCKED"
    assert reasons(r) == {"VALIDATION_NOT_APPROVED", "APPROVAL_MISSING_STRUCTURAL", "APPROVAL_MISSING_MANUFACTURING"}
    assert client.post(f"{J}/jobs/{job['id']}/release", json={}, headers=designer).status_code == 403   # vain owner
    assert client.post(f"{J}/jobs/{job['id']}/release", json={"ohita": True}, headers=mfr["h"]).status_code == 422  # ei ohitusta
    # kaikki vapautusyritykset auditoitu
    from app.db import SessionLocal
    from app.db.models import AuditLog
    s = SessionLocal()
    assert s.scalar(select(AuditLog.id).where(AuditLog.entity_id == job["id"],
                                              AuditLog.action == "production_job.release.refused")) is not None
    s.close()
    d = client.get(f"{J}/jobs/{job['id']}", headers=mfr["h"]).json()
    assert d["status"] == "draft" and d["release_check"]["ready"] is False


def test_job_for_unconfirmed_order_allowed_as_draft_but_not_released(client, mfr, green):
    pid, oid = make_order(client, mfr["h"], confirm=False)
    job = new_job(client, mfr["h"], oid)
    assert job["status"] == "draft"
    mach = verified_machine(client, mfr["h"])
    approve_all(client, mfr["h"], pid, mach["id"])
    r = client.post(f"{J}/jobs/{job['id']}/release", json={}, headers=mfr["h"])
    assert r.status_code == 409 and reasons(r) == {"ORDER_NOT_CONFIRMED"}
    assert client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=mfr["h"]).status_code == 200
    assert client.post(f"{J}/jobs/{job['id']}/release", json={}, headers=mfr["h"]).status_code == 200


def test_gate_blocks_on_production_blocked_validation_and_files(client, mfr):
    """Ilman monkeypatchia kirjasto on production_blocked: validointi epäonnistuu, vapautus ja tiedostovienti estyvät."""
    from app.services import sales
    pid = small_project(client, mfr["h"])
    # tilaus vaatii vahvistetun mallin → vahvista väliaikaisesti ohittamalla vain tilauksen portti
    import app.services.sales as ss
    orig = ss.production_reasons
    ss.production_reasons = lambda db, project: []
    try:
        pid, oid = make_order(client, mfr["h"], pid)
    finally:
        ss.production_reasons = orig
    assert sales.production_reasons is orig
    job = new_job(client, mfr["h"], oid)
    mach = verified_machine(client, mfr["h"])
    v = client.post(f"{J}/projects/{pid}/validations", json={"machine_profile_id": mach["id"]}, headers=mfr["h"]).json()
    assert v["status"] == "failed" and any(c["code"] == "MODEL_NOT_BLOCKED" and c["status"] == "failed" for c in v["checks"])
    a = client.post(f"{J}/validations/{v['id']}/approve", json={"confirm_manual_checks": True}, headers=mfr["h"])
    assert a.status_code == 409 and code(a) == "VALIDATION_NOT_PASSED"
    r = client.post(f"{J}/jobs/{job['id']}/release", json={}, headers=mfr["h"])
    assert r.status_code == 409 and code(r) == "PRODUCTION_BLOCKED" and "PRODUCTION_BLOCKED" in reasons(r)
    f = client.post(f"{J}/jobs/{job['id']}/manufacturing-files", json={"format": "btlx"}, headers=mfr["h"])
    assert f.status_code == 409 and code(f) == "PRODUCTION_BLOCKED"
    assert client.post(f"{J}/jobs/{job['id']}/manufacturing-files", json={"format": "gcode"}, headers=mfr["h"]).status_code == 422
    # luonnosviennit ovat sallittuja ja leimattuja
    c = client.get(f"{J}/jobs/{job['id']}/export/machining.json", headers=mfr["h"])
    assert c.status_code == 200 and c.json()["draft"] is True and "ei valmistukseen" in c.json()["stamp"]


def test_full_release_then_manufacturing_files_not_implemented(client, mfr, designer, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    assert job["released_at"] and job["status_label"] == "vapautettu"
    # sama portti: vapautettu mutta adapteria ei ole → 501, ei tiedostoa
    f = client.post(f"{J}/jobs/{job['id']}/manufacturing-files", json={"format": "btlx"}, headers=mfr["h"])
    assert f.status_code == 501 and code(f) == "NOT_IMPLEMENTED" and f.json()["detail"]["details"]["adapters"] == []
    assert client.post(f"{J}/jobs/{job['id']}/manufacturing-files", json={"format": "btlx"}, headers=designer).status_code == 403
    assert code(client.post(f"{J}/jobs/{job['id']}/release", json={}, headers=mfr["h"])) == "INVALID_STATE"
    # vapautus tallensi tilannekuvan (validointi + hyväksynnät)
    from app.db import SessionLocal
    from app.db.models import ProductionJob
    s = SessionLocal()
    snap = s.get(ProductionJob, uuid.UUID(job["id"])).release_snapshot
    s.close()
    assert set(snap["approvals"]) == {"structural", "manufacturing"} and snap["validation_id"]


def test_structural_approval_needs_qualification_and_owner(client, mfr, designer, green):
    pid = small_project(client, mfr["h"])
    body = {"kind": "structural", "approver_name": "R. Suunnittelija"}
    assert client.post(f"{J}/projects/{pid}/approvals", json=body, headers=mfr["h"]).status_code == 422     # pätevyys puuttuu
    ok = client.post(f"{J}/projects/{pid}/approvals", json={**body, "qualification": "RIL"}, headers=mfr["h"])
    assert ok.status_code == 201 and ok.json()["valid"] is True
    assert client.post(f"{J}/projects/{pid}/approvals", json={**body, "qualification": "RIL"}, headers=designer).status_code == 403
    assert client.post(f"{J}/projects/{pid}/approvals", json={"kind": "customer", "approver_name": "x"}, headers=mfr["h"]).status_code == 422
    # uusi hyväksyntä korvaa vanhan (vain yksi voimassa)
    client.post(f"{J}/projects/{pid}/approvals", json={**body, "qualification": "RIL"}, headers=mfr["h"])
    lst = client.get(f"{J}/projects/{pid}/approvals", headers=mfr["h"]).json()
    assert sorted(a["valid"] for a in lst) == [False, True]
    assert code(client.post(f"{J}/approvals/{ok.json()['id']}/revoke", json={}, headers=mfr["h"])) == "INVALID_STATE"   # jo korvattu
    cur = [a for a in lst if a["valid"]][0]
    rv = client.post(f"{J}/approvals/{cur['id']}/revoke", json={"reason": "Virheellinen"}, headers=mfr["h"])
    assert rv.status_code == 200 and rv.json()["valid"] is False and rv.json()["invalidated_reason"] == "Virheellinen"


def test_spec_change_invalidates_approvals_validation_and_holds_job(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    assert client.post(f"{P(pid)}/tools/set_roof_pitch", json={"pitch_deg": 25}, headers=mfr["h"]).status_code == 200
    ap = client.get(f"{J}/projects/{pid}/approvals", headers=mfr["h"]).json()
    assert ap and all(a["valid"] is False and a["invalidated_at"] for a in ap)
    assert all("Suunnitelma muuttui" in a["invalidated_reason"] for a in ap)
    vs = client.get(f"{J}/projects/{pid}/validations", headers=mfr["h"]).json()
    assert vs and all(v["valid"] is False and v["approved"] is False for v in vs)
    d = client.get(f"{J}/jobs/{jid}", headers=mfr["h"]).json()
    assert d["status"] == "on_hold" and d["stale"] is True and "Suunnitelma muuttui" in d["hold_reason"]
    rr = client.post(f"{J}/jobs/{jid}/release", json={}, headers=mfr["h"])
    assert rr.status_code == 409 and "STALE" in reasons(rr)
    # skannaus ja vaiheet estyvät
    tok = labels(client, mfr["h"], jid)[0]["token"]
    assert code(client.post(f"{J}/scan", json={"code": tok, "step": "cutting"}, headers=mfr["h"])) == "JOB_NOT_ACTIVE"
    events = client.get(f"{J}/jobs/{jid}/events", headers=mfr["h"]).json()
    assert "auto_hold" in [e["action"] for e in events]
    # undo palauttaa saman hashin, mutta mitätöinti ei peruunnu: hyväksynnät on tehtävä uudelleen
    assert client.post(f"{P(pid)}/undo", headers=mfr["h"]).status_code == 200
    assert all(a["valid"] is False for a in client.get(f"{J}/projects/{pid}/approvals", headers=mfr["h"]).json())
    rr = client.post(f"{J}/jobs/{jid}/release", json={}, headers=mfr["h"])
    assert rr.status_code == 409 and "STALE" not in reasons(rr) and "APPROVAL_MISSING_STRUCTURAL" in reasons(rr)
    approve_all(client, mfr["h"], pid, mach["id"])
    assert client.post(f"{J}/jobs/{jid}/release", json={}, headers=mfr["h"]).json()["status"] == "released"


def test_job_state_machine_hold_cancel_complete(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    assert code(client.post(f"{J}/jobs/{jid}/complete", json={}, headers=mfr["h"])) == "INVALID_STATE"      # released → complete ei
    assert client.post(f"{J}/jobs/{jid}/hold", json={}, headers=mfr["h"]).status_code == 422
    h = client.post(f"{J}/jobs/{jid}/hold", json={"note": "Odotetaan puutavaraa"}, headers=mfr["h"]).json()
    assert h["status"] == "on_hold" and h["hold_reason"] == "Odotetaan puutavaraa"
    assert client.post(f"{J}/jobs/{jid}/release", json={}, headers=mfr["h"]).json()["status"] == "released"      # portti auki
    assert client.post(f"{J}/jobs/{jid}/cancel", json={}, headers=mfr["h"]).status_code == 422
    c = client.post(f"{J}/jobs/{jid}/cancel", json={"note": "Tilaus muuttui"}, headers=mfr["h"]).json()
    assert c["status"] == "cancelled" and c["cancel_reason"] == "Tilaus muuttui"
    assert code(client.post(f"{J}/jobs/{jid}/release", json={}, headers=mfr["h"])) == "INVALID_STATE"
    # peruttu työ ei estä uutta samasta tilauksesta
    assert client.post(f"{J}/jobs", json={"order_id": oid}, headers=mfr["h"]).status_code == 201
    from app.db import SessionLocal
    from app.db.models import AuditLog, ProductionEvent
    s = SessionLocal()
    acts = [a.action for a in s.scalars(select(AuditLog).where(AuditLog.entity_id == jid).order_by(AuditLog.id))]
    assert acts[:2] == ["production_job.create", "production_job.release"] and "production_job.hold" in acts \
        and acts[-1] == "production_job.cancel"
    evs = [e.action for e in s.scalars(select(ProductionEvent).where(ProductionEvent.job_id == uuid.UUID(jid))
                                       .order_by(ProductionEvent.created_at))]
    assert evs[0] == "create" and "release" in evs and "hold" in evs
    s.close()


def test_order_cancel_cancels_jobs(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    assert client.post(f"/api/orders/{oid}/cancel", json={"note": "Asiakas perui"}, headers=mfr["h"]).status_code == 200
    d = client.get(f"{J}/jobs/{job['id']}", headers=mfr["h"]).json()
    assert d["status"] == "cancelled" and "Asiakas perui" in d["cancel_reason"]


# ------------------------------------------------------------------ skannaus, vaiheet, jonot

def test_scan_flow_step_state_machine_and_idempotency(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    ls = labels(client, mfr["h"], jid)
    n = len(ls)
    assert n == job["labels_total"] and len({l["token"] for l in ls}) == n and all(len(l["token"]) == 12 for l in ls)
    assert ls == sorted(ls, key=lambda l: (l["assembly_order"], l["number"]))
    # vaihe ei voi edetä ennen edellistä (hirsitasolla)
    assert code(client.post(f"{J}/scan", json={"code": ls[0]["token"], "step": "machining"}, headers=mfr["h"])) == "PREVIOUS_STEP_MISSING"
    assert client.post(f"{J}/scan", json={"code": "ei-ole-olemassa", "step": "cutting"}, headers=mfr["h"]).status_code == 404
    assert client.post(f"{J}/scan", json={"code": "!!", "step": "cutting"}, headers=mfr["h"]).status_code == 422
    # QR-URL kelpaa tunnisteena
    r = scan(client, mfr["h"], ls[0]["qr_url"], "cutting")
    assert r["duplicate"] is False and r["progress"] == {"done": 1, "total": n} and r["job"]["status"] == "in_progress"
    assert r["label"]["number"] == ls[0]["number"] and "token" not in r["label"]
    again = scan(client, mfr["h"], ls[0]["token"], "cutting")
    assert again["duplicate"] is True and again["progress"]["done"] == 1                    # idempotentti
    d = client.get(f"{J}/jobs/{jid}", headers=mfr["h"]).json()
    cut = d["steps"][0]
    assert cut["status"] == "in_progress" and cut["progress"] == {"done": 1, "total": n}
    f = client.post(f"{J}/jobs/{jid}/steps/cutting/finish", headers=mfr["h"])
    assert f.status_code == 409 and code(f) == "INCOMPLETE"
    for l in ls[1:]:
        scan(client, mfr["h"], l["token"], "cutting")
    d = client.get(f"{J}/jobs/{jid}", headers=mfr["h"]).json()
    assert d["steps"][0]["status"] == "done" and d["steps"][0]["finished_at"]            # viimeinen skannaus päättää vaiheen
    assert code(client.post(f"{J}/jobs/{jid}/steps/cutting/finish", headers=mfr["h"])) == "INVALID_STATE"
    # ohitus: vain planing/machining, syy pakollinen
    assert code(client.post(f"{J}/jobs/{jid}/steps/quality/skip", json={"note": "ohi"}, headers=mfr["h"])) == "NOT_SKIPPABLE"
    assert client.post(f"{J}/jobs/{jid}/steps/planing/skip", json={}, headers=mfr["h"]).status_code == 422
    sk = client.post(f"{J}/jobs/{jid}/steps/planing/skip", json={"note": "Valmis profiili"}, headers=mfr["h"]).json()
    assert sk["steps"][1]["status"] == "skipped"
    assert code(client.post(f"{J}/scan", json={"code": ls[0]["token"], "step": "planing"}, headers=mfr["h"])) == "STEP_SKIPPED"
    # työstö skannataan (planing ohitettu → ei vaadita)
    for l in ls:
        scan(client, mfr["h"], l["token"], "machining")
    assert client.get(f"{J}/jobs/{jid}", headers=mfr["h"]).json()["steps"][2]["status"] == "done"
    # complete vaatii kaikki vaiheet
    c = client.post(f"{J}/jobs/{jid}/complete", json={}, headers=mfr["h"])
    assert c.status_code == 409 and code(c) == "INCOMPLETE" and set(c.json()["detail"]["details"]["open_steps"]) == {"quality", "packing", "loading"}
    # skannaustapahtumat tapahtumalokissa ja auditoitu
    evs = client.get(f"{J}/jobs/{jid}/events?limit=200", headers=mfr["h"])
    assert int(evs.headers["x-total-count"]) > 2 * n and any(e["action"] == "scan" for e in evs.json())
    # toisen organisaation käyttäjä ei näe tunnistetta
    e, p, _ = make_user("owner")
    assert client.post(f"{J}/scan", json={"code": ls[0]["token"], "step": "cutting"}, headers=login(client, e, p)).status_code == 404


def test_full_job_completion_with_quality_packing_loading(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    ls = labels(client, mfr["h"], jid)
    for step in ("cutting", "planing", "machining"):
        for l in ls:
            scan(client, mfr["h"], l["token"], step)
    # laatuvaihe vaatii kirjatun tarkastuksen
    assert code(client.post(f"{J}/scan", json={"code": ls[0]["token"], "step": "quality"}, headers=mfr["h"])) == "INSPECTION_REQUIRED"
    for l in ls:
        items = [{"code": "LENGTH", "expected_mm": l["length_mm"], "measured_mm": l["length_mm"] + 1},
                 {"code": "PROFILE", "ok": True}, {"code": "MACHINING_OK", "ok": True}, {"code": "LABEL_READABLE", "ok": True}]
        r = client.post(f"{J}/jobs/{jid}/inspections", json={"step": "quality", "log_number": l["number"], "items": items},
                        headers=mfr["h"])
        assert r.status_code == 201 and r.json()["status"] == "passed", r.text
        scan(client, mfr["h"], l["token"], "quality")
    for step in ("packing", "loading"):
        for l in ls:
            scan(client, mfr["h"], l["token"], step)
    done = client.post(f"{J}/jobs/{jid}/complete", json={}, headers=mfr["h"])
    assert done.status_code == 200 and done.json()["status"] == "completed" and done.json()["completed_at"]
    assert all(s["status"] in ("done", "skipped") for s in done.json()["steps"])


def test_queues_per_machine_simulated_estimates(client, mfr, designer, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    saw = client.post(f"{J}/machines", json={"name": "Saha 1", "kind": "saw"}, headers=mfr["h"]).json()
    pl = client.post(f"{J}/machines", json={"name": "Höylä 1", "kind": "planer"}, headers=mfr["h"]).json()
    a = client.post(f"{J}/jobs/{jid}/steps/cutting/assign", json={"machine_profile_id": saw["id"]}, headers=designer)
    assert a.status_code == 200 and a.json()["steps"][0]["machine_name"] == "Saha 1" and a.json()["steps"][0]["queue_position"] == 1
    # väärä konelaji vaiheelle
    assert client.post(f"{J}/jobs/{jid}/steps/cutting/assign", json={"machine_profile_id": pl["id"]}, headers=mfr["h"]).status_code == 422
    assert client.post(f"{J}/jobs/{jid}/steps/planing/assign", json={"machine_profile_id": pl["id"]}, headers=mfr["h"]).status_code == 200
    # toinen työ samaan jonoon
    pid2, oid2 = make_order(client, mfr["h"])
    j2 = new_job(client, mfr["h"], oid2)
    mach2 = verified_machine(client, mfr["h"])
    approve_all(client, mfr["h"], pid2, mach2["id"])
    assert client.post(f"{J}/jobs/{j2['id']}/release", json={}, headers=mfr["h"]).status_code == 200
    client.post(f"{J}/jobs/{j2['id']}/steps/cutting/assign", json={"machine_profile_id": saw["id"]}, headers=mfr["h"])
    q = client.get(f"{J}/queues?machine_id={saw['id']}", headers=mfr["h"]).json()
    assert [i["job_id"] for i in q["items"]] == [jid, j2["id"]] and [i["position"] for i in q["items"]] == [1, 2]
    assert q["estimate_basis"] == "simulated" and all(i["estimate_basis"] == "simulated" for i in q["items"])
    assert q["estimated_minutes_by_machine"][saw["id"]] == sum(i["estimated_minutes"] for i in q["items"])
    # siirto jonon kärkeen
    client.post(f"{J}/jobs/{j2['id']}/steps/cutting/assign", json={"machine_profile_id": saw["id"], "position": 1}, headers=mfr["h"])
    q = client.get(f"{J}/queues?machine_id={saw['id']}", headers=mfr["h"]).json()
    assert q["items"][0]["job_id"] == j2["id"]
    allq = client.get(f"{J}/queues", headers=mfr["h"])
    assert allq.headers["x-total-count"] == "3"
    # poisto jonosta
    client.post(f"{J}/jobs/{jid}/steps/cutting/assign", json={"machine_profile_id": None}, headers=mfr["h"])
    assert [i["job_id"] for i in client.get(f"{J}/queues?machine_id={saw['id']}", headers=mfr["h"]).json()["items"]] == [j2["id"]]


# ------------------------------------------------------------------ laadunvalvonta

def test_quality_tolerance_missing_failed_deviation_flow(client, mfr, designer, green, monkeypatch):
    from app.services import quality
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    ls = labels(client, mfr["h"], jid)
    l0 = ls[0]
    cl = client.get(f"{J}/checklists", headers=mfr["h"]).json()
    assert {c["step"] for c in cl} == {"cutting", "planing", "machining", "quality", "packing", "loading"}
    items = [{"code": "LENGTH", "expected_mm": 1000, "measured_mm": 1001}, {"code": "END_SQUARE", "ok": True},
             {"code": "LABEL_PRESENT", "ok": True}]
    # toleranssi null → "toleranssi puuttuu"
    monkeypatch.setattr(quality, "load_tolerances", lambda m: None)
    r = client.post(f"{J}/jobs/{jid}/inspections", json={"step": "cutting", "log_number": l0["number"], "items": items}, headers=mfr["h"])
    assert r.status_code == 201 and r.json()["status"] == "tolerance_missing" and r.json()["tolerance_missing"] is True
    assert r.json()["items"][0]["message"] == "toleranssi puuttuu" and r.json()["deviation"] is None
    monkeypatch.setattr(quality, "load_tolerances", lambda m: TOL)
    r = client.post(f"{J}/jobs/{jid}/inspections", json={"step": "cutting", "log_number": l0["number"], "items": items}, headers=mfr["h"])
    assert r.json()["status"] == "passed"
    assert client.post(f"{J}/jobs/{jid}/inspections", json={"step": "cutting", "items": []}, headers=mfr["h"]).json()["status"] == "incomplete"
    # hylätty tarkastus avaa poikkeaman, joka estää hirren etenemisen
    bad = [{"code": "LENGTH", "expected_mm": 1000, "measured_mm": 1010}, {"code": "END_SQUARE", "ok": True},
           {"code": "LABEL_PRESENT", "ok": True}]
    r = client.post(f"{J}/jobs/{jid}/inspections", json={"step": "cutting", "log_number": l0["number"], "items": bad}, headers=mfr["h"])
    assert r.json()["status"] == "failed" and r.json()["deviation"]["status"] == "open"
    dev = r.json()["deviation"]["id"]
    s = client.post(f"{J}/scan", json={"code": l0["token"], "step": "cutting"}, headers=mfr["h"])
    assert s.status_code == 409 and code(s) == "OPEN_DEVIATION"
    # muut hirret etenevät
    scan(client, mfr["h"], ls[1]["token"], "cutting")
    # käsittely: ihmisen päätös, perustelu pakollinen; tuotantorooli ei päätä
    e, p, _ = make_user("production", org_id=mfr["org_id"])
    ph = login(client, e, p)
    assert client.post(f"{J}/deviations/{dev}/disposition", json={"action": "rework", "note": "Uusinta"}, headers=ph).status_code == 403
    assert client.post(f"{J}/deviations/{dev}/disposition", json={"action": "rework"}, headers=designer).status_code == 422
    assert code(client.post(f"{J}/deviations/{dev}/disposition", json={"action": "rework", "note": "x"}, headers=designer)) == "VALIDATION_ERROR"
    rw = client.post(f"{J}/deviations/{dev}/disposition", json={"action": "rework", "note": "Uusinta katkaisussa"}, headers=designer).json()
    assert rw["status"] == "rework" and rw["disposition_note"] == "Uusinta katkaisussa"
    assert code(client.post(f"{J}/deviations/{dev}/disposition", json={"action": "reject", "note": "Hylätään"}, headers=designer)) == "INVALID_STATE"
    assert client.post(f"{J}/scan", json={"code": l0["token"], "step": "cutting"}, headers=mfr["h"]).status_code == 409
    d = client.get(f"{J}/jobs/{jid}", headers=mfr["h"]).json()
    assert d["open_deviations"] == 1
    assert code(client.post(f"{J}/jobs/{jid}/complete", json={}, headers=mfr["h"])) in ("INCOMPLETE", "OPEN_DEVIATIONS")
    rs = client.post(f"{J}/deviations/{dev}/disposition", json={"action": "resolve", "note": "Uusi hirsi katkaistu"}, headers=designer).json()
    assert rs["status"] == "resolved"
    scan(client, mfr["h"], l0["token"], "cutting")
    # hylkäyspolku: open → rejected → resolved
    d2 = client.post(f"{J}/jobs/{jid}/deviations", json={"step": "machining", "log_number": ls[2]["number"],
                                                        "description": "Salvos väärässä paikassa", "severity": "critical"},
                     headers=ph)
    assert d2.status_code == 201 and d2.json()["status"] == "open"
    rj = client.post(f"{J}/deviations/{d2.json()['id']}/disposition", json={"action": "reject", "note": "Hylätty, uusintavalmistus"}, headers=mfr["h"]).json()
    assert rj["status"] == "rejected"
    assert client.get(f"{J}/jobs/{jid}/deviations?status=rejected", headers=ph).json()[0]["id"] == d2.json()["id"]
    assert client.post(f"{J}/jobs/{jid}/deviations", json={"step": "x", "description": "abc"}, headers=ph).status_code == 422
    assert len(client.get(f"{J}/jobs/{jid}/inspections", headers=ph).json()) == 4


# ------------------------------------------------------------------ varasto

def receive(client, h, raw="vaara-raw-210x288", length=12200, qty=1, **kw):
    r = client.post(f"{J}/inventory/receive", json={"kind": "raw", "raw_material_id": raw, "length_mm": length,
                                                    "quantity": qty, **kw}, headers=h)
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_inventory_receive_balance_scrap_and_idempotency(client, mfr, designer):
    a = receive(client, mfr["h"], qty=5, location="A1", batch="E-1", species="spruce", idempotency_key="LAHETE-1")
    assert a["quantity_on_hand"] == 5 and a["quantity_available"] == 5 and a["duplicate"] is False
    again = client.post(f"{J}/inventory/receive", json={"kind": "raw", "raw_material_id": "vaara-raw-210x288", "length_mm": 12200,
                                                        "quantity": 5, "location": "A1", "batch": "E-1", "species": "spruce",
                                                        "idempotency_key": "LAHETE-1"}, headers=mfr["h"])
    assert again.status_code == 200 and again.json()["duplicate"] is True and again.json()["quantity_on_hand"] == 5
    b = receive(client, mfr["h"], qty=3, location="A1", batch="E-1", species="spruce")        # sama erä → saldo kasvaa
    assert b["id"] == a["id"] and b["quantity_on_hand"] == 8
    c = receive(client, mfr["h"], qty=2, location="B2")                                       # eri erä
    assert c["id"] != a["id"]
    assert client.post(f"{J}/inventory/receive", json={"kind": "raw", "raw_material_id": "tuntematon", "length_mm": 5000, "quantity": 1},
                       headers=mfr["h"]).status_code == 422
    assert client.post(f"{J}/inventory/receive", json={"kind": "profile", "length_mm": 5000, "quantity": 1}, headers=mfr["h"]).status_code == 422
    assert client.post(f"{J}/inventory/receive", json={"kind": "raw", "raw_material_id": "vaara-raw-210x288", "length_mm": 5000,
                                                       "quantity": 0}, headers=mfr["h"]).status_code == 422
    p = client.post(f"{J}/inventory/receive", json={"kind": "profile", "profile_id": "vaara-stabil-202x260", "length_mm": 4000,
                                                    "quantity": 4}, headers=mfr["h"])
    assert p.status_code == 201 and p.json()["raw_material_id"] == "vaara-raw-210x288" and p.json()["profile_id"] == "vaara-stabil-202x260"
    lst = client.get(f"{J}/inventory/items?raw_material_id=vaara-raw-210x288&min_length_mm=10000", headers=mfr["h"])
    assert lst.headers["x-total-count"] == "2" and {i["id"] for i in lst.json()} == {a["id"], c["id"]}
    # hylky: saldo ei mene negatiiviseksi
    over = client.post(f"{J}/inventory/items/{a['id']}/scrap", json={"quantity": 9, "reason": "Kosteusvaurio"}, headers=designer)
    assert over.status_code == 409 and code(over) == "INSUFFICIENT_STOCK"
    ok = client.post(f"{J}/inventory/items/{a['id']}/scrap", json={"quantity": 2, "reason": "Kosteusvaurio"}, headers=designer).json()
    assert ok["quantity_on_hand"] == 6
    mv = client.get(f"{J}/inventory/movements?item_id={a['id']}", headers=mfr["h"]).json()
    assert [m["kind"] for m in mv] == ["scrap", "receipt", "receipt"] and mv[0]["on_hand_after"] == 6
    e, pw, _ = make_user("production", org_id=mfr["org_id"])
    ph = login(client, e, pw)
    assert client.post(f"{J}/inventory/items/{a['id']}/scrap", json={"quantity": 1, "reason": "xxx"}, headers=ph).status_code == 403
    assert receive(client, ph, qty=1, location="B2")["quantity_on_hand"] == 3               # vastaanotto sallittu tuotantoroolille
    # eristys organisaatioiden välillä
    e2, p2, _ = make_user("owner")
    h2 = login(client, e2, p2)
    assert client.get(f"{J}/inventory/items/{a['id']}", headers=h2).status_code == 404
    assert client.get(f"{J}/inventory/items", headers=h2).json() == []


def test_cutting_plan_uses_inventory_first_is_deterministic_and_reserve_issue_return(client, mfr, designer, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    base = client.get(f"{J}/jobs/{jid}/cutting-plan?use_inventory=false", headers=mfr["h"]).json()
    assert base["inventory_bars"] == [] and base["summary"]["new_bars"] >= 1 and "ei valmistukseen" in base["stamp"]
    # kaksi pitkää aihiota + yksi liian lyhyt
    big = receive(client, mfr["h"], length=12200, qty=1, location="X")
    short = receive(client, mfr["h"], length=500, qty=3, location="Y")
    with_inv = client.get(f"{J}/jobs/{jid}/cutting-plan", headers=mfr["h"]).json()
    again = client.get(f"{J}/jobs/{jid}/cutting-plan", headers=mfr["h"]).json()
    assert with_inv == again                                                                     # determinismi
    s = with_inv["summary"]
    assert s["inventory_bars_used"] >= 1 and s["new_bars"] <= base["summary"]["new_bars"]
    assert set(s["inventory_used"]) <= {big["id"], short["id"]}
    assert short["id"] not in s["inventory_used"]                                                # 500 mm pätkät eivät mahdu
    placed = [p["log_id"] for b in with_inv["inventory_bars"] + with_inv["new_bars"] for p in b["pieces"]]
    assert len(placed) == len(set(placed)) == job["labels_total"]
    # varaus: vapaa saldo pienenee, varattua ei voi hylätä
    rs = client.post(f"{J}/jobs/{jid}/stock/reserve", json={}, headers=mfr["h"])
    assert rs.status_code == 200, rs.text
    assert rs.json()["summary"] == s
    it = client.get(f"{J}/inventory/items/{big['id']}", headers=mfr["h"]).json()
    assert it["quantity_reserved"] == 1 and it["quantity_available"] == 0 and it["quantity_on_hand"] == 1
    assert code(client.post(f"{J}/jobs/{jid}/stock/reserve", json={}, headers=mfr["h"])) == "ALREADY_RESERVED"
    assert code(client.post(f"{J}/inventory/items/{big['id']}/scrap", json={"quantity": 1, "reason": "Hylky"}, headers=mfr["h"])) == "INSUFFICIENT_STOCK"
    # otto vaatii katkaisun aloituksen
    assert code(client.post(f"{J}/jobs/{jid}/stock/issue", headers=mfr["h"])) == "CUTTING_NOT_STARTED"
    ls = labels(client, mfr["h"], jid)
    scan(client, mfr["h"], ls[0]["token"], "cutting")
    assert client.post(f"{J}/jobs/{jid}/stock/issue", headers=mfr["h"]).json() == {"issued_items": len(s["inventory_used"])}
    it = client.get(f"{J}/inventory/items/{big['id']}", headers=mfr["h"]).json()
    assert it["quantity_on_hand"] == 0 and it["quantity_reserved"] == 0
    # ylijäämän palautus vaatii valmiin katkaisun, kerran
    assert code(client.post(f"{J}/jobs/{jid}/stock/return-offcuts", headers=mfr["h"])) == "CUTTING_NOT_DONE"
    for l in ls[1:]:
        scan(client, mfr["h"], l["token"], "cutting")
    ret = client.post(f"{J}/jobs/{jid}/stock/return-offcuts", headers=mfr["h"])
    assert ret.status_code == 200, ret.text
    returned = ret.json()["returned"]
    expected = s["reusable_offcuts"]
    assert sum(r["quantity"] for r in returned) == len(expected) and returned
    assert code(client.post(f"{J}/jobs/{jid}/stock/return-offcuts", headers=mfr["h"])) == "ALREADY_RETURNED"
    items = client.get(f"{J}/inventory/items?raw_material_id=vaara-raw-210x288&limit=200", headers=mfr["h"]).json()
    off = [i for i in items if i["source"] == "offcut"]
    assert off and all(i["batch"] == job["number"] and i["length_mm"] >= 1000 for i in off)
    assert sum(i["quantity_on_hand"] for i in off) == len(expected)
    # tapahtumaloki: varaus, otto, palautus
    kinds = {m["kind"] for m in client.get(f"{J}/inventory/movements?job_id={jid}&limit=200", headers=mfr["h"]).json()}
    assert {"reserve", "issue", "return_offcut"} <= kinds
    # uusi työ käyttää palautetun ylijäämän (pätkä takaisin kiertoon)
    pid2, oid2 = make_order(client, mfr["h"], small_project(client, mfr["h"], "Toinen"))
    j2 = new_job(client, mfr["h"], oid2)
    p2 = client.get(f"{J}/jobs/{j2['id']}/cutting-plan", headers=mfr["h"]).json()
    assert set(p2["summary"]["inventory_used"]) & {i["id"] for i in off}


def test_reservation_released_on_cancel_and_insufficient_stock_rollback(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    big = receive(client, mfr["h"], length=12200, qty=2)
    assert client.post(f"{J}/jobs/{jid}/stock/reserve", json={}, headers=mfr["h"]).status_code == 200
    reserved = client.get(f"{J}/inventory/items/{big['id']}", headers=mfr["h"]).json()["quantity_reserved"]
    assert reserved >= 1
    st = client.get(f"{J}/jobs/{jid}/stock", headers=mfr["h"]).json()
    assert st["reservations"] and st["reservations"][0]["status"] == "reserved"
    assert client.post(f"{J}/jobs/{jid}/stock/release-reservation", headers=mfr["h"]).json() == {"released_items": 1}
    assert client.get(f"{J}/inventory/items/{big['id']}", headers=mfr["h"]).json()["quantity_reserved"] == 0
    assert client.post(f"{J}/jobs/{jid}/stock/reserve", json={}, headers=mfr["h"]).status_code == 200    # uusi varaus sallittu
    assert client.post(f"{J}/jobs/{jid}/cancel", json={"note": "Peruttu testissä"}, headers=mfr["h"]).status_code == 200
    it = client.get(f"{J}/inventory/items/{big['id']}", headers=mfr["h"]).json()
    assert it["quantity_reserved"] == 0 and it["quantity_on_hand"] == 2


def test_reserve_requires_released_job(client, mfr, unblocked):
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    receive(client, mfr["h"])
    assert code(client.post(f"{J}/jobs/{job['id']}/stock/reserve", json={}, headers=mfr["h"])) == "INVALID_STATE"
    # suunnitelman voi silti esikatsella luonnoksena
    assert client.get(f"{J}/jobs/{job['id']}/cutting-plan", headers=mfr["h"]).status_code == 200


# ------------------------------------------------------------------ QR, tarrat, kokoonpano, viennit

def test_qr_labels_content_and_pdfs(client, mfr, unblocked):
    from app.exports.production_pdf import qr_matrix
    from app.config import get_settings
    import segno
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    jid = job["id"]
    ls = labels(client, mfr["h"], jid)
    base = get_settings().PUBLIC_BASE_URL.rstrip("/")
    for l in ls:
        assert l["qr_url"] == f"{base}/q/{l['token']}"
        assert set(l) == {"id", "log_id", "number", "floor_id", "wall_id", "course", "assembly_order", "profile_id", "length_mm",
                          "token", "qr_url"}
    # QR-sisältö = lyhyt URL, ei henkilötietoja (tilauksen asiakasnimi, osoite jne. eivät ole mukana)
    assert all(len(l["qr_url"]) < 60 for l in ls)
    m = qr_matrix(ls[0]["qr_url"])
    assert m == [list(r) for r in segno.make(ls[0]["qr_url"], error="m", micro=False).matrix] and len(m) >= 21
    for layout in ("a4", "roll"):
        r = client.get(f"{J}/jobs/{jid}/labels.pdf?layout={layout}", headers=mfr["h"])
        assert r.status_code == 200 and r.content.startswith(b"%PDF") and r.headers["content-type"] == "application/pdf"
        assert f"tarrat-{layout}" in r.headers["content-disposition"] and len(r.content) > 1500
    a4 = client.get(f"{J}/jobs/{jid}/labels.pdf", headers=mfr["h"]).content
    assert a4.count(b"/Type /Page\n") + a4.count(b"/Type /Page ") >= (len(ls) + 23) // 24
    assert client.get(f"{J}/jobs/{jid}/labels.pdf?layout=x", headers=mfr["h"]).status_code == 422
    asm = client.get(f"{J}/jobs/{jid}/assembly-instructions.pdf", headers=mfr["h"])
    assert asm.status_code == 200 and asm.content.startswith(b"%PDF")
    seq = client.get(f"{J}/jobs/{jid}/assembly", headers=mfr["h"]).json()
    ids = [l["log_id"] for f in seq["sequence"] for c in f["courses"] for w in c["walls"] for l in w["logs"]]
    assert sorted(ids) == sorted(l["log_id"] for l in ls) and "ei valmistukseen" in seq["stamp"]
    # luonnostilassa leima PDF:ssä (työn tila ohjaa)
    from app.exports.production_pdf import labels_pdf
    data = [{"number": 1, "log_id": "L1", "wall_id": "W1", "floor_id": "F0", "course": 0, "assembly_order": 1, "token": "abcdefghijkl"}]
    d = labels_pdf(job_number="TYO-1", project_name="P", version=1, labels=data, base_url="http://x", draft=True)
    r_ = labels_pdf(job_number="TYO-1", project_name="P", version=1, labels=data, base_url="http://x", draft=False)
    assert d != r_ and d.startswith(b"%PDF")


def test_draft_exports_csv_json_stamped_and_deterministic(client, mfr, unblocked):
    import csv
    import io
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    jid = job["id"]
    for kind in ("cutting.csv", "machining.csv"):
        r = client.get(f"{J}/jobs/{jid}/export/{kind}", headers=mfr["h"])
        assert r.status_code == 200 and "luonnos" in r.headers["content-disposition"]
        rows = list(csv.DictReader(io.StringIO(r.text)))
        assert rows and all(x["stamp"] == "LUONNOS – ei valmistukseen" for x in rows)
        assert client.get(f"{J}/jobs/{jid}/export/{kind}", headers=mfr["h"]).text == r.text
    cj = client.get(f"{J}/jobs/{jid}/export/cutting.json", headers=mfr["h"]).json()
    assert cj["draft"] is True and "ei valmistukseen" in cj["stamp"] and cj["pieces"]
    mj = client.get(f"{J}/jobs/{jid}/export/machining.json", headers=mfr["h"]).json()
    assert mj["draft"] is True and mj["operations"]
    assert client.get(f"{J}/jobs/{jid}/export/packing.csv", headers=mfr["h"]).status_code == 404       # ei vielä suunnitelmaa
    assert client.get(f"{J}/jobs/{jid}/export/btlx", headers=mfr["h"]).status_code == 404               # ei valmistustiedostoja GET:llä
    assert client.get(f"{J}/jobs/{jid}/export/part.dxf", headers=mfr["h"]).status_code == 404


# ------------------------------------------------------------------ pakkaus ja kuormat

def test_packing_loads_and_shipment_link(client, mfr, green):
    # BUG-042: toimitukset luodaan vain vapautetulle työlle
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    assert client.get(f"{J}/jobs/{jid}/packing-plan", headers=mfr["h"]).status_code == 404
    pk = client.post(f"{J}/jobs/{jid}/packing-plan", json={"max_logs_per_bundle": 7}, headers=mfr["h"]).json()
    assert pk["logs_total"] == job["labels_total"] and pk["draft"] is True and pk["weight_kg"] is None
    assert "ei valmistukseen" in pk["stamp"] and "Paino puuttuu" in pk["weight_note"]
    assert all(len(b["log_ids"]) <= 7 for b in pk["bundles"]) and sum(len(b["log_ids"]) for b in pk["bundles"]) == pk["logs_total"]
    assert pk["bundles"][0]["assembly_from"] <= pk["bundles"][-1]["assembly_to"]
    assert client.post(f"{J}/jobs/{jid}/packing-plan", json={"max_logs_per_bundle": 0}, headers=mfr["h"]).status_code == 422
    csv_ = client.get(f"{J}/jobs/{jid}/export/packing.csv", headers=mfr["h"])
    assert csv_.status_code == 200 and csv_.text.count("\r\n") == len(pk["bundles"]) + 1
    # kuormat: oletusrajat (esimerkki) → yksi kuorma; pienet rajat → monta
    one = client.post(f"{J}/jobs/{jid}/load-plan", json={}, headers=mfr["h"]).json()
    assert one["limits_source"] == "default_example" and len(one["loads"]) == 1 and one["draft"] is True
    many = client.post(f"{J}/jobs/{jid}/load-plan", json={"max_length_mm": 13600, "max_weight_kg": 1000, "max_volume_m3": 0.5}, headers=mfr["h"]).json()
    assert many["limits_source"] == "request" and len(many["loads"]) > 1
    assert sorted(b for l in many["loads"] for b in l["bundle_numbers"]) == [b["number"] for b in pk["bundles"]]
    assert sum(l["logs_count"] for l in many["loads"]) == pk["logs_total"]
    assert all(l["volume_m3"] <= 0.5 + 1e-9 or l["over_limit"] for l in many["loads"])
    assert client.get(f"{J}/jobs/{jid}/load-plan", headers=mfr["h"]).json()["loads"] == many["loads"]
    # liian lyhyt pituusraja → over_limit, kytkentä estyy
    bad = client.post(f"{J}/jobs/{jid}/load-plan", json={"max_length_mm": 100}, headers=mfr["h"]).json()
    assert all(l["over_limit"] for l in bad["loads"]) and bad["limits_source"] == "mixed"
    assert code(client.post(f"{J}/jobs/{jid}/load-plan/link-shipments", headers=mfr["h"])) == "LOAD_OVER_LIMIT"
    client.post(f"{J}/jobs/{jid}/packing-plan", json={"max_logs_per_bundle": 2}, headers=mfr["h"])   # pienemmät nipuet
    many = client.post(f"{J}/jobs/{jid}/load-plan", json={"max_volume_m3": 0.5}, headers=mfr["h"]).json()
    assert not any(l["over_limit"] for l in many["loads"])
    n = len(many["loads"])
    lk = client.post(f"{J}/jobs/{jid}/load-plan/link-shipments", headers=mfr["h"])
    assert lk.status_code == 201 and all(l["shipment_id"] for l in lk.json()["loads"])
    shs = client.get(f"/api/orders/{oid}/shipments", headers=mfr["h"]).json()
    assert len(shs) == n and {s["tracking_note"] for s in shs} == {f"Kuorma {i}/{n}" for i in range(1, n + 1)}
    assert all(s["status"] == "planned" for s in shs)
    again = client.post(f"{J}/jobs/{jid}/load-plan/link-shipments", headers=mfr["h"])           # idempotentti: ei uusia toimituksia
    assert again.status_code == 201 and len(client.get(f"/api/orders/{oid}/shipments", headers=mfr["h"]).json()) == n
    assert code(client.post(f"{J}/jobs/{jid}/packing-plan", json={}, headers=mfr["h"])) == "LOADS_LINKED"
    assert code(client.post(f"{J}/jobs/{jid}/load-plan", json={}, headers=mfr["h"])) == "LOADS_LINKED"


def test_link_shipments_needs_confirmed_order(client, mfr, unblocked):
    pid, oid = make_order(client, mfr["h"], confirm=False)
    job = new_job(client, mfr["h"], oid)
    client.post(f"{J}/jobs/{job['id']}/load-plan", json={}, headers=mfr["h"])
    assert code(client.post(f"{J}/jobs/{job['id']}/load-plan/link-shipments", headers=mfr["h"])) == "INVALID_STATE"


# ------------------------------------------------------------------ roolit ja luottamusrajat

def test_production_role_invitation_scan_only_and_boundaries(client, mfr, designer, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    # kutsu vain valmistajan omistajalta, ei lisäkenttiä
    assert client.post("/api/invitations", json={"email": "t1@example.test", "purpose": "production"}, headers=designer).status_code == 403
    assert client.post("/api/invitations", json={"email": "t1@example.test", "purpose": "production", "commission_pct": 5},
                       headers=mfr["h"]).status_code == 422
    inv = invite(client, mfr["h"], purpose="production", name="Tuotanto Testaaja")
    r = accept(client, inv)
    assert r.status_code == 201 and r.json()["role"] == "production" and r.json()["organization"]["id"] == str(mfr["org_id"])
    ph = {"Authorization": f"Bearer {r.json()['token']}"}
    # sallittu: luku, skannaus, tarkastus
    assert client.get(f"{J}/jobs", headers=ph).status_code == 200
    assert client.get(f"{J}/jobs/{jid}", headers=ph).json()["id"] == jid
    ls = labels(client, ph, jid)
    scan(client, ph, ls[0]["token"], "cutting")
    assert client.get(f"{J}/queues", headers=ph).status_code == 200
    assert client.get(f"{J}/inventory/items", headers=ph).status_code == 200
    assert client.post(f"{J}/jobs/{jid}/inspections", json={"step": "cutting", "log_number": ls[1]["number"],
                                                            "items": [{"code": "END_SQUARE", "ok": True}]}, headers=ph).status_code == 201
    # kielletty: luonti, vapautus, hyväksynnät, peruutus, koneet, kuormat, reklamaatiot, projektin muutos
    assert client.post(f"{J}/jobs", json={"order_id": oid}, headers=ph).status_code == 403
    assert client.post(f"{J}/jobs/{jid}/release", json={}, headers=ph).status_code == 403
    assert client.post(f"{J}/jobs/{jid}/cancel", json={"note": "xxx"}, headers=ph).status_code == 403
    assert client.post(f"{J}/projects/{pid}/approvals", json={"kind": "manufacturing", "approver_name": "xx"}, headers=ph).status_code == 403
    assert client.post(f"{J}/projects/{pid}/validations", json={}, headers=ph).status_code == 403
    assert client.post(f"{J}/machines", json={"name": "Z", "kind": "saw"}, headers=ph).status_code == 403
    assert client.post(f"{J}/jobs/{jid}/load-plan", json={}, headers=ph).status_code == 403
    assert client.post(f"{J}/jobs/{jid}/packing-plan", json={}, headers=ph).status_code == 403
    assert client.post(f"{J}/jobs/{jid}/stock/reserve", json={}, headers=ph).status_code == 403
    assert client.post(f"{J}/jobs/{jid}/steps/planing/skip", json={"note": "xxx"}, headers=ph).status_code == 403
    assert client.post("/api/claims", json={"order_id": oid, "description": "xxx"}, headers=ph).status_code == 403
    assert client.post(f"{P(pid)}/tools/set_roof_pitch", json={"pitch_deg": 20}, headers=ph).status_code == 403
    # tilaukset asiakasnäkymänä (ei provisiota/sisäisiä), tarjouksissa ei sisäisiä
    o = client.get(f"/api/orders/{oid}", headers=ph)
    assert o.status_code == 200 and not ({"commission_cents", "internal_notes", "spec_hash"} & keys_in(o.json()))
    q = client.get(f"{P(pid)}/quotations", headers=ph)
    assert q.status_code == 200 and not ({"internal_lines", "internal_total_eur", "margin_pct"} & keys_in(q.json()))
    # jäsenyys ei vuoda toiseen organisaatioon
    e2, p2, _ = make_user("owner")
    h2 = login(client, e2, p2)
    assert client.get(f"{J}/jobs/{jid}", headers=h2).status_code == 404 and client.get(f"{J}/jobs", headers=h2).json() == []
    assert client.get(f"{J}/jobs/{jid}/labels.pdf", headers=h2).status_code == 404
    assert client.get(f"{J}/jobs/{jid}/export/cutting.csv", headers=h2).status_code == 404


def test_non_manufacturer_orgs_and_viewer_have_no_production_access(client, mfr, unblocked):
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    ev, pv, _ = make_user("viewer", org_id=mfr["org_id"])
    vh = login(client, ev, pv)
    assert client.get(f"{J}/jobs", headers=vh).status_code == 403
    assert client.get(f"{J}/jobs/{job['id']}", headers=vh).status_code == 403
    assert client.post(f"{J}/scan", json={"code": "abcdefghijkl", "step": "cutting"}, headers=vh).status_code == 403
    for kind in ("customer", "reseller"):
        e, p, _ = make_user("owner", kind=kind)
        h = login(client, e, p)
        assert client.get(f"{J}/jobs", headers=h).status_code == 403
        assert client.get(f"{J}/machines", headers=h).status_code == 403
        assert client.get(f"{J}/inventory/items", headers=h).status_code == 403
    assert client.get(f"{J}/jobs").status_code == 401
    # pagination: limit 0 / liian suuri hylätään
    assert client.get(f"{J}/jobs?limit=0", headers=mfr["h"]).status_code == 422
    assert client.get(f"{J}/jobs?limit=201", headers=mfr["h"]).status_code == 422
    lst = client.get(f"{J}/jobs?limit=1&offset=0", headers=mfr["h"])
    assert lst.headers["x-total-count"] == "1" and lst.json()[0]["order_number"]


def test_job_list_filters_and_stale_flag(client, mfr, unblocked):
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    assert [j["id"] for j in client.get(f"{J}/jobs?status=draft&order_id={oid}", headers=mfr["h"]).json()] == [job["id"]]
    assert client.get(f"{J}/jobs?status=released", headers=mfr["h"]).json() == []
    assert client.get(f"{J}/jobs?status=bogus", headers=mfr["h"]).status_code == 422
    assert client.post(f"{P(pid)}/tools/set_roof_pitch", json={"pitch_deg": 22}, headers=mfr["h"]).status_code == 200
    one = client.get(f"{J}/jobs", headers=mfr["h"]).json()[0]
    assert one["stale"] is True and one["status"] == "draft"          # luonnos ei pysähdy, mutta on vanhentunut


# ------------------------------------------------------------------ reklamaatiot

def _delivered_customer_order(client, mfr):
    pid = small_project(client, mfr["h"])
    inv, acc, ch = accepted_customer(client, mfr["h"], project_id=pid)
    org = acc["organization"]["id"]
    qid = sent_quotation(client, mfr["h"], pid, send_to=org)
    assert client.post(f"/api/portal/projects/{pid}/quotations/{qid}/accept", json=ACK, headers=ch).status_code == 200
    oid = client.post(f"{P(pid)}/quotations/{qid}/order", json={}, headers=mfr["h"]).json()["id"]
    assert client.post(f"/api/orders/{oid}/confirm", json=ACK, headers=mfr["h"]).status_code == 200
    return pid, oid, ch, org


def test_claims_customer_scope_state_machine_and_visibility(client, mfr, designer, unblocked):
    pid, oid, ch, org = _delivered_customer_order(client, mfr)
    # ennen toimitusta ei reklamaatiota
    r = client.post(f"/api/portal/orders/{oid}/claims", json={"description": "Hirsi on vino"}, headers=ch)
    assert r.status_code == 409 and code(r) == "NOT_DELIVERED"
    sh = client.post(f"/api/orders/{oid}/shipments", json={}, headers=mfr["h"]).json()["id"]
    client.post(f"/api/orders/{oid}/shipments/{sh}/dispatch", json={}, headers=mfr["h"])
    r = client.post(f"/api/portal/orders/{oid}/claims", json={"description": "Hirsi 0012 on vino", "shipment_id": sh, "log_number": 12}, headers=ch)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["number"].startswith("REK-") and c["status"] == "open" and c["log_number"] == 12 and c["shipment_id"] == sh
    assert "internal_notes" not in c and "customer_org_id" not in c
    cid = c["id"]
    # vieras toimitus / tuntematon tilaus
    assert client.post(f"/api/portal/orders/{oid}/claims", json={"description": "xxx", "shipment_id": str(uuid.uuid4())}, headers=ch).status_code == 404
    assert client.post(f"/api/portal/orders/{uuid.uuid4()}/claims", json={"description": "xxx"}, headers=ch).status_code == 404
    assert client.post(f"/api/portal/orders/{oid}/claims", json={"description": "ab"}, headers=ch).status_code == 422
    # toinen asiakas ei pääse (BUG-023-rajaus)
    _, acc2, ch2 = accepted_customer(client, mfr["h"], project_id=pid)
    assert client.post(f"/api/portal/orders/{oid}/claims", json={"description": "Yritys"}, headers=ch2).status_code == 404
    assert client.get(f"/api/claims/{cid}", headers=ch2).status_code == 404
    assert client.get("/api/claims", headers=ch2).json() == []
    assert client.get(f"/api/claims/{cid}", headers=ch).json()["id"] == cid
    assert [x["id"] for x in client.get("/api/claims", headers=ch).json()] == [cid]
    # asiakas ei voi käsitellä
    for act in ("start", "resolve", "reject"):
        assert client.post(f"/api/claims/{cid}/{act}", json={"note": "xxxx"}, headers=ch).status_code == 403
    # valmistaja: sisäiset huomautukset eivät vuoda asiakkaalle
    lst = client.get("/api/claims", headers=mfr["h"])
    assert lst.headers["x-total-count"] == "1" and lst.json()[0]["customer_org_id"] == org
    st = client.post(f"/api/claims/{cid}/start", json={"internal_notes": "SISAINEN-REKLAMAATIO"}, headers=designer).json()
    assert st["status"] == "in_progress" and st["internal_notes"] == "SISAINEN-REKLAMAATIO"
    assert code(client.post(f"/api/claims/{cid}/start", json={}, headers=mfr["h"])) == "INVALID_STATE"
    assert client.post(f"/api/claims/{cid}/resolve", json={}, headers=mfr["h"]).status_code == 422
    seen = client.get(f"/api/claims/{cid}", headers=ch)
    assert seen.json()["status"] == "in_progress" and "SISAINEN-REKLAMAATIO" not in seen.text
    assert not ({"internal_notes", "customer_org_id", "filed_via"} & keys_in(seen.json()))
    res = client.post(f"/api/claims/{cid}/resolve", json={"note": "Korvaava hirsi lähetetään"}, headers=mfr["h"]).json()
    assert res["status"] == "resolved" and res["resolution"] == "Korvaava hirsi lähetetään" and res["resolved_at"]
    final = client.get(f"/api/claims/{cid}", headers=ch).json()
    assert final["resolution"] == "Korvaava hirsi lähetetään" and [e["to_status"] for e in final["events"]] == ["open", "in_progress", "resolved"]
    assert "SISAINEN-REKLAMAATIO" not in str(final)
    assert code(client.post(f"/api/claims/{cid}/reject", json={"note": "xxxx"}, headers=mfr["h"])) == "INVALID_STATE"
    # valmistajan oma reklamaatio ja hylkäys
    c2 = client.post("/api/claims", json={"order_id": oid, "description": "Toimituksessa puutteita", "internal_notes": "S"}, headers=designer)
    assert c2.status_code == 201 and c2.json()["filed_via"] == "staff"
    rj = client.post(f"/api/claims/{c2.json()['id']}/reject", json={"note": "Ei kuulu takuun piiriin"}, headers=mfr["h"]).json()
    assert rj["status"] == "rejected"
    assert len(client.get("/api/claims?status=rejected", headers=ch).json()) == 1
    # auditointi
    from app.db import SessionLocal
    from app.db.models import AuditLog
    s = SessionLocal()
    acts = [a.action for a in s.scalars(select(AuditLog).where(AuditLog.entity_id == cid).order_by(AuditLog.id))]
    s.close()
    assert acts == ["claim.create", "claim.start", "claim.resolve"]


def test_claims_viewer_role_and_foreign_org_and_reseller(client, mfr, unblocked):
    pid, oid, ch, org = _delivered_customer_order(client, mfr)
    sh = client.post(f"/api/orders/{oid}/shipments", json={}, headers=mfr["h"]).json()["id"]
    client.post(f"/api/orders/{oid}/shipments/{sh}/dispatch", json={}, headers=mfr["h"])
    ev, pv, _ = make_user("viewer", org_id=uuid.UUID(org), kind="customer")
    vh = login(client, ev, pv)
    assert client.post(f"/api/portal/orders/{oid}/claims", json={"description": "Katselija"}, headers=vh).status_code == 403
    assert client.post(f"/api/portal/orders/{oid}/claims", json={"description": "Valmistaja"}, headers=mfr["h"]).status_code == 403
    e, p, _ = make_user("owner")
    assert client.get("/api/claims", headers=login(client, e, p)).json() == []
    e, p, _ = make_user("owner", kind="reseller")
    assert client.get("/api/claims", headers=login(client, e, p)).json() == []
    # luonnostilauksesta ei reklamaatiota
    pid2 = small_project(client, mfr["h"], "Luonnos")
    _, oid2 = make_order(client, mfr["h"], pid2, confirm=False)
    assert code(client.post("/api/claims", json={"order_id": oid2, "description": "luonnos"}, headers=mfr["h"])) == "INVALID_STATE"


# ------------------------------------------------------------------ moottori ↔ API: determinismi

def test_engine_stock_plan_matches_api_plan(client, mfr, unblocked):
    from app.db import SessionLocal
    from app.db.models import ProductionJob
    from app.services import engine as eng
    from app.services import production as prod
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    api = client.get(f"{J}/jobs/{job['id']}/cutting-plan?use_inventory=false", headers=mfr["h"]).json()
    s = SessionLocal()
    j = s.get(ProductionJob, uuid.UUID(job["id"]))
    spec, model = prod.job_logs(s, j)
    from logengine.optimize import optimize_cutting
    plan = optimize_cutting(model.logs, eng.library(spec.manufacturer), eng.cutting_params(None), None, 1.0)
    s.close()
    assert [b["id"] for b in api["new_bars"]] == [b.id for b in plan.bars]
    assert api["summary"]["purchased_volume_m3"] == pytest.approx(plan.purchased_volume_m3)


def _pdf_text(b: bytes) -> str:
    import subprocess
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(b)
        f.flush()
        return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True).stdout


def test_pdfs_carry_draft_stamp_and_label_text(client, mfr, unblocked):
    import shutil
    if shutil.which("pdftotext") is None:
        pytest.skip("pdftotext puuttuu")
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    jid = job["id"]
    ls = labels(client, mfr["h"], jid)
    lab = _pdf_text(client.get(f"{J}/jobs/{jid}/labels.pdf", headers=mfr["h"]).content)
    assert "LUONNOS – ei valmistukseen" in lab and f"Hirsi {ls[0]['number']:04d}" in lab
    assert f"Seinä {ls[0]['wall_id']}" in lab and "Asennusjärjestys 1" in lab
    for l in ls:                       # kaikki hirsinumerot mukana
        assert f"Hirsi {l['number']:04d}" in lab
    asm = _pdf_text(client.get(f"{J}/jobs/{jid}/assembly-instructions.pdf", headers=mfr["h"]).content)
    assert "LUONNOS" in asm and "ei valmistukseen" in asm and "KOKOONPANO-OHJE" in asm and "Hirsikerta 1" in asm
    assert f"{ls[0]['number']:04d}" in asm

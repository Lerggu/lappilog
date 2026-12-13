"""Vaihe 4 QA-korjaukset (docs/QA_PHASE4.md): BUG-033…045, SEC-038…041. Täydentää tests/qa_probes/test_qa4_phase4.py:tä.

Painopiste: rinnakkaisuus (BUG-044), mitätöinnit (BUG-033/034), portin uudet syykoodit (SPECIES_MISSING,
VALIDATION_MACHINE_CHANGED), kuittaukset (SEC-039), luottamusraja (SEC-038), DB-triggerit (SEC-041) ja rajat.
"""
from __future__ import annotations

import sys
import threading
import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from conftest import login, make_user  # noqa: E402
from test_phase3 import P, code, mfr, new_project, unblocked  # noqa: E402,F401
from test_phase4 import (J, approve_all, green, labels, make_order, new_job, receive, released_job, scan,  # noqa: E402,F401
                         verified_machine)


def _active_jobs_status(client, h, jid):
    return client.get(f"{J}/jobs/{jid}", headers=h).json()


# ------------------------------------------------------------------ BUG-044

def test_hold_after_concurrent_cancel_is_refused(client, mfr, green):
    """BUG-044: lukituksen jälkeen työn tila luetaan uudelleen: peruttu työ ei siirry on_hold-tilaan."""
    from sqlalchemy import update
    from app.db import SessionLocal
    from app.db.models import ProductionJob, Project
    pid, oid, job, mach = released_job(client, mfr["h"])
    s = SessionLocal()
    s.execute(select(Project).where(Project.id == uuid.UUID(pid)).with_for_update())
    out = []
    t = threading.Thread(target=lambda: out.append(client.post(f"{J}/jobs/{job['id']}/hold", json={"note": "tauko"}, headers=mfr["h"])))
    t.start()
    time.sleep(1.5)
    s.execute(update(ProductionJob).where(ProductionJob.id == uuid.UUID(job["id"])).values(status="cancelled", cancel_reason="x"))
    s.commit()
    s.close()
    t.join()
    assert out[0].status_code == 409
    assert _active_jobs_status(client, mfr["h"], job["id"])["status"] == "cancelled"


def test_complete_is_refused_for_job_on_hold(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    assert client.post(f"{J}/jobs/{job['id']}/hold", json={"note": "tauko"}, headers=mfr["h"]).status_code == 200
    r = client.post(f"{J}/jobs/{job['id']}/complete", json={"acknowledge_missing_tolerances": True}, headers=mfr["h"])
    assert r.status_code == 409 and code(r) == "INVALID_STATE"


# ------------------------------------------------------------------ BUG-033 / BUG-034 / BUG-035

def _events(client, h, jid):
    return client.get(f"{J}/jobs/{jid}/events?limit=200", headers=h).json()


def test_revoking_approval_holds_job_and_blocks_rerelease(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    ap = [a for a in client.get(f"{J}/projects/{pid}/approvals", headers=mfr["h"]).json() if a["valid"] and a["kind"] == "structural"][0]
    assert client.post(f"{J}/approvals/{ap['id']}/revoke", json={"reason": "virhe"}, headers=mfr["h"]).status_code == 200
    d = _active_jobs_status(client, mfr["h"], jid)
    assert d["status"] == "on_hold" and "Hyväksyntä" in d["hold_reason"]
    assert any(e["action"] == "auto_hold" and e["data"].get("approval_id") == ap["id"] for e in _events(client, mfr["h"], jid))
    r = client.post(f"{J}/jobs/{jid}/release", json={}, headers=mfr["h"])
    assert r.status_code == 409 and code(r) == "RELEASE_BLOCKED"
    assert "APPROVAL_MISSING_STRUCTURAL" in {x["code"] for x in r.json()["detail"]["details"]["reasons"]}


def test_machine_change_invalidates_validation_and_holds_released_job(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    vals = client.get(f"{J}/projects/{pid}/validations", headers=mfr["h"]).json()
    assert any(v["approved"] for v in vals)
    assert client.patch(f"{J}/machines/{mach['id']}", json={"max_length_mm": 100}, headers=mfr["h"]).status_code == 200
    vals = client.get(f"{J}/projects/{pid}/validations", headers=mfr["h"]).json()
    assert not any(v["approved"] for v in vals) and all(v["invalidated_at"] for v in vals)
    d = _active_jobs_status(client, mfr["h"], jid)
    assert d["status"] == "on_hold"
    assert any(e["action"] == "auto_hold" and e["data"].get("machine_profile_id") == mach["id"] for e in _events(client, mfr["h"], jid))
    r = client.post(f"{J}/jobs/{jid}/release", json={}, headers=mfr["h"])
    assert r.status_code == 409 and "VALIDATION_NOT_APPROVED" in {x["code"] for x in r.json()["detail"]["details"]["reasons"]}
    # skannaus ei onnistu pysäytetylle työlle
    tok = labels(client, mfr["h"], jid)[0]["token"]
    assert code(client.post(f"{J}/scan", json={"code": tok, "step": "cutting"}, headers=mfr["h"])) == "JOB_NOT_ACTIVE"


def test_unverifying_or_deactivating_machine_also_invalidates(client, mfr, green):
    for patch in ({"status": "unverified"}, {"active": False}):
        pid, oid, job, mach = released_job(client, mfr["h"])
        assert client.patch(f"{J}/machines/{mach['id']}", json=patch, headers=mfr["h"]).status_code == 200
        assert _active_jobs_status(client, mfr["h"], job["id"])["status"] == "on_hold", patch


def test_gate_checks_current_machine_state(client, mfr, green):
    """Portti tarkistaa koneen nykytilan myös, jos validointi jäi voimaan (esim. suora tietokantamuutos)."""
    from sqlalchemy import update
    from app.db import SessionLocal
    from app.db.models import MachineProfile
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    mach = verified_machine(client, mfr["h"])
    approve_all(client, mfr["h"], pid, mach["id"])
    s = SessionLocal()
    s.execute(update(MachineProfile).where(MachineProfile.id == uuid.UUID(mach["id"])).values(status="unverified"))
    s.commit()
    s.close()
    r = client.post(f"{J}/jobs/{job['id']}/release", json={}, headers=mfr["h"])
    assert r.status_code == 409 and "VALIDATION_MACHINE_CHANGED" in {x["code"] for x in r.json()["detail"]["details"]["reasons"]}


@pytest.mark.parametrize("kind", ["packing", "saw", "planer"])
def test_validation_requires_machining_machine_kind(client, mfr, green, kind):
    pid, oid = make_order(client, mfr["h"])
    m = verified_machine(client, mfr["h"], kind=kind, name=f"Kone {kind}")
    v = client.post(f"{J}/projects/{pid}/validations", json={"machine_profile_id": m["id"]}, headers=mfr["h"]).json()
    assert v["status"] == "failed"
    assert [c for c in v["checks"] if c["code"] == "MACHINE_KIND"][0]["status"] == "failed"
    assert client.post(f"{J}/validations/{v['id']}/approve", json={"confirm_manual_checks": True}, headers=mfr["h"]).status_code == 409


# ------------------------------------------------------------------ BUG-039 / SEC-039

def test_release_requires_species_or_any(client, mfr, green):
    pid, oid = make_order(client, mfr["h"])
    r = client.post(f"{J}/jobs", json={"order_id": oid}, headers=mfr["h"])
    assert r.status_code == 201 and r.json()["species"] is None
    assert "SPECIES_MISSING" in {x["code"] for x in r.json()["release_check"]["reasons"]}
    jid = r.json()["id"]
    mach = verified_machine(client, mfr["h"])
    approve_all(client, mfr["h"], pid, mach["id"])
    rel = client.post(f"{J}/jobs/{jid}/release", json={}, headers=mfr["h"])
    assert rel.status_code == 409 and code(rel) == "RELEASE_BLOCKED"
    assert {x["code"] for x in rel.json()["detail"]["details"]["reasons"]} == {"SPECIES_MISSING"}
    assert client.post(f"{J}/jobs/{jid}/release", json={"species": "oak"}, headers=mfr["h"]).status_code == 422
    ok = client.post(f"{J}/jobs/{jid}/release", json={"species": "any"}, headers=mfr["h"])
    assert ok.status_code == 200 and ok.json()["status"] == "released" and ok.json()["species"] == "any"


def test_species_any_uses_all_stock_and_spruce_excludes_pine(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])                    # species=any
    prof = labels(client, mfr["h"], job["id"])[0]["profile_id"]
    client.post(f"{J}/inventory/receive", json={"kind": "profile", "profile_id": prof, "length_mm": 12000, "quantity": 1,
                                                "species": "pine", "location": "S1"}, headers=mfr["h"])
    assert client.get(f"{J}/jobs/{job['id']}/cutting-plan", headers=mfr["h"]).json()["summary"]["inventory_bars_used"] >= 1
    pid2, oid2 = make_order(client, mfr["h"])
    j2 = new_job(client, mfr["h"], oid2, species="spruce")
    assert client.get(f"{J}/jobs/{j2['id']}/cutting-plan", headers=mfr["h"]).json()["summary"]["inventory_bars_used"] == 0


def _run_to_completion(client, h, jid):
    ls = labels(client, h, jid)
    for step in ("cutting", "planing", "machining"):
        for l in ls:
            scan(client, h, l["token"], step)
    for l in ls:
        items = [{"code": "LENGTH", "expected_mm": l["length_mm"], "measured_mm": l["length_mm"] + 1},
                 {"code": "PROFILE", "ok": True}, {"code": "MACHINING_OK", "ok": True}, {"code": "LABEL_READABLE", "ok": True}]
        assert client.post(f"{J}/jobs/{jid}/inspections", json={"step": "quality", "log_number": l["number"], "items": items},
                           headers=h).status_code == 201
        scan(client, h, l["token"], "quality")
    for step in ("packing", "loading"):
        for l in ls:
            scan(client, h, l["token"], step)


def test_complete_requires_acknowledgement_when_tolerances_missing(client, mfr, green, monkeypatch):
    from app.services import production as prod
    from app.services import quality
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    monkeypatch.setattr(prod, "load_tolerances", lambda m: None)
    monkeypatch.setattr(quality, "load_tolerances", lambda m: None)
    _run_to_completion(client, mfr["h"], jid)
    r = client.post(f"{J}/jobs/{jid}/complete", json={}, headers=mfr["h"])
    assert r.status_code == 409 and code(r) == "TOLERANCES_UNACKNOWLEDGED"
    assert client.post(f"{J}/jobs/{jid}/complete", json={"acknowledge_missing_tolerances": False}, headers=mfr["h"]).status_code == 409
    ok = client.post(f"{J}/jobs/{jid}/complete", json={"acknowledge_missing_tolerances": True}, headers=mfr["h"])
    assert ok.status_code == 200 and ok.json()["status"] == "completed"
    assert any(e["action"] == "complete" and e["data"].get("acknowledged_missing_tolerances") for e in _events(client, mfr["h"], jid))
    from app.db import SessionLocal
    from app.db.models import AuditLog
    s = SessionLocal()
    a = s.scalars(select(AuditLog).where(AuditLog.entity_id == jid, AuditLog.action == "production_job.complete")).all()
    s.close()
    assert len(a) == 1 and a[0].data.get("acknowledged_missing_tolerances") is True


def test_complete_without_ack_when_tolerances_confirmed(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    _run_to_completion(client, mfr["h"], job["id"])
    assert client.post(f"{J}/jobs/{job['id']}/complete", json={}, headers=mfr["h"]).status_code == 200


# ------------------------------------------------------------------ SEC-038

def test_exports_hide_internal_costs_from_non_internal_roles(client, mfr):
    from test_phase4 import _pdf_text
    pid = new_project(client, mfr["h"])
    viewer_e, viewer_p, _ = make_user("viewer", org_id=mfr["org_id"])
    prod_e, prod_p, _ = make_user("production", org_id=mfr["org_id"])
    des_e, des_p, _ = make_user("designer", org_id=mfr["org_id"])
    owner_txt = _pdf_text(client.get(f"{P(pid)}/export/report.pdf", headers=mfr["h"]).content)
    assert "Sisäinen kustannus" in owner_txt and "kate" in owner_txt.lower()
    assert "Sisäinen kustannus" in _pdf_text(client.get(f"{P(pid)}/export/report.pdf", headers=login(client, des_e, des_p)).content)
    for who in (login(client, viewer_e, viewer_p), login(client, prod_e, prod_p)):
        r = client.get(f"{P(pid)}/export/report.pdf", headers=who)
        assert r.status_code == 200
        txt = _pdf_text(r.content)
        assert "Sisäinen kustannus" not in txt and "kate" not in txt.lower() and "Säästö" not in txt
        assert "Asiakashinta" in txt
        for kind in ("logs.csv", "cutting.csv", "model.json", "purchase-order-draft.pdf"):
            e = client.get(f"{P(pid)}/export/{kind}", headers=who)
            assert e.status_code == 200
            assert b"internal_total" not in e.content and b"margin" not in e.content


# ------------------------------------------------------------------ BUG-036 / BUG-037 / SEC-041 (varasto)

def test_idempotency_mismatch_code_and_same_payload_ok(client, mfr):
    a = receive(client, mfr["h"], qty=5, length=6100, location="IM1", idempotency_key="IM-1")
    r = client.post(f"{J}/inventory/receive", json={"kind": "raw", "raw_material_id": "vaara-raw-210x288", "length_mm": 6100,
                                                    "quantity": 6, "location": "IM1", "idempotency_key": "IM-1"}, headers=mfr["h"])
    assert r.status_code == 409 and code(r) == "IDEMPOTENCY_MISMATCH"
    same = client.post(f"{J}/inventory/receive", json={"kind": "raw", "raw_material_id": "vaara-raw-210x288", "length_mm": 6100,
                                                       "quantity": 5, "location": "IM1", "idempotency_key": "IM-1"}, headers=mfr["h"])
    assert same.status_code == 200 and same.json()["duplicate"] is True and same.json()["id"] == a["id"]
    assert client.get(f"{J}/inventory/items/{a['id']}", headers=mfr["h"]).json()["quantity_on_hand"] == 5


def test_concurrent_same_key_leaves_no_empty_duplicate_rows(client, mfr):
    res = []

    def go():
        r = client.post(f"{J}/inventory/receive", json={"kind": "raw", "raw_material_id": "vaara-raw-210x288", "length_mm": 7321,
                                                        "quantity": 4, "idempotency_key": "KILPA-3", "location": "Z7"}, headers=mfr["h"])
        res.append(r.status_code)
    ts = [threading.Thread(target=go) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    items = [i for i in client.get(f"{J}/inventory/items?min_length_mm=7321&location=Z7", headers=mfr["h"]).json() if i["length_mm"] == 7321]
    assert len(items) == 1 and items[0]["quantity_on_hand"] == 4, items


def test_unique_lot_index_blocks_duplicate_lot_rows(client, mfr, db):
    a = receive(client, mfr["h"], qty=1, length=6543, location="U1")
    from app.db.models import InventoryItem
    from sqlalchemy.exc import IntegrityError
    it = db.get(InventoryItem, uuid.UUID(a["id"]))
    db.add(InventoryItem(organization_id=it.organization_id, kind=it.kind, raw_material_id=it.raw_material_id, length_mm=it.length_mm,
                         location=it.location, source=it.source))
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_inventory_item_cap_per_org(client, mfr, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("INVENTORY_MAX_ITEMS_PER_ORG", "2")
    get_settings.cache_clear() if hasattr(get_settings, "cache_clear") else None
    try:
        receive(client, mfr["h"], qty=1, length=5001)
        receive(client, mfr["h"], qty=1, length=5002)
        r = client.post(f"{J}/inventory/receive", json={"kind": "raw", "raw_material_id": "vaara-raw-210x288", "length_mm": 5003,
                                                        "quantity": 1}, headers=mfr["h"])
        assert r.status_code == 409 and code(r) == "LIMIT"
        receive(client, mfr["h"], qty=1, length=5001)           # olemassa oleva erä saa edelleen saldoa
    finally:
        monkeypatch.delenv("INVENTORY_MAX_ITEMS_PER_ORG")
        get_settings.cache_clear() if hasattr(get_settings, "cache_clear") else None


def test_append_only_tables_reject_update_and_delete(client, mfr, green, db):
    pid, oid, job, mach = released_job(client, mfr["h"])
    a = receive(client, mfr["h"], qty=1, length=6666, location="AO")
    scan(client, mfr["h"], labels(client, mfr["h"], job["id"])[0]["token"], "cutting")
    for table in ("production_events", "inventory_movements", "production_scans", "order_events"):
        for stmt in (f"UPDATE {table} SET created_at = now()", f"DELETE FROM {table}"):
            with pytest.raises(DBAPIError) as ei:
                db.execute(text(stmt))
            assert "append-only" in str(ei.value)
            db.rollback()
    # tapahtumat ovat edelleen tallessa
    assert db.scalar(text("select count(*) from production_events")) > 0


def test_job_delete_cascade_still_works_with_append_only_triggers(client, mfr, green, db):
    """Viiteavaimen CASCADE / SET NULL kulkee triggerin läpi (pg_trigger_depth() > 1)."""
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    jid = job["id"]
    n = db.scalar(text("select count(*) from production_events where job_id = :j"), {"j": jid})
    assert n >= 1
    db.execute(text("DELETE FROM production_jobs WHERE id = :j"), {"j": jid})
    db.commit()
    assert db.scalar(text("select count(*) from production_events where job_id = :j"), {"j": jid}) == 0


def test_inspection_and_deviation_caps_per_job(client, mfr, green, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("MAX_INSPECTIONS_PER_JOB", "2")
    monkeypatch.setenv("MAX_DEVIATIONS_PER_JOB", "2")
    try:
        if hasattr(get_settings, "cache_clear"):
            get_settings.cache_clear()
        pid, oid, job, mach = released_job(client, mfr["h"])
        jid = job["id"]
        for _ in range(2):
            assert client.post(f"{J}/jobs/{jid}/inspections", json={"step": "cutting", "items": []}, headers=mfr["h"]).status_code == 201
            assert client.post(f"{J}/jobs/{jid}/deviations", json={"step": "cutting", "description": "abc"}, headers=mfr["h"]).status_code == 201
        r = client.post(f"{J}/jobs/{jid}/inspections", json={"step": "cutting", "items": []}, headers=mfr["h"])
        assert r.status_code == 409 and code(r) == "LIMIT"
        r = client.post(f"{J}/jobs/{jid}/deviations", json={"step": "cutting", "description": "abc"}, headers=mfr["h"])
        assert r.status_code == 409 and code(r) == "LIMIT"
    finally:
        monkeypatch.delenv("MAX_INSPECTIONS_PER_JOB")
        monkeypatch.delenv("MAX_DEVIATIONS_PER_JOB")
        if hasattr(get_settings, "cache_clear"):
            get_settings.cache_clear()


# ------------------------------------------------------------------ BUG-038 (raaka-aihio) / BUG-041 / BUG-042 / BUG-043 / BUG-045

def test_raw_stock_offcut_returns_as_raw(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    ls = labels(client, mfr["h"], jid)
    r = client.post(f"{J}/jobs/{jid}/stock/reserve", json={"min_reusable_offcut_mm": 1}, headers=mfr["h"])
    assert r.status_code == 200
    for l in ls:
        scan(client, mfr["h"], l["token"], "cutting")
    out = client.post(f"{J}/jobs/{jid}/stock/return-offcuts", headers=mfr["h"])
    assert out.status_code == 200
    for o in out.json()["returned"]:
        assert o["kind"] == "raw" and o["profile_id"] is None
        assert client.get(f"{J}/inventory/items/{o['item_id']}", headers=mfr["h"]).json()["kind"] == "raw"


def test_bundle_over_limit_flag(client, mfr, green):
    pid, oid = make_order(client, mfr["h"])
    job = new_job(client, mfr["h"], oid)
    pk = client.post(f"{J}/jobs/{job['id']}/packing-plan", json={"max_logs_per_bundle": 5, "max_bundle_volume_m3": 0.0001},
                     headers=mfr["h"]).json()
    assert pk["bundles"] and all(b["over_limit"] for b in pk["bundles"]) and any("ylittää" in n for n in pk["notes"])
    ok = client.post(f"{J}/jobs/{job['id']}/packing-plan", json={"max_logs_per_bundle": 5}, headers=mfr["h"]).json()
    assert not any(b["over_limit"] for b in ok["bundles"])


def test_link_shipments_blocked_for_held_and_cancelled_job(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    assert client.post(f"{J}/jobs/{jid}/load-plan", json={}, headers=mfr["h"]).status_code == 200
    client.post(f"{J}/jobs/{jid}/hold", json={"note": "tauko"}, headers=mfr["h"])
    r = client.post(f"{J}/jobs/{jid}/load-plan/link-shipments", headers=mfr["h"])
    assert r.status_code == 409 and code(r) == "INVALID_STATE"
    client.post(f"{J}/jobs/{jid}/cancel", json={"note": "peruttu"}, headers=mfr["h"])
    assert code(client.post(f"{J}/jobs/{jid}/load-plan/link-shipments", headers=mfr["h"])) == "INVALID_STATE"
    assert client.get(f"/api/orders/{oid}/shipments", headers=mfr["h"]).json() == []


def test_claim_log_number_validated_against_job_and_model(client, mfr, green):
    from test_phase4 import _delivered_customer_order
    pid, oid, a, a_org = _delivered_customer_order(client, mfr)
    sid = client.post(f"/api/orders/{oid}/shipments", json={}, headers=mfr["h"]).json()["id"]
    client.post(f"/api/orders/{oid}/shipments/{sid}/dispatch", json={}, headers=mfr["h"])
    # ei tuotantotyötä: validointi tilatun version mallia vasten
    bad = client.post(f"/api/portal/orders/{oid}/claims", json={"description": "olematon", "log_number": 987654}, headers=a)
    assert bad.status_code == 422, bad.text
    good = client.post(f"/api/portal/orders/{oid}/claims", json={"description": "vääntynyt", "log_number": 1}, headers=a)
    assert good.status_code == 201 and good.json()["log_number"] == 1
    # tuotantotyön kanssa: tarran numerot
    job = new_job(client, mfr["h"], oid)
    assert client.post(f"/api/portal/orders/{oid}/claims", json={"description": "olematon", "log_number": 987654}, headers=a).status_code == 422
    r = client.post(f"/api/portal/orders/{oid}/claims", json={"description": "toinen hirsi", "log_number": 2}, headers=a)
    assert r.status_code == 201, (r.text, sorted(l["number"] for l in labels(client, mfr["h"], job["id"]))[:5])


def test_start_step_requires_previous_steps_started(client, mfr, green):
    pid, oid, job, mach = released_job(client, mfr["h"])
    jid = job["id"]
    r = client.post(f"{J}/jobs/{jid}/steps/planing/start", headers=mfr["h"])
    assert r.status_code == 409 and code(r) == "PREVIOUS_STEP_MISSING"
    assert client.post(f"{J}/jobs/{jid}/steps/cutting/start", headers=mfr["h"]).status_code == 200
    # myöhempi vaihe ei saa hypätä yli (planing/machining/quality/packing odottavat)
    assert code(client.post(f"{J}/jobs/{jid}/steps/loading/start", headers=mfr["h"])) == "PREVIOUS_STEP_MISSING"
    assert client.post(f"{J}/jobs/{jid}/steps/planing/start", headers=mfr["h"]).status_code == 200    # limittäin sallittu
    # ohitettu vaihe ei estä
    assert client.post(f"{J}/jobs/{jid}/steps/machining/skip", json={"note": "ei työstöjä"}, headers=mfr["h"]).status_code == 200
    assert client.post(f"{J}/jobs/{jid}/steps/quality/start", headers=mfr["h"]).status_code == 200

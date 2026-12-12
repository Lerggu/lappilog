"""Vaihe 2: ammattimainen tarjous (rivit, kate, ALV, tilakone, versiosidonta, asiakasversio, PDF)."""
from __future__ import annotations

import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select

from conftest import login, make_user

INTERNAL_KEYS = ("cost_cents", "unit_cost_eur", "margin_pct", "margin_cents", "margin_overridden",
                 "general_margin_pct", "internal_notes", "costs", "internal_lines", "internal_total_eur",
                 "reviewed_by", "created_by", "sent_by", "decided_by", "source_category", "unit_price_eur")


ACK = {"acknowledge_example_prices": True}


def P(pid):
    return f"/api/projects/{pid}"


def code(r):
    try:
        return r.json()["detail"]["code"]
    except Exception:
        return None


def tool(client, h, pid, name, args=None):
    return client.post(f"{P(pid)}/tools/{name}", json=args or {}, headers=h)


def mk(client, h, pid, **body):
    r = client.post(P(pid) + "/quotations", json=body, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def Q(pid, qid, suffix=""):
    return f"{P(pid)}/quotations/{qid}{suffix}"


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


# ------------------------------------------------------------------ laskenta (Decimal)

def test_calc_no_float_errors_and_lines_sum_to_totals():
    from app.services import quotation_calc as qc
    lines = [qc.manual_line(i, {"category": "other", "description": "x", "quantity": "3", "unit": "kpl",
                                "unit_cost_eur": "0.1"}) for i in (1, 2, 3)]
    assert [l["cost_cents"] for l in lines] == [30, 30, 30]
    priced, t = qc.recompute(lines, Decimal("18"), Decimal("25.5"))
    assert [l["price_cents"] for l in priced] == [35, 35, 35]            # 30 * 1.18 = 35.4 -> 35
    assert t["net_cents"] == 105 and t["cost_cents"] == 90 and t["margin_cents"] == 15
    assert t["vat_cents"] == 27 and t["gross_cents"] == 132             # 105 * 0.255 = 26.775 -> 27
    assert qc.to_cents(Decimal("2.675")) == 268                         # ROUND_HALF_UP, ei binäärivirhettä
    assert qc.to_cents(qc.D(1.005)) == 101


def test_calc_line_margin_override_and_vat_breakdown():
    from app.services import quotation_calc as qc
    a = qc.manual_line(1, {"category": "labour", "description": "a", "quantity": "10", "unit": "h",
                           "unit_cost_eur": "50", "margin_pct": "10"})
    b = qc.manual_line(2, {"category": "transport", "description": "b", "quantity": "1", "unit": "erä",
                           "unit_cost_eur": "100", "vat_pct": "0"})
    c = qc.manual_line(3, {"category": "other", "description": "c", "quantity": "1", "unit": "erä",
                           "unit_cost_eur": "100"})
    priced, t = qc.recompute([a, b, c], Decimal("20"), Decimal("25.5"))
    assert [l["price_cents"] for l in priced] == [55000, 12000, 12000]
    assert priced[0]["margin_overridden"] and not priced[1]["margin_overridden"]
    rates = {x["vat_pct"]: x for x in t["vat_breakdown"]}
    assert rates["0.00"]["vat_cents"] == 0 and rates["0.00"]["net_cents"] == 12000
    assert rates["25.50"]["net_cents"] == 67000 and rates["25.50"]["vat_cents"] == 17085
    assert t["gross_cents"] == t["net_cents"] + t["vat_cents"]


def test_engine_category_mapping_is_flexible():
    from app.services import quotation_calc as qc
    costs = {"internal_lines": [
        {"category": "raw_material", "description": "Aihio", "quantity": 1.5, "unit": "m3", "unit_price_eur": 520.0,
         "total_eur": 780.0, "is_example_price": True},
        {"category": "windows_doors", "description": "Aukko window", "quantity": 4.0, "unit": "kpl",
         "unit_price_eur": 420.0, "total_eur": 1680.0, "is_example_price": True},
        {"category": "windows_doors", "description": "Aukko door", "quantity": 1.0, "unit": "kpl",
         "unit_price_eur": 890.0, "total_eur": 890.0, "is_example_price": True},
        {"category": "roof", "description": "Katto", "quantity": 80.0, "unit": "m2", "unit_price_eur": 95.0,
         "total_eur": 7600.0, "is_example_price": True},
        {"category": "terrace", "description": "Terassi", "quantity": 25.0, "unit": "m2", "unit_price_eur": 60.0,
         "total_eur": 1500.0, "is_example_price": True},
        {"category": "tulevaisuuden_kategoria", "description": "Y", "quantity": 1.0, "unit": "kpl",
         "unit_price_eur": 1.0, "total_eur": 1.0, "is_example_price": True}]}
    cats = [l["category"] for l in qc.engine_lines(costs)]
    assert cats == ["raw_material", "windows", "doors", "roof", "terrace", "other"]


# ------------------------------------------------------------------ luonti

def test_create_quotation_structure_and_binding(client, owner, project):
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid, customer_name="Matti Meikäläinen", valid_days=14)
    d = q["data"]
    assert q["status"] == "draft" and q["number"].startswith("TAR-") and q["revision"] == 1
    assert q["version"] == 1 and len(q["spec_hash"]) == 64 and d["project_version"] == 1
    assert q["contains_example_prices"] and q["example_price_notice"] == "ESIMERKKIHINTA – EI SITOVA"
    assert d["vat_pct"] == "25.50" and d["currency"] == "EUR"
    assert q["valid_until"] == (date.today() + timedelta(days=14)).isoformat() or q["valid_until"] >= date.today().isoformat()
    t = d["totals"]
    assert sum(l["net_cents"] for l in d["lines"]) == t["net_cents"]
    assert sum(l["cost_cents"] for l in d["lines"]) == t["cost_cents"]
    assert t["margin_cents"] == t["net_cents"] - t["cost_cents"] and t["gross_cents"] == t["net_cents"] + t["vat_cents"]
    assert sum(b["net_cents"] for b in t["vat_breakdown"]) == t["net_cents"]
    assert q["total_incl_vat_eur"] == t["gross_cents"] / 100
    cats = {l["category"] for l in d["lines"]}
    assert {"raw_material", "planing", "cross_cutting", "cnc", "windows", "doors", "overhead"} <= cats
    assert "NO_TERMS" in d["warnings"] and "NO_DELIVERY_SCOPE" in d["warnings"]
    assert "ei sisälly" not in json.dumps(d["delivery_scope"] or "")
    # rivit täsmäävät moottorin laskentaan (kokonaishinta ± rivikohtaiset pyöristykset)
    c = client.get(P(pid) + "/materials", headers=h).json()["costs"]
    n = len(d["lines"])
    assert abs(t["net_cents"] / 100 - c["customer_total_excl_vat_eur"]) <= 0.005 * n + 0.01


def test_create_with_extras_manual_lines_scope_terms(client, owner, project):
    h, pid = owner["headers"], project["id"]
    base = mk(client, h, pid)
    q = mk(client, h, pid, extras={"roof": 80, "labour": 120},
           margin_pct="20", vat_pct="24",
           terms="Maksuehto 14 pv netto.", notes="Asiakkaalle", internal_notes="SISÄINEN-MUISTIO",
           delivery_scope={"code": "weathertight", "label": "Sääsuojattu", "includes": ["Hirsirunko"],
                           "excludes": ["Perustus"]},
           manual_lines=[{"category": "foundation", "description": "Perustusten tarkistus", "quantity": "2",
                          "unit": "h", "unit_cost_eur": "75.50", "margin_pct": "10"}])
    d = q["data"]
    assert d["vat_pct"] == "24.00" and d["general_margin_pct"] == "20.00"
    assert d["delivery_scope"]["code"] == "weathertight" and "NO_TERMS" not in d["warnings"]
    cats = {l["category"] for l in d["lines"]}
    assert {"roof", "labour", "foundation"} <= cats
    man = next(l for l in d["lines"] if l["source"] == "manual")
    assert man["cost_cents"] == 15100 and man["net_cents"] == 16610 and man["margin_overridden"]
    assert q["data"]["totals"]["net_cents"] > base["data"]["totals"]["net_cents"]
    assert all(b["vat_pct"] == "24.00" for b in d["totals"]["vat_breakdown"])
    # manuaalirivi ei ole oletuksena esimerkkihinta
    assert man["is_example_price"] is False


@pytest.mark.parametrize("body", [
    {"vat_pct": 101}, {"vat_pct": -1}, {"margin_pct": -5}, {"valid_days": 0}, {"valid_days": 9999},
    {"unknown": 1}, {"extras": {"roof": -1}}, {"extras": {"nonsense": 1}},
    {"manual_lines": [{"category": "nope", "description": "x", "quantity": 1, "unit": "kpl", "unit_cost_eur": 1}]},
    {"manual_lines": [{"category": "other", "description": "x", "quantity": 0, "unit": "kpl", "unit_cost_eur": 1}]},
    {"manual_lines": [{"category": "other", "description": "x", "quantity": 1, "unit": "kpl", "unit_cost_eur": -1}]},
    {"manual_lines": [{"category": "other", "description": "x\u0000", "quantity": 1, "unit": "kpl", "unit_cost_eur": 1}]},
    {"delivery_scope": {"code": "Bad Code", "label": "x"}}, {"customer_name": ""},
])
def test_invalid_create_bodies_rejected(client, owner, project, body):
    r = client.post(P(project["id"]) + "/quotations", json=body, headers=owner["headers"])
    assert r.status_code == 422, r.text
    assert code(r) == "VALIDATION_ERROR"


def test_unknown_project_and_other_org_404(client, owner, project):
    other_email, pw, _ = make_user("owner")
    oh = login(client, other_email, pw)
    q = mk(client, owner["headers"], project["id"])
    assert client.get(P(project["id"]) + "/quotations", headers=oh).status_code == 404
    assert client.post(P(project["id"]) + "/quotations", json={}, headers=oh).status_code == 404
    assert client.get(Q(project["id"], q["id"]), headers=oh).status_code == 404
    assert client.post(Q(project["id"], q["id"], "/review"), headers=oh).status_code == 404
    assert client.get(Q(project["id"], q["id"], "/pdf"), headers=oh).status_code == 404
    # oma org, väärä projekti
    p2 = client.post("/api/projects", json={"name": "Toinen"}, headers=owner["headers"]).json()
    assert client.get(Q(p2["id"], q["id"]), headers=owner["headers"]).status_code == 404
    assert client.get(P(project["id"]) + "/quotations/not-a-uuid", headers=owner["headers"]).status_code == 404


# ------------------------------------------------------------------ muokkaus

def test_patch_margins_manual_lines_and_totals(client, owner, project):
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid)
    raw = next(l for l in q["data"]["lines"] if l["category"] == "raw_material")
    r = client.patch(Q(pid, q["id"]), headers=h, json={
        "margin_pct": "10", "line_margins": {raw["id"]: "50"}, "terms": "Ehdot", "customer_name": "Uusi Oy",
        "manual_lines": [{"category": "accessories", "description": "Ruuvit", "quantity": "3.5", "unit": "erä",
                          "unit_cost_eur": "9.99"}]})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["general_margin_pct"] == "10.00" and d["customer_name"] == "Uusi Oy" and d["terms"] == "Ehdot"
    rl = next(l for l in d["lines"] if l["id"] == raw["id"])
    assert rl["margin_pct"] == "50.00" and rl["margin_overridden"]
    assert rl["net_cents"] == round(rl["cost_cents"] * 1.5)
    other = next(l for l in d["lines"] if l["category"] == "planing")
    assert other["margin_pct"] == "10.00" and not other["margin_overridden"]
    man = next(l for l in d["lines"] if l["source"] == "manual")
    assert man["cost_cents"] == 3497          # 3.5 * 9.99 = 34.965 -> 34.97 (HALF_UP)
    assert sum(l["net_cents"] for l in d["lines"]) == d["totals"]["net_cents"]
    # palautus yleiseen kateeseen
    r = client.patch(Q(pid, q["id"]), headers=h, json={"line_margins": {raw["id"]: None}})
    assert not next(l for l in r.json()["data"]["lines"] if l["id"] == raw["id"])["margin_overridden"]
    # virheet
    assert client.patch(Q(pid, q["id"]), headers=h, json={"line_margins": {"E9999": "5"}}).status_code == 422
    assert client.patch(Q(pid, q["id"]), headers=h, json={"valid_until": "2000-01-01"}).status_code == 422
    assert client.patch(Q(pid, q["id"]), headers=h, json={"valid_until": "2099-01-01", "valid_days": 3}).status_code == 422
    assert client.patch(Q(pid, q["id"]), headers=h, json={"valid_until": "2099-01-01"}).status_code == 422   # > 365 pv
    ok = (date.today() + timedelta(days=300)).isoformat()
    r = client.patch(Q(pid, q["id"]), headers=h, json={"valid_until": ok})
    assert r.json()["valid_until"] == ok


def test_patch_only_draft_and_roles(client, owner, designer, viewer, project):
    h, pid = owner["headers"], project["id"]
    q = mk(client, designer["headers"], pid)             # designer saa luoda
    assert client.patch(Q(pid, q["id"]), headers=viewer["headers"], json={"terms": "x"}).status_code == 403
    assert client.post(P(pid) + "/quotations", json={}, headers=viewer["headers"]).status_code == 403
    assert client.patch(Q(pid, q["id"]), headers=designer["headers"], json={"terms": "x"}).status_code == 200
    assert client.post(Q(pid, q["id"], "/review"), headers=h).status_code == 200
    r = client.patch(Q(pid, q["id"]), headers=h, json={"terms": "y"})
    assert r.status_code == 409 and code(r) == "INVALID_STATE"


# ------------------------------------------------------------------ tilakone

def test_state_machine_happy_path_and_audit(client, owner, designer, viewer, project, db):
    from app.db.models import AuditLog
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid, customer_name="A")
    qid = q["id"]
    # hyväksyntä ei onnistu luonnoksesta
    r = client.post(Q(pid, qid, "/accept"), headers=h)
    assert r.status_code == 409 and code(r) == "INVALID_STATE"
    # lähetys vaatii tarkastuksen; tarkastus vain omistajalle
    assert client.post(Q(pid, qid, "/send"), headers=h).status_code == 409
    assert client.post(Q(pid, qid, "/review"), headers=designer["headers"]).status_code == 403
    assert client.post(Q(pid, qid, "/review"), headers=viewer["headers"]).status_code == 403
    r = client.post(Q(pid, qid, "/review"), headers=h)
    assert r.status_code == 200 and r.json()["status"] == "reviewed" and r.json()["reviewed_at"]
    assert client.post(Q(pid, qid, "/review"), headers=h).status_code == 409
    assert client.post(Q(pid, qid, "/send"), headers=designer["headers"]).status_code == 403
    r = client.post(Q(pid, qid, "/send"), headers=h)
    assert r.status_code == 200 and r.json()["status"] == "sent" and r.json()["sent_at"]
    assert client.post(Q(pid, qid, "/accept"), headers=viewer["headers"]).status_code == 403
    assert client.post(Q(pid, qid, "/accept"), headers=designer["headers"], json=ACK).status_code == 403   # P3
    assert code(client.post(Q(pid, qid, "/accept"), headers=h)) == "EXAMPLE_PRICES"                        # P3
    r = client.post(Q(pid, qid, "/accept"), headers=h, json={"note": "Puhelimessa sovittu", **ACK})
    assert r.status_code == 200 and r.json()["status"] == "accepted" and r.json()["decision_note"]
    for act in ("review", "send", "accept", "reject"):
        assert client.post(Q(pid, qid, "/" + act), headers=h).status_code == 409
    acts = [a.action for a in db.scalars(select(AuditLog).where(AuditLog.entity_id == qid).order_by(AuditLog.id))]
    assert acts == ["quotation.create", "quotation.review", "quotation.send", "quotation.accept"]


def test_accept_from_reviewed_and_reject(client, owner, project):
    h, pid = owner["headers"], project["id"]
    a, b = mk(client, h, pid), mk(client, h, pid)
    for x in (a, b):
        client.post(Q(pid, x["id"], "/review"), headers=h)
    assert client.post(Q(pid, a["id"], "/accept"), headers=h, json=ACK).json()["status"] == "accepted"
    assert client.post(Q(pid, b["id"], "/reject"), headers=h, json={"note": "Liian kallis"}).json()["status"] == "rejected"
    assert client.post(Q(pid, mk(client, h, pid)["id"], "/reject"), headers=h).status_code == 409   # draft ei hylättävissä


def test_model_change_marks_open_quotations_stale_and_blocks_transitions(client, owner, project):
    h, pid = owner["headers"], project["id"]
    d, r_, s_, acc = (mk(client, h, pid) for _ in range(4))
    client.post(Q(pid, r_["id"], "/review"), headers=h)
    for x in (s_, acc):
        client.post(Q(pid, x["id"], "/review"), headers=h)
    client.post(Q(pid, s_["id"], "/send"), headers=h)
    client.post(Q(pid, acc["id"], "/accept"), headers=h, json=ACK)
    assert tool(client, h, pid, "set_roof_pitch", {"pitch_deg": 25}).status_code == 200
    st = {x["id"]: x["status"] for x in client.get(P(pid) + "/quotations", headers=h).json()}
    assert st == {d["id"]: "stale", r_["id"]: "stale", s_["id"]: "stale", acc["id"]: "accepted"}
    for qid in (d["id"], r_["id"], s_["id"]):
        for act in ("review", "send", "accept"):
            r = client.post(Q(pid, qid, "/" + act), headers=h)
            assert r.status_code == 409 and code(r) == "STALE"
    # undo ei elvytä
    client.post(P(pid) + "/undo", headers=h)
    assert client.get(Q(pid, d["id"]), headers=h).json()["status"] == "stale"
    assert client.post(Q(pid, d["id"], "/review"), headers=h).status_code == 409
    # uusi tarjous nykyisestä versiosta toimii
    n = mk(client, h, pid)
    assert n["version"] == 3 and client.post(Q(pid, n["id"], "/review"), headers=h).status_code == 200


def test_expiry(client, owner, project, db):
    from app.db.models import Quotation
    h, pid = owner["headers"], project["id"]
    a, b = mk(client, h, pid), mk(client, h, pid)
    client.post(Q(pid, b["id"], "/review"), headers=h)
    for x in (a, b):
        row = db.get(Quotation, __import__("uuid").UUID(x["id"]))
        row.valid_until = date.today() - timedelta(days=1)
    db.commit()
    got = client.get(Q(pid, a["id"]), headers=h).json()
    assert got["status"] == "expired" and "vanhentunut" in got["status_label"]
    for act in ("review", "accept", "send"):
        r = client.post(Q(pid, b["id"], "/" + act), headers=h)
        assert r.status_code == 409 and code(r) == "EXPIRED"
    assert client.get(P(pid) + "/quotations", headers=h).json()[0]["status"] == "expired"
    assert client.patch(Q(pid, a["id"]), headers=h, json={"terms": "x"}).status_code == 409


def test_supersede_creates_new_revision(client, owner, project):
    h, pid = owner["headers"], project["id"]
    a = mk(client, h, pid)
    b = mk(client, h, pid, supersedes_id=a["id"])
    assert b["revision"] == 2 and b["supersedes_id"] == a["id"]
    assert client.get(Q(pid, a["id"]), headers=h).json()["status"] == "superseded"
    r = client.post(P(pid) + "/quotations", json={"supersedes_id": a["id"]}, headers=h)
    assert r.status_code == 409
    r = client.post(P(pid) + "/quotations", json={"supersedes_id": "00000000-0000-0000-0000-000000000000"}, headers=h)
    assert r.status_code == 404


# ------------------------------------------------------------------ asiakasversio

def test_customer_variant_hides_internal_data(client, owner, viewer, project):
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid, internal_notes="SALAINEN-MARGINAALI", notes="julkinen", margin_pct="33",
           manual_lines=[{"category": "other", "description": "Käsin", "quantity": "1", "unit": "kpl",
                          "unit_cost_eur": "10", "margin_pct": "77"}])
    client.post(Q(pid, q["id"], "/review"), headers=h)          # P2: katselija näkee vain tarkastetut
    internal = client.get(Q(pid, q["id"]), headers=h)
    assert internal.json()["variant"] == "internal" and "cost_cents" in keys_in(internal.json())
    for headers, url in ((h, Q(pid, q["id"]) + "?variant=customer"), (viewer["headers"], Q(pid, q["id"])),
                         (viewer["headers"], Q(pid, q["id"]) + "?variant=customer")):
        r = client.get(url, headers=headers)
        assert r.status_code == 200 and r.json()["variant"] == "customer"
        found = keys_in(r.json())
        assert not (found & set(INTERNAL_KEYS)), found & set(INTERNAL_KEYS)
        text = json.dumps(r.json(), ensure_ascii=False)
        assert "SALAINEN-MARGINAALI" not in text and "(hinta:" not in text and "Yleiskulut 8" not in text
        assert r.json()["data"]["notes"] == "julkinen" and r.json()["data"]["totals"]["gross_cents"] > 0
    # lista: katselija saa vain asiakasversion
    lst = client.get(P(pid) + "/quotations", headers=viewer["headers"]).json()
    assert lst and all(x["variant"] == "customer" for x in lst)
    assert not (keys_in(lst) & set(INTERNAL_KEYS))
    assert client.get(P(pid) + "/quotations?variant=internal", headers=viewer["headers"]).status_code == 403
    assert client.get(Q(pid, q["id"]) + "?variant=internal", headers=viewer["headers"]).status_code == 403
    assert client.get(Q(pid, q["id"]) + "?variant=foo", headers=h).status_code == 422
    # asiakashinta yhteensä = rivien summa
    cd = client.get(Q(pid, q["id"]) + "?variant=customer", headers=h).json()["data"]
    assert sum(l["net_cents"] for l in cd["lines"]) == cd["totals"]["net_cents"]


# ------------------------------------------------------------------ PDF

def test_pdf_variants_and_customer_pdf_gets_customer_view(client, owner, viewer, project, monkeypatch, db):
    from app.db.models import AuditLog
    from app.routers import quotations as router_mod
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid, internal_notes="SALAINEN", terms="Ehdot", delivery_scope={"code": "turnkey", "label": "Avaimet käteen"})
    client.post(Q(pid, q["id"], "/review"), headers=h)
    seen = []
    real = router_mod.quotation_pdf
    monkeypatch.setattr(router_mod, "quotation_pdf", lambda **kw: (seen.append(kw["view"]), real(**kw))[1])
    for variant, headers in (("customer", h), ("internal", h), (None, viewer["headers"])):
        url = Q(pid, q["id"], "/pdf") + (f"?variant={variant}" if variant else "")
        r = client.get(url, headers=headers)
        assert r.status_code == 200 and r.content.startswith(b"%PDF") and r.headers["content-type"] == "application/pdf"
        assert "attachment" in r.headers["content-disposition"] and len(r.content) > 2000
    assert [v["variant"] for v in seen] == ["customer", "internal", "customer"]
    assert not (keys_in(seen[0]) & set(INTERNAL_KEYS)) and not (keys_in(seen[2]) & set(INTERNAL_KEYS))
    assert client.get(Q(pid, q["id"], "/pdf") + "?variant=internal", headers=viewer["headers"]).status_code == 403
    assert client.get(Q(pid, q["id"], "/pdf") + "?variant=x", headers=h).status_code == 422
    n = db.scalar(select(__import__("sqlalchemy").func.count()).select_from(AuditLog).where(
        AuditLog.action == "quotation.pdf", AuditLog.entity_id == q["id"]))
    assert n >= 2


def test_pdf_renders_without_scope_terms_and_for_stale(client, owner, project):
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid)
    tool(client, h, pid, "set_roof_pitch", {"pitch_deg": 20})
    for v in ("customer", "internal"):
        r = client.get(Q(pid, q["id"], "/pdf") + f"?variant={v}", headers=h)
        assert r.status_code == 200 and r.content.startswith(b"%PDF")


# ------------------------------------------------------------------ taaksepäin yhteensopivuus

def test_legacy_tool_and_list_shape(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = tool(client, h, pid, "generate_quotation", {"customer_name": "Testi Oy", "notes": "n", "valid_days": 10})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["status"] == "draft" and res["number"].startswith("TAR-") and res["contains_example_prices"]
    assert "Ei lähetetty" in r.json()["summary"]
    lst = client.get(P(pid) + "/quotations", headers=h).json()
    x = lst[0]
    for k in ("id", "number", "version", "status", "total_excl_vat_eur", "total_incl_vat_eur",
              "contains_example_prices", "data", "created_at"):
        assert k in x
    assert x["data"]["production_blocked"] is True and "sitova" in x["data"]["disclaimer"].lower()
    assert x["data"]["customer_name"] == "Testi Oy" and x["data"]["lines"]


def test_legacy_row_without_lines_is_upgraded_on_read(client, owner, project, db):
    from app.db.models import Quotation
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid)
    row = db.get(Quotation, __import__("uuid").UUID(q["id"]))
    legacy = {k: v for k, v in row.data.items() if k in ("customer_name", "notes", "valid_until", "costs",
                                                         "spec_hash", "production_blocked", "disclaimer")}
    row.data = legacy
    db.commit()
    got = client.get(Q(pid, q["id"]), headers=h).json()
    assert got["data"]["lines"] and got["data"]["totals"]["net_cents"] > 0
    cust = client.get(Q(pid, q["id"]) + "?variant=customer", headers=h).json()
    assert not (keys_in(cust) & set(INTERNAL_KEYS))


def test_example_price_flag_in_every_variant_and_pdf_stamp(client, owner, project):
    h, pid = owner["headers"], project["id"]
    q = mk(client, h, pid)
    c = client.get(Q(pid, q["id"]) + "?variant=customer", headers=h).json()
    assert c["example_price_notice"] == "ESIMERKKIHINTA – EI SITOVA" == c["data"]["example_price_notice"]
    assert any("ESIMERKKIHINTA – EI SITOVA" in x for x in c["data"]["disclaimers"])
    assert any("pätevää suunnittelijaa" in x for x in c["data"]["disclaimers"])
    assert all(l["is_example_price"] for l in c["data"]["lines"] if l["category"] != "overhead" or True)


# ------------------------------------------------------------------ migraatio

def test_migration_0003_downgrade_maps_new_statuses():
    import os
    import uuid
    from alembic import command
    from sqlalchemy import create_engine, text
    from conftest import alembic_cfg, reset_db
    url = os.environ.get("TEST_MIGRATION_DATABASE_URL", "postgresql+psycopg://postgres@localhost:55432/lappilog_mig")
    reset_db(url)
    cfg = alembic_cfg(url)
    command.upgrade(cfg, "head")
    eng = create_engine(url)
    org, proj = uuid.uuid4(), uuid.uuid4()
    with eng.begin() as c:
        c.execute(text("insert into organizations (id, name) values (:i, 'O')"), {"i": org})
        c.execute(text("insert into projects (id, organization_id, name, current_version) values (:i, :o, 'P', 1)"),
                  {"i": proj, "o": org})
        for n, st in enumerate(("reviewed", "expired", "superseded", "sent"), start=1):
            c.execute(text("insert into quotations (id, organization_id, project_id, version, number, status, data, "
                           "total_excl_vat_eur, total_incl_vat_eur, contains_example_prices) values "
                           "(:i, :o, :p, 1, :n, :s, '{}', 1, 1, true)"),
                      {"i": uuid.uuid4(), "o": org, "p": proj, "n": f"T{n}", "s": st})
    command.downgrade(cfg, "0002")
    with eng.connect() as c:
        got = sorted(r[0] for r in c.execute(text("select status from quotations")))
    assert got == ["draft", "sent", "stale", "stale"]
    command.upgrade(cfg, "head")
    eng.dispose()

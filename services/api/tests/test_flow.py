"""CLAUDE.md §17 -kulku API:n kautta: pohja → aukon siirto → malli → materiaalit → kustannukset → undo/redo →
viennit → tilausluonnos. Lisäksi virheelliset syötteet, lukitukset ja tuotannon esto."""
import csv
import io
import json

from logengine import fixtures as fx
from sqlalchemy import select

from conftest import login, make_user


def P(pid):
    return f"/api/projects/{pid}"


def tool(client, h, pid, name, args=None):
    return client.post(f"{P(pid)}/tools/{name}", json=args if args is not None else {}, headers=h)


def test_section17_flow(client, owner, project, db):
    h, pid = owner["headers"], project["id"]
    d0 = client.get(P(pid), headers=h).json()
    assert d0["version"] == 1 and d0["can_undo"] is False
    spec0 = d0["spec"]
    ref = fx.test_building().model_dump(mode="json")
    assert spec0["floors"] == ref["floors"] and spec0["roof"] == ref["roof"]      # pohja = testirakennus
    assert spec0["id"] == pid

    m0 = client.get(f"{P(pid)}/model", headers=h).json()
    assert len(m0["logs"]) == 99 and m0["production_blocked"] is True

    # aukon siirto → uusi versio, malli generoituu
    r = tool(client, h, pid, "move_opening", {"opening_id": "O1", "offset_mm": 700})
    assert r.status_code == 200, r.text
    res = r.json()
    assert set(res) >= {"event_id", "spec", "model", "issues", "version", "summary", "changed_paths"}
    assert res["version"] == 2 and res["changed_paths"] == ["floors[F0].openings[O1].offset_mm"]
    o1 = next(o for o in res["spec"]["floors"][0]["openings"] if o["id"] == "O1")
    assert o1["offset_mm"] == 700
    assert res["model"]["spec_hash"] != m0["spec_hash"]
    m1 = client.get(f"{P(pid)}/model", headers=h).json()
    assert m1["spec_hash"] == res["model"]["spec_hash"]
    spec1 = res["spec"]

    # materiaalit: tase sulkeutuu, kustannukset esimerkkihinnoin
    mat = client.get(f"{P(pid)}/materials", headers=h).json()
    plan, bal, costs = mat["cutting_plan"], mat["material_balance"], mat["costs"]
    assert abs(bal["balance_residual_m3"]) < 1e-9
    assert abs(bal["purchased_m3"] - plan["purchased_volume_m3"]) < 1e-9
    assert len(plan["bars"]) <= plan["baseline_bars"]
    placed = sorted(p["log_id"] for b in plan["bars"] for p in b["pieces"])
    assert placed == sorted(l["id"] for l in m1["logs"])
    assert costs["contains_example_prices"] is True
    assert all(l["is_example_price"] for l in costs["internal_lines"])
    assert costs["customer_total_incl_vat_eur"] > costs["internal_total_eur"] > 0
    assert mat["pricing"]["is_example"] is True and mat["version"] == 2

    # undo palauttaa täsmälleen edellisen speksin; redo täsmälleen siirretyn
    u = client.post(f"{P(pid)}/undo", headers=h)
    assert u.status_code == 200, u.text
    assert u.json()["spec"] == spec0 and u.json()["version"] == 3 and u.json()["can_redo"] is True
    assert client.get(P(pid), headers=h).json()["spec"] == spec0
    rd = client.post(f"{P(pid)}/redo", headers=h)
    assert rd.status_code == 200 and rd.json()["spec"] == spec1 and rd.json()["version"] == 4
    assert client.post(f"{P(pid)}/redo", headers=h).json()["detail"]["code"] == "NOTHING_TO_REDO"

    # kaksi muutosta, kaksi undoa, uusi muutos tyhjentää redo-pinon
    tool(client, h, pid, "set_roof_pitch", {"pitch_deg": 25})
    tool(client, h, pid, "set_roof_pitch", {"pitch_deg": 20})
    assert client.post(f"{P(pid)}/undo", headers=h).json()["spec"]["roof"]["pitch_deg"] == 25
    assert client.post(f"{P(pid)}/undo", headers=h).json()["spec"]["roof"]["pitch_deg"] == 30
    assert client.post(f"{P(pid)}/redo", headers=h).json()["spec"]["roof"]["pitch_deg"] == 25
    tool(client, h, pid, "set_roof_pitch", {"pitch_deg": 35})
    r = client.post(f"{P(pid)}/redo", headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NOTHING_TO_REDO"
    # kolme undoa: 35 → 25 → 30 (siirretty O1) → alkuperäinen
    assert client.post(f"{P(pid)}/undo", headers=h).json()["spec"]["roof"]["pitch_deg"] == 25
    assert client.post(f"{P(pid)}/undo", headers=h).json()["spec"] == spec1
    assert client.post(f"{P(pid)}/undo", headers=h).json()["spec"] == spec0
    r = client.post(f"{P(pid)}/undo", headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NOTHING_TO_UNDO"
    assert client.post(f"{P(pid)}/redo", headers=h).json()["spec"] == spec1

    versions = client.get(f"{P(pid)}/versions", headers=h).json()
    assert versions[0]["current"] and versions[0]["version"] == len(versions)
    assert versions[-1]["version"] == 1 and versions[-1]["tool"] == "create_project"
    assert {v["tool"] for v in versions} >= {"move_opening", "undo", "redo", "set_roof_pitch"}

    # viennit
    r = client.get(f"{P(pid)}/export/logs.csv", headers=h)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8"))))
    model_now = client.get(f"{P(pid)}/model", headers=h).json()
    assert len(rows) == len(model_now["logs"]) and rows[0]["id"] == model_now["logs"][0]["id"]
    assert "attachment" in r.headers["content-disposition"]
    r = client.get(f"{P(pid)}/export/cutting.csv", headers=h)
    rows = list(csv.DictReader(io.StringIO(r.content.decode("utf-8"))))
    assert len(rows) == len(model_now["logs"]) and {"bar_id", "log_id", "piece_length_mm"} <= set(rows[0])
    r = client.get(f"{P(pid)}/export/model.json", headers=h)
    assert json.loads(r.content)["spec_hash"] == model_now["spec_hash"]
    r = client.get(f"{P(pid)}/export/report.pdf", headers=h)
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and len(r.content) > 10_000
    assert r.headers["content-type"] == "application/pdf"
    assert client.get(f"{P(pid)}/export/secret.exe", headers=h).status_code == 404

    # tilausluonnos: tallennetaan luonnoksena, ei lähetetä
    r = tool(client, h, pid, "create_purchase_order_draft", {"delivery_address": "Testitie 1, Rovaniemi"})
    assert r.status_code == 200, r.text
    po = r.json()["result"]
    assert po["status"] == "draft" and po["sent"] is False and po["number"].startswith("TIL-")
    assert abs(po["total_purchased_volume_m3"] - mat["cutting_plan"]["purchased_volume_m3"]) < 1e-6
    assert sum(l["quantity"] for l in po["lines"]) > 0
    assert all(l["length_mm"] == 12200 for l in po["lines"])
    r = client.get(f"{P(pid)}/export/purchase-order-draft.pdf", headers=h)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    pos = client.get(f"{P(pid)}/purchase-orders", headers=h).json()
    assert pos[0]["number"] == po["number"] and pos[0]["status"] == "draft" and pos[0]["sent"] is False
    a = client.post(f"/api/purchase-orders/{po['purchase_order_id']}/approve", headers=h)
    assert a.status_code == 200 and a.json()["status"] == "approved" and a.json()["sent"] is False
    assert client.post(f"/api/purchase-orders/{po['purchase_order_id']}/approve", headers=h).status_code == 409

    from app.db.models import AuditLog, Document, ToolEvent
    docs = db.scalars(select(Document).where(Document.project_id == project["id"])).all()
    assert {d.kind for d in docs} >= {"logs.csv", "cutting.csv", "model.json", "report.pdf",
                                      "purchase-order-draft.pdf"}
    evs = db.scalars(select(ToolEvent).where(ToolEvent.project_id == project["id"])).all()
    assert {e.kind for e in evs} == {"create", "mutate", "undo", "redo", "compute"}
    assert db.scalars(select(AuditLog).where(AuditLog.entity_id == project["id"],
                                             AuditLog.action == "tool.move_opening")).first() is not None


def test_po_approve_other_org_404(client, owner, project):
    h, pid = owner["headers"], project["id"]
    po = tool(client, h, pid, "create_purchase_order_draft").json()["result"]
    email, pw, _ = make_user("owner")
    other = login(client, email, pw)
    assert client.post(f"/api/purchase-orders/{po['purchase_order_id']}/approve", headers=other).status_code == 404
    email, pw, _ = make_user("designer", org_id=owner["org_id"])
    assert client.post(f"/api/purchase-orders/{po['purchase_order_id']}/approve",
                       headers=login(client, email, pw)).status_code == 403


def test_invalid_tool_args(client, owner, project):
    h, pid = owner["headers"], project["id"]
    for args in ({"opening_id": "O1"}, {"opening_id": "O1", "offset_mm": -10},
                 {"opening_id": "O1", "offset_mm": "x"}, {"opening_id": "O1", "offset_mm": 10, "extra": 1}):
        r = tool(client, h, pid, "move_opening", args)
        assert r.status_code == 422, args
        d = r.json()["detail"]
        assert d["code"] == "VALIDATION_ERROR" and d["message"].startswith("Virheelliset argumentit")
        assert isinstance(d["errors"], list)
    r = tool(client, h, pid, "move_opening", {"opening_id": "O1", "offset_mm": 9000})   # ei mahdu seinälle
    assert r.status_code == 422 and "ei mahdu" in r.json()["detail"]["message"]
    r = tool(client, h, pid, "move_opening", {"opening_id": "NOPE", "offset_mm": 10})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "NOT_FOUND"
    r = tool(client, h, pid, "teleport", {})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "UNKNOWN_TOOL"
    r = client.post(f"{P(pid)}/tools/set_roof_pitch", json=[1, 2], headers=h)
    assert r.status_code == 422
    r = tool(client, h, pid, "set_roof_pitch", {"pitch_deg": 20, "confirm_locked": "yes"})
    assert r.status_code == 422
    # mikään epäonnistunut kutsu ei luonut versiota
    assert client.get(P(pid), headers=h).json()["version"] == 1


def test_locked_field_409(client, owner, project, db):
    h, pid = owner["headers"], project["id"]
    assert tool(client, h, pid, "set_lock", {"target": "wall", "id": "W1"}).status_code == 200
    r = tool(client, h, pid, "move_opening", {"opening_id": "O1", "offset_mm": 650})
    assert r.status_code == 409
    d = r.json()["detail"]
    assert d["code"] == "LOCKED_FIELD" and "W1" in d["message"]
    assert client.get(P(pid), headers=h).json()["version"] == 2
    r = tool(client, h, pid, "move_opening", {"opening_id": "O1", "offset_mm": 650, "confirm_locked": True})
    assert r.status_code == 200 and r.json()["version"] == 3
    from app.db.models import ToolEvent
    ev = db.scalar(select(ToolEvent).where(ToolEvent.project_id == project["id"], ToolEvent.tool == "move_opening"))
    assert ev.args.get("confirm_locked") is True
    # lukitun kentän polku
    tool(client, h, pid, "set_lock", {"target": "field", "path": "roof.pitch_deg"})
    r = tool(client, h, pid, "set_roof_pitch", {"pitch_deg": 22})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LOCKED_FIELD"


def test_production_blocked_and_not_in_mvp(client, owner, project, db):
    h, pid = owner["headers"], project["id"]
    r = tool(client, h, pid, "export_manufacturing_data", {"format": "btlx"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PRODUCTION_BLOCKED"
    r = tool(client, h, pid, "generate_production_plan")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PRODUCTION_BLOCKED"
    from app.db.models import AuditLog
    assert db.scalars(select(AuditLog).where(AuditLog.entity_id == project["id"],
                                             AuditLog.action == "tool.refused.export_manufacturing_data")).first()
    assert client.get(P(pid), headers=h).json()["version"] == 1


def test_compute_tools(client, owner, project, db):
    h, pid = owner["headers"], project["id"]
    r = tool(client, h, pid, "validate_design")
    assert r.status_code == 200 and r.json()["result"]["production_blocked"] is True
    assert r.json()["version"] == 1
    r = tool(client, h, pid, "generate_logs")
    assert r.json()["result"]["logs"] == 99
    r = tool(client, h, pid, "optimize_raw_material", {"kerf_mm": 4})
    res = r.json()["result"]
    assert r.status_code == 200 and abs(res["material_balance"]["balance_residual_m3"]) < 1e-9
    r = tool(client, h, pid, "calculate_costs", {"extras": {"roof": 60, "transport": 100}})
    c = r.json()["result"]
    assert c["contains_example_prices"] and {"roof", "transport"} <= {l["category"] for l in c["lines"]}
    assert "ESIMERKKIHINTOJA" in r.json()["summary"]
    r = tool(client, h, pid, "generate_quotation", {"customer_name": "Testi Oy"})
    q = r.json()["result"]
    assert q["status"] == "draft" and q["number"].startswith("TAR-") and q["contains_example_prices"]
    qs = client.get(f"{P(pid)}/quotations", headers=h).json()
    assert qs[0]["number"] == q["number"]
    r = tool(client, h, pid, "generate_drawings")
    assert any(d["kind"] == "report.pdf" for d in r.json()["result"]["documents"])
    assert client.get(P(pid), headers=h).json()["version"] == 1      # laskenta ei luo versioita


def test_dimension_and_profile_changes(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = tool(client, h, pid, "update_building_dimensions", {"width_mm": 7000, "target_wall_height_mm": 2800})
    assert r.status_code == 200, r.text
    assert not [i for i in r.json()["issues"] if i["severity"] == "error"]
    r = tool(client, h, pid, "set_log_profile", {"wall_id": "all_exterior", "profile_id": "vaara-stabil-240x260"})
    assert r.status_code == 200
    walls = r.json()["spec"]["floors"][0]["walls"]
    assert walls[0]["start"] == {"x": 120.0, "y": 120.0}
    r = tool(client, h, pid, "add_window", {"wall_id": "W3", "offset_mm": 4300})
    assert r.status_code == 200 and r.json()["summary"].startswith("Lisättiin ikkuna O5")


def test_empty_template_and_create_building(client, owner):
    h = owner["headers"]
    pid = client.post("/api/projects", json={"name": "Tyhjä", "template": "empty"}, headers=h).json()["id"]
    assert client.get(f"{P(pid)}/model", headers=h).json()["logs"] == []
    r = tool(client, h, pid, "create_building", {"width_mm": 5000, "depth_mm": 4000})
    assert r.status_code == 200 and len(r.json()["model"]["logs"]) > 0
    assert client.post("/api/projects", json={"name": "x", "template": "castle"}, headers=h).status_code == 422


def test_restore_version(client, owner, project):
    h, pid = owner["headers"], project["id"]
    tool(client, h, pid, "set_roof_pitch", {"pitch_deg": 20})
    r = client.post(f"{P(pid)}/versions/1/restore", headers=h)
    assert r.status_code == 200 and r.json()["spec"]["roof"]["pitch_deg"] == 30 and r.json()["version"] == 3
    assert client.post(f"{P(pid)}/undo", headers=h).json()["spec"]["roof"]["pitch_deg"] == 20
    assert client.get(f"{P(pid)}/versions/1", headers=h).json()["spec"]["roof"]["pitch_deg"] == 30
    assert client.get(f"{P(pid)}/versions/99", headers=h).status_code == 404


def test_meta_endpoints(client, owner):
    tools = client.get("/api/tools").json()
    by = {t["name"]: t for t in tools}
    assert by["move_opening"]["kind"] == "mutate" and by["export_manufacturing_data"]["kind"] == "blocked"
    assert set(by["move_opening"]["input_schema"]["required"]) == {"opening_id", "offset_mm"}
    assert client.get("/api/schema/BuildingSpec").json()["title"] == "BuildingSpec"
    assert client.get("/api/schema/add_window").json()["properties"]["wall_id"]
    assert client.get("/api/schema/Nope").status_code == 404
    lib = client.get("/api/library/vaara", headers=owner["headers"]).json()
    assert len(lib["profiles"]) == 7 and lib["_meta"]["profiles"]["status"] == "preliminary"
    assert client.get("/api/library/..%2Fetc", headers=owner["headers"]).status_code == 404
    assert client.get("/api/library/acme", headers=owner["headers"]).status_code == 404


def test_customers_and_patch(client, owner, project):
    h = owner["headers"]
    c = client.post("/api/customers", json={"name": "Asiakas Oy", "email": "a@b.test"}, headers=h).json()
    r = client.patch(f"/api/projects/{project['id']}", json={"name": "Uusi nimi", "customer_id": c["id"]}, headers=h)
    assert r.status_code == 200 and r.json()["project"]["name"] == "Uusi nimi"
    assert r.json()["project"]["customer_id"] == c["id"]
    email, pw, _ = make_user("owner")
    other = login(client, email, pw)
    assert client.get("/api/customers", headers=other).json() == []
    oc = client.post("/api/customers", json={"name": "Vieras"}, headers=other).json()
    r = client.patch(f"/api/projects/{project['id']}", json={"customer_id": oc["id"]}, headers=h)
    assert r.status_code == 404

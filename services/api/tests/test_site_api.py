"""Tontti ja sijoittelu (schema 1.5) API:n kautta: työkalut, tapahtumaloki, kumoa/palauta, lukitus, viewer, AI-politiikka,
upotuksen ja konfiguraattorin rajat, linkitetty projekti ja asemapiirrosviennit. Kaava-arvot ovat TESTIARVOJA."""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest
from conftest import login, make_user

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

from logengine import ops  # noqa: E402

from app.ai import policy  # noqa: E402

ORIGIN = "https://shop.example.com"
BOUNDARY = [{"x": 0, "y": 0}, {"x": 20000, "y": 0}, {"x": 20000, "y": 30000}, {"x": 0, "y": 30000}]
SITE_USER = {"set_site_boundary", "set_north", "set_building_area", "set_site_rules", "set_terrain"}
SITE_PLACE = {"place_building", "add_site_building", "update_site_building", "remove_site_building"}


def code(r):
    try:
        return r.json()["detail"]["code"]
    except Exception:
        return None


def tool(client, h, pid, name, args=None):
    return client.post(f"/api/projects/{pid}/tools/{name}", json=args if args is not None else {}, headers=h)


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


def site_codes(res):
    return {i["code"] for i in res["issues"] if i["code"].startswith("SITE_")}


@pytest.fixture()
def sited(client, owner, project):
    h, pid = owner["headers"], project["id"]
    ok(tool(client, h, pid, "set_site_boundary", {"points": BOUNDARY, "source": "TESTI-aineisto"}))
    ok(tool(client, h, pid, "place_building", {"x_mm": 7000, "y_mm": 10000}))
    return h, pid


# ------------------------------------------------------------------ työkalut, malli, versiot

def test_tools_listed_with_schema(client):
    tools = {t["name"]: t for t in client.get("/api/tools").json()}
    for n in SITE_USER | SITE_PLACE:
        assert tools[n]["kind"] == "mutate" and tools[n]["input_schema"]["additionalProperties"] is False
    assert client.get("/api/schema/set_site_rules").status_code == 200


def test_project_without_site_unchanged(client, owner, project):
    m = client.get(f"/api/projects/{project['id']}/model", headers=owner["headers"]).json()
    assert "site" not in m and m["schema_version"] != "1.5"
    assert code(client.get(f"/api/projects/{project['id']}/export/site-plan.svg", headers=owner["headers"])) == "NOT_FOUND"


def test_site_flow_warnings_undo_redo(client, sited):
    h, pid = sited
    r = ok(tool(client, h, pid, "set_site_rules", {"min_boundary_distance_mm": 4000, "building_rights_m2": 40,
                                                   "building_rights_source": "TESTI-kaava", "notes": "TESTI"}))
    assert r["model"]["site"]["building_rights_used_pct"] == 120.0
    assert "SITE_FLOOR_AREA_EXCEEDS_RIGHTS" in site_codes(r) and "SITE_NOT_COMPLIANCE_CHECK" in site_codes(r)
    assert r["spec"]["site"]["rules"]["status"] == "user_entered"
    v = r["version"]
    r = ok(tool(client, h, pid, "place_building", {"x_mm": 2000}))
    assert r["version"] == v + 1 and "SITE_BOUNDARY_DISTANCE_BELOW_MIN" in site_codes(r)
    assert r["changed_paths"] == ["site.placement.x_mm"]
    for i in r["issues"]:
        if i["code"].startswith("SITE_"):
            assert "määräystenmukaisuustarkastus" in i["message"].lower()
    u = client.post(f"/api/projects/{pid}/undo", headers=h)
    assert u.status_code == 200, u.text
    assert u.json()["spec"]["site"]["placement"]["x_mm"] == 7000
    assert "SITE_BOUNDARY_DISTANCE_BELOW_MIN" not in site_codes(u.json())
    rd = ok(client.post(f"/api/projects/{pid}/redo", headers=h))
    assert rd["spec"]["site"]["placement"]["x_mm"] == 2000
    ev = client.get(f"/api/projects/{pid}/events", headers=h).json()
    names = [e.get("tool") for e in (ev if isinstance(ev, list) else ev.get("items", ev.get("events", [])))]
    assert "place_building" in names and "set_site_rules" in names


def test_second_building_distances_and_fire_user_value(client, sited):
    h, pid = sited
    r = ok(tool(client, h, pid, "add_site_building", {"name": "Sauna", "kind": "sauna", "width_mm": 4000,
                                                       "depth_mm": 3000, "x_mm": 16000, "y_mm": 10000}))
    assert [b["id"] for b in r["spec"]["site"]["buildings"]] == ["SB1"]
    d = r["model"]["site"]["distances"][0]
    assert (d["from_id"], d["to_id"], d["distance_mm"]) == ("main", "SB1", 3000.0)
    assert "SITE_FIRE_DISTANCE_BELOW_USER_VALUE" not in site_codes(r)
    r = ok(tool(client, h, pid, "set_site_rules", {"fire_distance_mm": 8000, "source": "TESTI"}))
    assert "SITE_FIRE_DISTANCE_BELOW_USER_VALUE" in site_codes(r)
    r = ok(tool(client, h, pid, "place_building", {"building_id": "SB1", "x_mm": 15000, "rotation_deg": 90}))
    assert r["spec"]["site"]["buildings"][0]["rotation_deg"] == 90
    r = ok(tool(client, h, pid, "remove_site_building", {"building_id": "SB1"}))
    assert r["model"]["site"]["distances"] == []


def test_validation_and_not_found(client, sited):
    h, pid = sited
    bad = tool(client, h, pid, "set_site_boundary", {"points": [{"x": 0, "y": 0}, {"x": 10, "y": 10},
                                                                 {"x": 10, "y": 0}, {"x": 0, "y": 10}]})
    assert bad.status_code == 422 and code(bad) == "VALIDATION_ERROR"
    assert tool(client, h, pid, "set_north", {"north_deg": 400}).status_code == 422
    assert tool(client, h, pid, "set_site_rules", {"building_rights_m2": -1}).status_code == 422
    assert tool(client, h, pid, "set_site_rules", {"unknown": 1}).status_code == 422
    nf = tool(client, h, pid, "place_building", {"building_id": "SB7", "x_mm": 1})
    assert nf.status_code == 404 and code(nf) == "NOT_FOUND"


def test_lock_requires_confirm(client, sited):
    h, pid = sited
    ok(tool(client, h, pid, "set_lock", {"target": "field", "path": "site.placement"}))
    r = tool(client, h, pid, "place_building", {"x_mm": 3000})
    assert r.status_code == 409 and code(r) == "LOCKED_FIELD"
    assert ok(tool(client, h, pid, "place_building", {"x_mm": 3000, "confirm_locked": True}))["spec"]["site"][
        "placement"]["x_mm"] == 3000


def test_viewer_cannot_edit_site(client, owner, sited):
    h, pid = sited
    email, pw, _ = make_user("viewer", org_id=owner["org_id"])
    vh = login(client, email, pw)
    for name, args in (("place_building", {"x_mm": 1}), ("set_site_rules", {"max_floors": 2}),
                       ("set_site_boundary", {"points": []})):
        r = tool(client, vh, pid, name, args)
        assert r.status_code == 403, (name, r.text)
    assert client.post(f"/api/projects/{pid}/undo", headers=vh).status_code == 403
    m = client.get(f"/api/projects/{pid}/model", headers=vh)
    assert m.status_code == 200 and "site" in m.json()
    svg = client.get(f"/api/projects/{pid}/export/site-plan.svg", headers=vh)
    assert svg.status_code == 200


def test_other_org_cannot_touch(client, sited):
    h, pid = sited
    email, pw, _ = make_user("owner")
    oh = login(client, email, pw)
    assert tool(client, oh, pid, "place_building", {"x_mm": 1}).status_code == 404


def test_linked_project_snapshot(client, owner, sited):
    h, pid = sited
    other = client.post("/api/projects", json={"name": "Sauna-projekti", "template": "test_building"}, headers=h).json()
    r = ok(tool(client, h, pid, "add_site_building", {"name": "Linkitetty", "linked_project_id": other["id"],
                                                       "x_mm": 12000, "y_mm": 20000}))
    b = r["spec"]["site"]["buildings"][0]
    assert b["linked_project_id"] == other["id"] and len(b["outline"]) == 4 and b["height_mm"] > 2600
    assert max(p["x"] for p in b["outline"]) == 6000 and max(p["y"] for p in b["outline"]) == 8000
    assert code(tool(client, h, pid, "add_site_building", {"name": "x", "linked_project_id": pid})) == "VALIDATION_ERROR"
    # toisen organisaation projekti → 404
    email, pw, _ = make_user("owner")
    oh = login(client, email, pw)
    foreign = client.post("/api/projects", json={"name": "Vieras", "template": "test_building"}, headers=oh).json()
    rr = tool(client, h, pid, "add_site_building", {"name": "x", "linked_project_id": foreign["id"]})
    assert rr.status_code == 404
    assert tool(client, h, pid, "add_site_building", {"name": "x", "linked_project_id": "ei-uuid"}).status_code == 404


def test_site_plan_exports(client, sited):
    h, pid = sited
    ok(tool(client, h, pid, "set_north", {"north_deg": 20}))
    ok(tool(client, h, pid, "add_site_building", {"name": "Talli", "kind": "garage", "width_mm": 5000,
                                                   "depth_mm": 4000, "x_mm": 2000, "y_mm": 22000}))
    svg = client.get(f"/api/projects/{pid}/export/site-plan.svg", headers=h)
    assert svg.status_code == 200 and svg.headers["content-type"].startswith("image/svg+xml")
    body = svg.text
    assert body.startswith("<svg") and "EI MÄÄRÄYSTENMUKAISUUSTARKASTUS" in body and "rotate(20)" in body
    assert 'data-site="boundary"' in body and 'data-site="building-SB1"' in body and "Talli" in body
    assert svg.content == client.get(f"/api/projects/{pid}/export/site-plan.svg", headers=h).content
    en = client.get(f"/api/projects/{pid}/export/site-plan.svg", headers={**h, "Accept-Language": "en"})
    assert "NOT A REGULATORY COMPLIANCE CHECK" in en.text
    pdf = client.get(f"/api/projects/{pid}/export/site-plan.pdf", headers=h)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    rep = client.get(f"/api/projects/{pid}/export/report.pdf", headers=h)
    assert rep.status_code == 200 and rep.content.startswith(b"%PDF")


# ------------------------------------------------------------------ AI-politiikka, upotus, konfiguraattori

def test_policy_ai_may_place_but_not_enter_site_data():
    for ch in ("customer", "internal"):
        allowed = policy.allowed_tool_names(ch)
        assert SITE_PLACE <= allowed and not (SITE_USER & allowed)
        for n in SITE_USER:
            err = policy.check_call(n, {}, ch)
            assert err and err["code"] == "TOOL_NOT_ALLOWED" and "käyttäjän" in err["message"]
        err = policy.check_call("add_site_building", {"name": "x", "linked_project_id": "abc"}, ch)
        assert err and err["code"] == "ARG_NOT_ALLOWED"
        assert policy.check_call("place_building", {"x_mm": 1000}, ch) is None
        shown = {t["name"]: t for t in policy.filter_tools(
            [{"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in ops.TOOLS.values()],
            ch)}
        assert not (SITE_USER & set(shown)) and "linked_project_id" not in shown["add_site_building"]["input_schema"][
            "properties"]
    assert policy.SITE_TOOLS == SITE_USER | SITE_PLACE


def test_ai_executor_place_building_is_versioned(client, owner, sited, db):
    """AI:n sijoitusehdotus kulkee saman putken kautta (source ai, kumottavissa)."""
    from app.auth import Ctx
    from app.db.models import Membership, Organization, User
    from app.services.executor import ProjectToolExecutor
    h, pid = sited
    mem = db.query(Membership).filter(Membership.organization_id == owner["org_id"]).first()
    ctx = Ctx(user=db.get(User, mem.user_id), org=db.get(Organization, owner["org_id"]), role="owner", lang="fi")
    ex = ProjectToolExecutor(db, ctx, pid)
    out = ex.call("place_building", {"x_mm": 8000, "rotation_deg": 15})
    db.commit()
    assert out["ok"], out
    ev = client.get(f"/api/projects/{pid}/events", headers=h).json()
    items = ev if isinstance(ev, list) else ev.get("items", ev.get("events", []))
    assert items[0]["tool"] == "place_building" and items[0]["source"] == "ai"
    u = ok(client.post(f"/api/projects/{pid}/undo", headers=h))
    assert u["spec"]["site"]["placement"]["x_mm"] == 7000


def test_embed_and_configurator_have_no_site_tools(client):
    from app.services.configurator import CONFIGURATOR_TOOLS
    from app.services.embed import EMBED_TOOLS
    assert not (EMBED_TOOLS & (SITE_USER | SITE_PLACE))
    assert not (CONFIGURATOR_TOOLS & (SITE_USER | SITE_PLACE))
    email, pw, _ = make_user("owner")
    h = login(client, email, pw)
    s = "t" + uuid.uuid4().hex[:10]
    assert client.patch("/api/org/branding", json={"slug": s, "published": True, "brand_name": "Testi"},
                        headers=h).status_code == 200
    assert client.patch("/api/org/embed", json={"enabled": True, "allowed_origins": [ORIGIN]},
                        headers=h).status_code == 200
    r = client.post(f"/api/public/embed/{s}/sessions", json={}, headers={"Origin": ORIGIN})
    assert r.status_code == 201, r.text
    eh = {"X-Embed-Session": r.json()["session_token"], "Origin": ORIGIN}
    names = {t["name"] for t in client.get(f"/api/public/embed/{s}/session/tools", headers=eh).json()}
    assert not (names & (SITE_USER | SITE_PLACE))
    rr = client.post(f"/api/public/embed/{s}/session/tools/place_building", json={"x_mm": 1}, headers=eh)
    assert rr.status_code == 403 and code(rr) == "FORBIDDEN"

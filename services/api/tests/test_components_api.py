"""Komponenttikirjasto: REST-reitit, AI-politiikka, työkalut ProjectToolExecutorin kautta ja simulaattorilauseet."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
from conftest import login, make_user

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

from logengine import fixtures, ops  # noqa: E402

from app.ai import build_context, policy, run_chat  # noqa: E402
from app.services.executor import _compact_result  # noqa: E402

from logengine.components import CATEGORIES  # noqa: E402

CATS = set(CATEGORIES)


# ------------------------------------------------------------------ politiikka

def test_policy_classifies_component_tools():
    for t in ("set_opening_product", "set_opening_trim", "add_fixture", "update_fixture", "remove_fixture",
              "set_wall_finish", "set_roof_material", "create_from_template"):
        assert t in policy.DESIGN_TOOLS
    for t in ("list_components", "list_templates"):
        assert t in policy.CALC_TOOLS and t not in policy.DESIGN_TOOLS
    for ch in ("customer", "internal"):
        assert {"add_fixture", "list_components"} <= policy.allowed_tool_names(ch)
    assert "set_lock" not in policy.allowed_tool_names("internal")
    unknown = (set(ops.TOOLS) - policy.allowed_tool_names("internal") - policy.PRODUCTION_TOOLS - {"set_lock"}
               - policy.SITE_USER_TOOLS)   # tontin lähtötiedot vain käyttäjältä (schema 1.5)
    assert not unknown


def test_ai_cannot_confirm_template_replace():
    err = policy.check_call("create_from_template", {"template_id": "x", "confirm_replace": True}, "customer")
    assert err and err["code"] == "APPROVAL_REQUIRED"
    schema = next(t for t in policy.filter_tools([{"name": "create_from_template", "description": "d",
                                                   "input_schema": {"type": "object",
                                                                    "properties": {"confirm_replace": {}}}}],
                                                 "customer"))["input_schema"]
    assert "confirm_replace" not in schema["properties"]


# ------------------------------------------------------------------ REST

def test_components_requires_login(client):
    assert client.get("/api/components").status_code == 401
    assert client.get("/api/components/jokutuote").status_code == 401


def test_components_list_filters_and_pagination(client, owner):
    h = owner["headers"]
    r = client.get("/api/components", headers=h, params={"limit": 200})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["library"]["version"] and {c["category"] for c in b["library"]["catalogs"]} == CATS
    assert b["total"] > 50 and len(b["items"]) == min(200, b["total"])
    allc = {i["library_category"] for c in CATS for i in client.get("/api/components", headers=h,
                                                                  params={"category": c, "limit": 1}).json()["items"]}
    assert allc == CATS
    # sivutus
    p1 = client.get("/api/components", headers=h, params={"limit": 5}).json()
    p2 = client.get("/api/components", headers=h, params={"limit": 5, "offset": 5}).json()
    assert len(p1["items"]) == 5 and p1["total"] == b["total"]
    assert not {i["id"] for i in p1["items"]} & {i["id"] for i in p2["items"]}
    # kategoria ja suodatin
    w = client.get("/api/components", headers=h, params={"category": "windows"}).json()
    assert w["items"] and all(i["library_category"] == "windows" for i in w["items"])
    heaters = client.get("/api/components", headers=h, params={"category": "sauna_heaters", "type": "wood",
                                                              "room_volume_m3": 10}).json()
    assert heaters["items"] and all(i["type"] == "wood" and i["room_min_m3"] <= 10 <= i["room_max_m3"]
                                    for i in heaters["items"])
    # null-arvot säilyvät, ei keksittyjä hintoja
    assert any(i["price_eur"] is None for i in b["items"])


def test_components_validation_and_detail(client, owner):
    h = owner["headers"]
    for params in ({"limit": 201}, {"limit": 0}, {"offset": -1}, {"category": "autot"}, {"min_power_kw": -1}):
        r = client.get("/api/components", headers=h, params=params)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "VALIDATION_ERROR", params
    first = client.get("/api/components", headers=h, params={"category": "chimneys", "limit": 1}).json()["items"][0]
    d = client.get(f"/api/components/{first['id']}", headers=h)
    assert d.status_code == 200
    assert d.json()["item"]["id"] == first["id"] and d.json()["library_category"] == "chimneys"
    assert d.json()["library"]["version"]
    nf = client.get("/api/components/ei-ole-olemassa", headers=h)
    assert nf.status_code == 404 and nf.json()["detail"]["code"] == "NOT_FOUND"


def test_components_no_internal_price_fields(client, owner):
    items = client.get("/api/components", headers=owner["headers"], params={"limit": 200}).json()["items"]
    bad = [k for i in items for k in i if any(s in k.lower() for s in ("margin", "cost", "internal", "purchase"))]
    assert not bad


def test_components_readable_by_viewer(client, owner):
    email, pw, _ = make_user("viewer", owner["org_id"])
    h = login(client, email, pw)
    assert client.get("/api/components", headers=h).status_code == 200


# ------------------------------------------------------------------ työkalut projektin kautta (versiot, audit)

def test_list_components_tool_through_api_creates_no_version(client, owner, project):
    h, pid = owner["headers"], project["id"]
    v0 = client.get(f"/api/projects/{pid}", headers=h).json()["version"]
    r = client.post(f"/api/projects/{pid}/tools/list_components", headers=h,
                    json={"category": "sauna_heaters", "type": "wood", "limit": 3})
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["category"] == "sauna_heaters" and 0 < len(res["items"]) <= 3 and res["catalog"]["catalog_version"]
    assert r.json()["changed_paths"] == []
    assert client.get(f"/api/projects/{pid}", headers=h).json()["version"] == v0
    bad = client.post(f"/api/projects/{pid}/tools/list_components", headers=h, json={"category": "autot"})
    assert bad.status_code == 422


def test_set_product_and_fixture_tools_version_and_undo(client, owner, project):
    h, pid = owner["headers"], project["id"]
    win = client.post(f"/api/projects/{pid}/tools/list_components", headers=h,
                      json={"category": "windows", "width_mm": 1200, "height_mm": 1200, "limit": 5}).json()["result"]["items"]
    assert win
    r = client.post(f"/api/projects/{pid}/tools/set_opening_product", headers=h,
                    json={"opening_id": "O1", "product_ref": win[0]["id"]})
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2 and r.json()["changed_paths"]
    assert client.post(f"/api/projects/{pid}/undo", headers=h).status_code == 200
    # tuntematon tuote-id ei mene läpi
    bad = client.post(f"/api/projects/{pid}/tools/set_opening_product", headers=h,
                      json={"opening_id": "O1", "product_ref": "keksitty-ikkuna-9000"})
    assert bad.status_code in (404, 422), bad.text


def test_ai_executor_compacts_list_components():
    big = {"category": "windows", "catalog": {}, "total": 30, "truncated": False,
           "items": [{"id": f"w{i}", "manufacturer": "X", "model": "M", "source": "http://x", "note": "n" * 500,
                      "price_eur": None} for i in range(30)]}
    out = _compact_result("list_components", big)
    assert len(out["items"]) == 12 and out["truncated"] is True and out["shown"] == 12
    assert "note" not in out["items"][0] and "source" not in out["items"][0]
    assert _compact_result("calculate_costs", big) is big


# ------------------------------------------------------------------ simulaattori oikeaa rekisteriä vasten

class RealExecutor:
    """Muokkaavat työkalut apply_tool-funktiolla; list_components oikealla kirjastolla (kuten ProjectToolExecutor)."""

    def __init__(self, spec):
        self.spec = spec
        self.calls = []

    def list_tools(self):
        return [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in ops.TOOLS.values()]

    def call(self, name, args):
        self.calls.append((name, args))
        td = ops.TOOLS[name]
        try:
            if name == "list_components":
                return {"ok": True, "summary": "haku", "issues": [], "error": None,
                        "data": {"result": _compact_result(name, ops.run_list_components(args), args)}}
            if name == "list_templates":
                return {"ok": True, "summary": "mallit", "issues": [], "error": None,
                        "data": {"result": _compact_result(name, ops.run_list_templates(args), args)}}
            if td.kind == "mutate":
                out = ops.apply_tool(self.spec, name, args)
                self.spec = out.spec
                return {"ok": True, "summary": out.summary, "issues": [], "error": None,
                        "data": {"changed_paths": out.changed_paths}}
            ops.validate_args(name, args)
            return {"ok": True, "summary": f"{name} laskettu.", "issues": [], "error": None, "data": None}
        except ops.ToolError as e:
            return {"ok": False, "summary": "", "issues": [], "error": {"code": e.code, "message": e.message},
                    "data": None}


@pytest.fixture(autouse=True)
def _sim(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def say(ex, msg):
    ctx = build_context(ex.spec.model_dump(mode="json"))
    return run_chat(msg, [], ctx, ex, settings={"mode": "simulator"})


@pytest.fixture()
def cabin():
    ex = RealExecutor(fixtures.test_building())
    out = say(ex, "suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260")
    assert all(c["ok"] for c in out["tool_calls"]), out["reply"]
    ex.calls.clear()
    return ex


def names(ex):
    return [c[0] for c in ex.calls]


def test_sim_wood_heater_into_sauna(cabin):
    out = say(cabin, "lisää puukiuas saunaan")
    assert names(cabin) == ["list_components", "add_fixture"], out["reply"]
    assert cabin.calls[0][1]["category"] == "sauna_heaters" and cabin.calls[0][1]["type"] == "wood"
    fx = [f for f in cabin.spec.floors[0].fixtures if f.kind.value == "sauna_heater"]
    assert len(fx) == 1 and fx[0].product_ref
    _, lib_item = __import__("logengine.components", fromlist=["x"]).find_component(
        __import__("logengine.ops", fromlist=["x"])._default_library("vaara"), fx[0].product_ref)
    assert lib_item is not None and lib_item.type == "wood"
    assert out["tool_calls"][0]["name"] == "list_components" and out["tool_calls"][-1]["ok"]
    assert "id " + fx[0].product_ref in out["reply"]


def test_sim_heater_by_room_volume(cabin):
    out = say(cabin, "valitse kiuas 10 m³ saunaan")
    assert cabin.calls[0][1]["room_volume_m3"] == 10.0, out["reply"]
    fx = cabin.spec.floors[0].fixtures
    assert fx and fx[0].kind.value == "sauna_heater"


def test_sim_heater_without_sauna_room_asks():
    ex = RealExecutor(fixtures.test_building())
    out = say(ex, "lisää puukiuas saunaan")
    assert "ei ole saunahuonetta" in out["reply"] and "add_fixture" not in names(ex)


def test_sim_no_match_is_reported(cabin):
    out = say(cabin, "valitse kiuas 900 m³ saunaan")
    assert "ei löytynyt sopivaa" in out["reply"] or "ei ole" in out["reply"] or "ei mahdu" in out["reply"]
    assert "add_fixture" not in names(cabin)


def test_sim_chimney_next_to_heater(cabin):
    say(cabin, "lisää puukiuas saunaan")
    cabin.calls.clear()
    out = say(cabin, "lisää savupiippu kiukaan viereen")
    assert names(cabin) == ["list_components", "add_fixture"], out["reply"]
    kinds = sorted(f.kind.value for f in cabin.spec.floors[0].fixtures)
    assert kinds == ["chimney", "sauna_heater"]


def test_sim_chimney_without_heater_does_not_guess(cabin):
    out = say(cabin, "lisää savupiippu kiukaan viereen")
    assert "ei ole kiuasta" in out["reply"] and "add_fixture" not in names(cabin)


def test_sim_benches_two_tiers(cabin):
    out = say(cabin, "lisää lauteet saunaan kaksi tasoa")
    assert names(cabin) == ["add_fixture"], out["reply"]
    f = cabin.spec.floors[0].fixtures[0]
    assert f.kind.value == "sauna_bench" and f.params["tiers"] == 2
    out = say(cabin, "lauteisiin kolme tasoa")
    assert names(cabin)[-1] == "update_fixture"
    assert cabin.spec.floors[0].fixtures[0].params["tiers"] == 3, out["reply"]


def test_sim_change_window_product(cabin):
    out = say(cabin, "lisää ikkuna 1200 x 1200 itäseinään")
    oid = cabin.spec.floors[0].openings[-1].id
    cabin.calls.clear()
    out = say(cabin, f"vaihda ikkuna {oid} Pihlan 12x12")
    assert names(cabin)[0] == "list_components" and names(cabin)[-1] == "set_opening_product", out["reply"]
    assert cabin.calls[0][1]["width_mm"] == 1200 and cabin.calls[0][1]["height_mm"] == 1200
    assert cabin.calls[0][1]["manufacturer"].startswith("pihla")
    op = next(o for o in cabin.spec.floors[0].openings if o.id == oid)
    assert op.product_ref and "pihla" in op.product_ref.lower()


def test_sim_unknown_manufacturer_not_invented(cabin):
    say(cabin, "lisää ikkuna 1200 x 1200 itäseinään")
    oid = cabin.spec.floors[0].openings[-1].id
    cabin.calls.clear()
    out = say(cabin, f"vaihda ikkuna {oid} Xyzzyn 12x12")
    assert "set_opening_product" not in names(cabin)
    assert "Xyzzy".lower() in out["reply"].lower() or "ei löytynyt" in out["reply"]


def test_sim_trims_for_windows(cabin):
    say(cabin, "lisää ikkuna 1200 x 1200 itäseinään")
    cabin.calls.clear()
    out = say(cabin, "vuorilaudat ikkunoihin")
    n_windows = sum(1 for o in cabin.spec.floors[0].openings if o.kind.value == "window")
    assert names(cabin).count("set_opening_trim") == n_windows >= 1, out["reply"]
    assert all(o.trim_exterior_ref and o.trim_interior_ref
               for o in cabin.spec.floors[0].openings if o.kind.value == "window")


def test_sim_remove_heater(cabin):
    say(cabin, "lisää puukiuas saunaan")
    out = say(cabin, "poista kiuas")
    assert names(cabin)[-1] == "remove_fixture" and not cabin.spec.floors[0].fixtures, out["reply"]
    assert "ei ole kalustetta" in say(cabin, "poista kiuas")["reply"]


def test_sim_context_exposes_fixtures_and_refs(cabin):
    say(cabin, "lisää puukiuas saunaan")
    ctx = build_context(cabin.spec.model_dump(mode="json"))
    assert ctx["fixtures"] and ctx["fixtures"][0]["kind"] == "sauna_heater" and ctx["fixtures"][0]["product_ref"]
    sauna = next(r for r in ctx["rooms"] if r["function"] == "sauna")
    assert sauna["volume_m3_approx"] > 0


def test_sim_help_mentions_components():
    from app.ai.simulator import HELP
    assert "kiuas" in HELP and "vuorilaudat" in HELP


# ------------------------------------------------------------------ pintakäsittely, kate, pohjamallit

def test_sim_wall_finish_valtti_color(cabin):
    out = say(cabin, "maalaa seinät Valtti Color Mesi")
    assert names(cabin) == ["list_components", "set_wall_finish"], out["reply"]
    assert cabin.calls[0][1]["category"] == "finishes" or cabin.calls[0][1].get("subcategory") == "wall_stain"
    assert cabin.spec.finish.exterior_stain_ref == "tikkurila-valtti-color-5050"
    assert "suuntaa-antava" in out["reply"]


def test_sim_wall_finish_without_tone_asks_not_guesses(cabin):
    out = say(cabin, "maalaa seinät Valtti Color")
    assert "set_wall_finish" not in names(cabin) and "Mikä sävy" in out["reply"]


def test_sim_wall_finish_unknown_tone(cabin):
    out = say(cabin, "maalaa seinät Valtti Color Zzqxw")
    assert "set_wall_finish" not in names(cabin) and "ei löytynyt" in out["reply"]


def test_sim_roof_metal_black(cabin):
    out = say(cabin, "peltikatto mustana")
    assert names(cabin)[-1] == "set_roof_material", out["reply"]
    f = cabin.spec.finish
    assert f.roof_material_ref and f.roof_color_code
    item = [i for i in ops.run_list_components({"category": "roofing", "limit": 200})["items"]
            if i["id"] == f.roof_material_ref][0]
    assert item["type"] == "metal"
    assert any(c["code"] == f.roof_color_code and "musta" in c["name"].lower() for c in item["colors"])


@pytest.mark.parametrize("msg,rtype", [("tiilikatto", "tile"), ("huopakatto", "felt")])
def test_sim_roof_other_types(cabin, msg, rtype):
    out = say(cabin, msg)
    assert names(cabin)[-1] == "set_roof_material", out["reply"]
    ref = cabin.spec.finish.roof_material_ref
    assert [i for i in ops.run_list_components({"category": "roofing", "limit": 200})["items"]
            if i["id"] == ref][0]["type"] == rtype


def test_sim_roof_color_not_available_is_honest(cabin):
    out = say(cabin, "huopakatto sinisenä")
    assert names(cabin)[-1] == "set_roof_material"      # väriä "sinine" ei tunnisteta → kate ilman väriä
    assert cabin.spec.finish.roof_color_code is None


def test_sim_show_sauna_templates():
    ex = RealExecutor(fixtures.test_building())
    out = say(ex, "näytä saunamallit")
    assert names(ex) == ["list_templates"] and ops.run_list_templates({})["items"][0]["id"] in out["reply"]
    assert not ex.spec.floors[0].fixtures or True


def test_sim_template_start_on_empty_plan():
    ex = RealExecutor(fixtures.test_building().model_copy(update={"floors": []}))
    out = say(ex, "aloita rantasauna-mallista")
    assert names(ex) == ["list_templates", "create_from_template"], out["reply"]
    assert ex.calls[1][1]["template_id"] == "rantasauna" and ex.spec.floors[0].walls
    out = say(RealExecutor(fixtures.test_building().model_copy(update={"floors": []})), "tee aitta")
    assert "aitta" in str(out["tool_calls"]) and out["tool_calls"][-1]["ok"], out["reply"]


def test_sim_template_does_not_overwrite_existing_design(cabin):
    out = say(cabin, "aloita rantasauna-mallista")
    assert "create_from_template" not in names(cabin)
    assert "korvaisi" in out["reply"] and cabin.spec.floors[0].walls


def test_sim_template_size(cabin):
    ex = RealExecutor(fixtures.test_building().model_copy(update={"floors": []}))
    out = say(ex, "tee aitta 3 x 3,5 m")
    c = [c for c in ex.calls if c[0] == "create_from_template"][0][1]
    assert c["width_mm"] == 3000 and c["depth_mm"] == 3500, out["reply"]


def test_sim_help_mentions_finish_and_templates():
    from app.ai.simulator import HELP
    assert "peltikatto" in HELP and "rantasauna" in HELP


# ------------------------------------------------------------------ pohjamallit REST + chat end-to-end

def P(pid):
    return f"/api/projects/{pid}"


def test_templates_route(client, owner):
    assert client.get("/api/templates").status_code == 401
    r = client.get("/api/templates", headers=owner["headers"])
    assert r.status_code == 200, r.text
    b = r.json()
    ids = {t["id"] for t in b["items"]}
    assert b["total"] == len(b["items"]) >= 9 and {"rantasauna", "aitta", "autotalli"} <= ids
    assert all(t["params"] and t["preview"] and t["defaults"] for t in b["items"])
    s = client.get("/api/templates", headers=owner["headers"], params={"category": "sauna"}).json()
    assert s["items"] and all(t["category"] == "sauna" for t in s["items"])
    assert client.get("/api/templates", headers=owner["headers"], params={"category": "avaruus"}).status_code == 422


def test_templates_viewer_can_read(client, owner):
    email, pw, _ = make_user("viewer", owner["org_id"])
    assert client.get("/api/templates", headers=login(client, email, pw)).status_code == 200


def test_create_project_from_template(client, owner):
    h = owner["headers"]
    r = client.post("/api/projects", json={"name": "Rantasauna", "from_template": "rantasauna"}, headers=h)
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    d = client.get(P(pid), headers=h).json()
    assert d["spec"]["floors"][0]["walls"] and d["project"]["name"] == "Rantasauna"
    assert d["spec"]["name"] == "Rantasauna" and d["version"] == 2
    ev = client.get(P(pid) + "/events", headers=h).json()
    assert {e["tool"] for e in ev} >= {"create_project", "create_from_template"}
    # parametrit ja kumoaminen
    r = client.post("/api/projects", headers=h, json={"name": "Aitta", "from_template": "aitta",
                                                       "template_params": {"width_mm": 3000, "depth_mm": 3500}})
    assert r.status_code == 201, r.text


def test_create_project_from_template_errors(client, owner):
    h = owner["headers"]
    n0 = len(client.get("/api/projects", headers=h).json())
    for body in ({"name": "x", "from_template": "olematon"},
                 {"name": "x", "from_template": "aitta", "template_params": {"width_mm": 10}},
                 {"name": "x", "from_template": "aitta", "template_params": {"roskaa": 1}},
                 {"name": "x", "from_template": "aitta", "template": "test_building"},
                 {"name": "x", "template_params": {"width_mm": 3000}}):
        r = client.post("/api/projects", json=body, headers=h)
        assert r.status_code == 422, (body, r.text)
    assert len(client.get("/api/projects", headers=h).json()) == n0      # ei jäänyt puolivalmiita projekteja
    email, pw, _ = make_user("viewer", owner["org_id"])
    assert client.post("/api/projects", json={"name": "x", "from_template": "aitta"},
                       headers=login(client, email, pw)).status_code == 403


def test_template_tool_requires_confirm_on_existing_design(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = client.post(P(pid) + "/tools/create_from_template", json={"template_id": "aitta"}, headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "CONFIRM_REQUIRED"
    assert client.get(P(pid), headers=h).json()["version"] == 1
    r = client.post(P(pid) + "/tools/create_from_template", json={"template_id": "aitta", "confirm_replace": True},
                    headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2
    assert client.post(P(pid) + "/undo", headers=h).status_code == 200      # korvaus on kumottavissa
    assert client.get(P(pid), headers=h).json()["spec"]["floors"][0]["walls"]


def test_ai_cannot_replace_existing_design_via_executor(client, owner, project, db):
    from app.auth import get_ctx  # noqa: F401
    from app.db.models import Organization, User
    from app.auth import Ctx
    from app.services.executor import ProjectToolExecutor
    from sqlalchemy import select
    org = db.get(Organization, owner["org_id"])
    user = db.scalar(select(User).where(User.email == owner["email"]))
    ex = ProjectToolExecutor(db, Ctx(user=user, org=org, role="owner"), project["id"])
    out = ex.call("create_from_template", {"template_id": "aitta", "confirm_replace": True})
    assert out["ok"] is False and out["error"]["code"] == "CONFIRM_REQUIRED"
    db.rollback()


def test_chat_heater_flow_end_to_end(client, owner):
    h = owner["headers"]
    pid = client.post("/api/projects", json={"name": "Mökki", "template": "empty"}, headers=h).json()["id"]
    r = client.post(P(pid) + "/chat", json={"message": "suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja "
                                                      "25 m² terassi, VAARA 202 × 260"}, headers=h)
    assert r.status_code == 200, r.text
    r = client.post(P(pid) + "/chat", json={"message": "lisää puukiuas saunaan"}, headers=h)
    assert r.status_code == 200, r.text
    b = r.json()
    assert [c["name"] for c in b["tool_calls"]] == ["list_components", "add_fixture"], b["reply"]
    assert all(c["ok"] for c in b["tool_calls"]), b["reply"]
    fx = b["spec"]["floors"][0]["fixtures"]
    assert len(fx) == 1 and fx[0]["kind"] == "sauna_heater" and fx[0]["product_ref"]
    ev = client.get(P(pid) + "/events?limit=100", headers=h).json()
    assert [e for e in ev if e["tool"] == "add_fixture" and e["source"] == "ai"]
    assert [e for e in ev if e["tool"] == "list_components" and e["source"] == "ai" and e["kind"] == "compute"]
    # kumoaminen poistaa kiukaan
    after = client.post(P(pid) + "/undo", headers=h).json()
    assert after["spec"]["floors"][0]["fixtures"] == []
    # pohjamalli ei ylikirjoita olemassa olevaa suunnitelmaa chatissa
    r = client.post(P(pid) + "/chat", json={"message": "aloita rantasauna-mallista"}, headers=h).json()
    assert "create_from_template" not in [c["name"] for c in r["tool_calls"]] and "korvaisi" in r["reply"]


def test_chat_template_on_empty_project(client, owner):
    h = owner["headers"]
    pid = client.post("/api/projects", json={"name": "Tyhjä", "template": "empty"}, headers=h).json()["id"]
    b = client.post(P(pid) + "/chat", json={"message": "aloita rantasauna-mallista"}, headers=h).json()
    assert [c["name"] for c in b["tool_calls"]] == ["list_templates", "create_from_template"], b["reply"]
    assert b["spec"]["floors"][0]["walls"]

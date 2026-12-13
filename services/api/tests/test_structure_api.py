"""Kantavat rakenteet (schema 1.4) API:n kautta: työkalut, kumoa/palauta, AI-politiikka, simulaattori, upotuksen ja
konfiguraattorin rajat, hintaryhmä "Kattorakenne", tilausluonnoksen rakenneosat ja sisäisten kenttien puuttuminen."""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest
from conftest import login, make_user

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

from logengine import fixtures, ops  # noqa: E402

from app.ai import build_context, policy, run_chat  # noqa: E402

STRUCT_TOOLS = {"set_roof_structure", "add_column", "add_beam", "update_structural_member", "remove_structural_member"}
ORIGIN = "https://shop.example.com"
# Sama joukko kuin test_configurator.py (D-011): sisäisiä kustannus- ja katekenttiä ei asiakasvastauksiin
FORBIDDEN_KEYS = {"cost_cents", "cost_eur", "internal_total_eur", "margin_pct", "margin_cents", "effective_margin_pct",
                  "internal_lines", "internal_notes", "unit_cost_eur", "unit_price_eur", "total_eur", "overhead_pct",
                  "bar_price_eur", "raw_material_price", "customer_total_excl_vat_eur", "customer_total_incl_vat_eur",
                  "price_eur", "is_example_price", "cutting_plan", "material_balance", "pricing",
                  "costs", "savings_eur", "general_margin_pct"}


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


def tool(client, h, pid, name, args=None):
    return client.post(f"/api/projects/{pid}/tools/{name}", json=args if args is not None else {}, headers=h)


# ------------------------------------------------------------------ politiikka

def test_policy_structure_tools_and_denied_snow_load():
    assert STRUCT_TOOLS <= policy.DESIGN_TOOLS
    for ch in ("customer", "internal"):
        assert STRUCT_TOOLS <= policy.allowed_tool_names(ch)
        err = policy.check_call("set_roof_structure", {"system": "rafters", "snow_load_kn_m2": 2.75,
                                                       "snow_load_source": "arvaus"}, ch)
        assert err and err["code"] == "ARG_NOT_ALLOWED", ch
        assert policy.check_call("set_roof_structure", {"system": "trusses", "spacing_mm": 900}, ch) is None
    td = ops.TOOLS["set_roof_structure"]
    schema = (policy.filter_tools([{"name": td.name, "description": td.description,
                                        "input_schema": td.input_schema}], "customer"))[0]["input_schema"]
    assert "system" in schema["properties"]
    assert not {"snow_load_kn_m2", "snow_load_source"} & set(schema["properties"])
    assert policy.EMBED_ARG_ALLOWLIST == {"set_roof_structure": {"system"}}


# ------------------------------------------------------------------ työkalut projektille, undo/redo

def test_project_structure_tools_undo_redo(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = tool(client, h, pid, "set_roof_structure", {"system": "rafters"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["spec"]["roof"]["structure"]["system"] == "rafters"
    st = d["model"]["structure"]
    kinds = {m["kind"] for m in st["members"]}
    assert {"rafter", "ridge_beam"} <= kinds, kinds
    assert all(m["id"] and m["length_mm"] > 0 and m["volume_m3"] > 0 for m in st["members"])
    assert any(i["code"] == "SNOW_LOAD_UNKNOWN" for i in d["issues"]) and st["snow_load_kn_m2"] is None
    assert d["spec"]["schema_version"] == "1.4"
    v_rafters = d["version"]

    # tuntematon poikkileikkaus ja kirjaston käyttötarkoitus → 422
    assert tool(client, h, pid, "set_roof_structure", {"system": "rafters", "member_section": "ei-ole"}).status_code == 422
    assert tool(client, h, pid, "add_column", {"x_mm": 3000, "y_mm": 4000, "section_id": "c24-48x198"}).status_code == 422

    r = tool(client, h, pid, "add_column", {"x_mm": 3000, "y_mm": 4000, "section_id": "gl30c-140x140",
                                            "purpose": "ridge_support"})
    assert r.status_code == 200, r.text
    assert [c["id"] for c in r.json()["spec"]["columns"]] == ["C1"]
    r = tool(client, h, pid, "add_beam", {"start": {"x": 1000, "y": 4000}, "end": {"x": 5000, "y": 4000},
                                          "section_id": "gl30c-90x270", "support_ids": ["C1"]})
    assert r.status_code == 200, r.text
    assert [b["id"] for b in r.json()["spec"]["beams"]] == ["B1"]
    ids = {m["id"] for m in r.json()["model"]["structure"]["members"]}
    assert {"C1", "B1"} <= ids
    # tuntematon tuki → 422
    assert tool(client, h, pid, "add_beam", {"start": {"x": 1000, "y": 3000}, "end": {"x": 5000, "y": 3000},
                                             "section_id": "gl30c-90x270", "support_ids": ["C9"]}).status_code == 422
    r = tool(client, h, pid, "update_structural_member", {"member_id": "C1", "x_mm": 3100})
    assert r.status_code == 200, r.text
    assert r.json()["spec"]["columns"][0]["x_mm"] == 3100
    r = tool(client, h, pid, "remove_structural_member", {"member_id": "C1"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["spec"]["columns"] == [] and d["spec"]["beams"][0]["support_ids"] == []
    assert tool(client, h, pid, "remove_structural_member", {"member_id": "C1"}).status_code in (404, 422)

    # undo palauttaa pilarin ja tuen, redo poistaa sen taas
    u = client.post(f"/api/projects/{pid}/undo", headers=h)
    assert u.status_code == 200, u.text
    assert u.json()["spec"]["columns"][0]["x_mm"] == 3100 and u.json()["spec"]["beams"][0]["support_ids"] == ["C1"]
    rd = client.post(f"/api/projects/{pid}/redo", headers=h)
    assert rd.status_code == 200 and rd.json()["spec"]["columns"] == []
    # neljä undoa → takaisin pelkkiin parsiin; viides → ei rakennetta
    for _ in range(4):
        u = client.post(f"/api/projects/{pid}/undo", headers=h)
        assert u.status_code == 200, u.text
    assert u.json()["version"] > v_rafters and u.json()["spec"].get("columns", []) == []
    assert u.json()["spec"]["roof"]["structure"]["system"] == "rafters"
    u = client.post(f"/api/projects/{pid}/undo", headers=h)
    assert (u.json()["spec"]["roof"].get("structure")) is None and "structure" not in u.json()["model"]


def test_tools_listing_contains_structure_schemas(client):
    tools = {t["name"]: t for t in client.get("/api/tools").json()}
    assert STRUCT_TOOLS <= set(tools)
    assert all(tools[n]["kind"] == "mutate" for n in STRUCT_TOOLS)
    sysenum = tools["set_roof_structure"]["input_schema"]["properties"]["system"]
    assert "trusses" in str(sysenum) and "purlins" in str(sysenum)


def test_costs_and_purchase_order_structural_lines(client, owner, project):
    h, pid = owner["headers"], project["id"]
    assert tool(client, h, pid, "set_roof_structure", {"system": "trusses"}).status_code == 200
    c = tool(client, h, pid, "calculate_costs")
    assert c.status_code == 200, c.text
    cats = {ln["category"] for ln in c.json()["result"]["lines"]}
    assert "roof_structure" in cats, cats
    r = tool(client, h, pid, "create_purchase_order_draft", {"delivery_address": "Testitie 1, Rovaniemi"})
    assert r.status_code == 200, r.text
    po = client.get(f"/api/projects/{pid}/purchase-orders", headers=h).json()[0]
    data = po["data"]
    assert data["truss_order"] and data["truss_order"][0]["count"] > 0 and data["truss_order"][0]["span_mm"] > 0
    assert data["structural_lines"] and all(x["category"] != "truss" for x in data["structural_lines"])
    assert "ei Vaaran hirsitoimituksena" in data["structural_note"]
    assert po["sent"] is False


# ------------------------------------------------------------------ simulaattori

class _Exec:
    def __init__(self, spec):
        self.spec, self.calls = spec, []

    def list_tools(self):
        return [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in ops.TOOLS.values()]

    def call(self, name, args):
        self.calls.append((name, args))
        try:
            if ops.TOOLS[name].kind == "mutate":
                out = ops.apply_tool(self.spec, name, args)
                self.spec = out.spec
                return {"ok": True, "summary": out.summary, "issues": [], "error": None,
                        "data": {"changed_paths": out.changed_paths}}
            ops.validate_args(name, args)
            return {"ok": True, "summary": "ok", "issues": [], "error": None, "data": None}
        except ops.ToolError as e:
            return {"ok": False, "summary": "", "issues": [], "error": {"code": e.code, "message": e.message},
                    "data": None}


def _say(ex, msg):
    return run_chat(msg, [], build_context(ex.spec.model_dump(mode="json")), ex, settings={"mode": "simulator"})


def test_simulator_roof_structure(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    ex = _Exec(fixtures.test_building())
    out = _say(ex, "käytä kattoristikoita k600")
    assert ex.calls == [("set_roof_structure", {"system": "trusses", "spacing_mm": 600.0})], out["reply"]
    assert ex.spec.roof.structure.system.value == "trusses"
    ex.calls.clear()
    _say(ex, "vaihda kattoparret ja harjapalkki")
    assert ex.calls == [("set_roof_structure", {"system": "rafters"})]
    ex.calls.clear()
    out = _say(ex, "lisää pilari terassin kulmaan")
    assert ex.calls == [] and "add_column" in out["reply"]
    out = _say(ex, "millainen kattorakenne?")
    assert ex.calls == [] and "kattoristikot" in out["reply"]


# ------------------------------------------------------------------ upotus

@pytest.fixture()
def embed_org(client):
    email, pw, org = make_user("owner")
    h = login(client, email, pw)
    s = "t" + uuid.uuid4().hex[:10]
    assert client.patch("/api/org/branding", json={"slug": s, "published": True, "brand_name": "Testi"},
                        headers=h).status_code == 200
    assert client.patch("/api/org/embed", json={"enabled": True, "allowed_origins": [ORIGIN]},
                        headers=h).status_code == 200
    return s


def test_embed_only_system_choice(client, embed_org):
    s = embed_org
    r = client.post(f"/api/public/embed/{s}/sessions", json={}, headers={"Origin": ORIGIN})
    assert r.status_code == 201, r.text
    eh = {"X-Embed-Session": r.json()["session_token"], "Origin": ORIGIN}
    tools = {t["name"]: t for t in client.get(f"/api/public/embed/{s}/session/tools", headers=eh).json()}
    assert "set_roof_structure" in tools
    assert not (STRUCT_TOOLS - {"set_roof_structure"}) & set(tools)
    assert set(tools["set_roof_structure"]["input_schema"]["properties"]) == {"system"}
    url = f"/api/public/embed/{s}/session/tools/"
    assert client.post(url + "create_building", json={"width_mm": 6000, "depth_mm": 8000}, headers=eh).status_code == 200
    ok = client.post(url + "set_roof_structure", json={"system": "trusses"}, headers=eh)
    assert ok.status_code == 200, ok.text
    assert ok.json()["spec"]["roof"]["structure"]["system"] == "trusses"
    assert not keys_in(ok.json()) & FORBIDDEN_KEYS
    for extra in ({"spacing_mm": 600}, {"snow_load_kn_m2": 2.0, "snow_load_source": "x"}, {"member_section": "c24-48x98"}):
        rr = client.post(url + "set_roof_structure", json={"system": "rafters", **extra}, headers=eh)
        assert rr.status_code == 403 and code(rr) == "ARG_NOT_ALLOWED", (extra, rr.text)
    for name, args in (("add_column", {"x_mm": 1000, "y_mm": 1000, "section_id": "gl30c-140x140"}),
                       ("add_beam", {"start": {"x": 0, "y": 0}, "end": {"x": 1000, "y": 0}, "section_id": "gl30c-90x270"}),
                       ("update_structural_member", {"member_id": "C1"}),
                       ("remove_structural_member", {"member_id": "C1"})):
        rr = client.post(url + name, json=args, headers=eh)
        assert rr.status_code == 403 and code(rr) == "FORBIDDEN", (name, rr.text)


# ------------------------------------------------------------------ konfiguraattori

@pytest.fixture()
def cfg(client):
    email, pw, org = make_user("owner")
    h = login(client, email, pw)
    s = "c" + uuid.uuid4().hex[:10]
    assert client.patch("/api/org/branding", json={"slug": s}, headers=h).status_code == 200
    assert client.patch("/api/org/configurator", json={"enabled": True, "allowed_origins": [ORIGIN]},
                        headers=h).status_code == 200
    base = f"/api/public/configurator/{s}"
    r = client.post(base + "/sessions", json={}, headers={"Origin": ORIGIN})
    assert r.status_code == 201, r.text
    return {"base": base, "h": {"X-Configurator-Session": r.json()["session_token"], "Origin": ORIGIN},
            "state": r.json()}


def test_configurator_options_list_structures(client, cfg):
    o = client.get(cfg["base"] + "/options", headers={"Origin": ORIGIN}).json()
    ids = [x["id"] for x in o["roof"]["structures"]]
    assert ids == ["trusses", "rafters", "purlins"]
    assert next(x for x in o["roof"]["structures"] if x["id"] == "purlins")["roof_types"] == ["gable", "shed"]
    assert all(t["roof_structure_default"] in ids for t in o["templates"])
    assert {"id": "roof_structure", "label": "Kattorakenne"} in o["price_groups"]
    assert not keys_in(o) & FORBIDDEN_KEYS


def test_configurator_structure_change_price_group_and_deltas(client, cfg):
    st = cfg["state"]
    assert st["config"]["roof"]["structure"] is None
    g0 = {g["id"]: g for g in st["price"]["groups"]}
    assert g0["roof_structure"]["price_status"] in ("priced", "partial") and g0["roof_structure"]["net_cents"] > 0
    assert st["model"]["structure"]["members"]
    d = client.get(cfg["base"] + "/session/deltas", params={"step": "roof"}, headers=cfg["h"])
    assert d.status_code == 200, d.text
    items = {i["option_id"]: i for i in d.json()["items"]}
    assert {"roof_structure:trusses", "roof_structure:rafters", "roof_structure:purlins"} <= set(items)
    assert any(i["status"] == "priced" and i["delta_gross_cents"] == 0
               for k, i in items.items() if k.startswith("roof_structure:"))     # nykyinen (oletus) = 0
    assert not keys_in(d.json()) & FORBIDDEN_KEYS

    r = client.patch(cfg["base"] + "/session/config", json={"roof": {"structure": "trusses"}}, headers=cfg["h"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["config"]["roof"]["structure"] == "trusses"
    assert j["spec"]["roof"]["structure"]["system"] == "trusses"
    g1 = {g["id"]: g for g in j["price"]["groups"]}
    assert g1["roof_structure"]["net_cents"] is not None
    exp = items["roof_structure:trusses"]
    if exp["status"] == "priced":
        assert j["price"]["totals"]["gross_cents"] == exp["total_gross_cents"]
    assert sum(g["net_cents"] for g in j["price"]["groups"] if g["net_cents"] is not None) == j["price"]["totals"]["net_cents"]
    assert not keys_in(j) & FORBIDDEN_KEYS

    # tuntematon järjestelmä ja vapaat argumentit eivät mene läpi
    bad = client.patch(cfg["base"] + "/session/config", json={"roof": {"structure": "none"}}, headers=cfg["h"])
    assert bad.status_code == 422
    bad = client.patch(cfg["base"] + "/session/config", json={"roof": {"structure": "rafters", "spacing_mm": 600}},
                       headers=cfg["h"])
    assert bad.status_code == 422
    # undo palauttaa oletukseen
    u = client.post(cfg["base"] + "/session/undo", headers=cfg["h"])
    assert u.status_code == 200 and u.json()["config"]["roof"]["structure"] is None


def test_configurator_purlins_flat_roof(client, cfg):
    h, base = cfg["h"], cfg["base"]
    r = client.patch(base + "/session/config", json={"roof": {"structure": "purlins"}}, headers=h)
    assert r.status_code == 200, r.text
    # kattotyypin vaihto tasakatoksi palauttaa rakenteen mallin oletukseen
    r = client.patch(base + "/session/config", json={"params": {"roof_type": "flat"}}, headers=h)
    assert r.status_code == 200, r.text            # oletusmalli (vierasmaja) sallii tasakaton
    assert r.json()["config"]["roof"]["structure"] is None
    assert r.json()["spec"]["roof"]["structure"]["system"] == "rafters"     # tasakatossa vasat
    bad = client.patch(base + "/session/config", json={"roof": {"structure": "purlins"}}, headers=h)
    assert bad.status_code == 422 and code(bad) == "CONFIG_INVALID"
    d = client.get(base + "/session/deltas", params={"step": "roof"}, headers=h).json()
    assert {i["option_id"]: i for i in d["items"]}["roof_structure:purlins"]["status"] == "unavailable"

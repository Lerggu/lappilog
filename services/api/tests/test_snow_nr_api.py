"""Lumikuorma (OQ-ST-002), NR-ristikkotiedot tilausluonnoksessa ja moduulimitoitetut pohjamallit (katos, varasto,
konehalli) API:n ja konfiguraattorin kautta."""
from __future__ import annotations

import sys
from pathlib import Path

from test_configurator import ORIGIN, P, assert_no_internal, change, code, hd, start  # noqa: F401
from test_configurator import cfg_org, sess  # noqa: F401  (pytest-fixturet)

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

from app.ai import policy  # noqa: E402

SNOW = {"system": "trusses", "snow_load_kn_m2": 2.75, "snow_load_source": "YM 6/16 kartta (testi)"}


def tool(client, h, pid, name, args=None):
    return client.post(f"/api/projects/{pid}/tools/{name}", json=args if args is not None else {}, headers=h)


def test_snow_load_project_country_and_roof_load(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = tool(client, h, pid, "set_roof_structure", SNOW)
    assert r.status_code == 200, r.text
    d = r.json()
    st = d["spec"]["roof"]["structure"]
    assert (st["snow_load_kn_m2"], st["snow_load_country"]) == (2.75, "FI")     # organisaation maa (FI)
    ms = d["model"]["structure"]
    assert ms["snow_load_status"] == "user_entered" and ms["snow_load_source"] == "YM 6/16 kartta (testi)"
    rsl = ms["roof_snow_load"]
    assert (rsl["mu1"], rsl["roof_kn_m2"], rsl["status"]) == (0.8, 2.2, "preliminary")
    issues = {i["code"]: i for i in d["issues"]}
    assert "ROOF_SNOW_LOAD_PRELIMINARY" in issues and "SNOW_LOAD_UNKNOWN" not in issues
    assert issues["ROOF_SNOW_LOAD_PRELIMINARY"]["severity"] == "warning"
    t = ms["trusses"][0]
    assert t["type_name_fi"] == "harjaristikko" and t["min_chord_height_mm"] == 90 and t["two_part"] is False
    # arvo kansallisen liitteen joukon ulkopuolelta → 422, versio ei muutu
    bad = tool(client, h, pid, "set_roof_structure", {**SNOW, "snow_load_kn_m2": 2.6})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "VALIDATION_ERROR"
    assert "2,75" in bad.json()["detail"]["message"]
    # projektin maa SE (ei lähteellistä arvojoukkoa) → arvo hyväksytään tarkistamattomana
    assert client.patch(f"/api/projects/{pid}", json={"country": "SE"}, headers=h).status_code == 200
    ok = tool(client, h, pid, "set_roof_structure", {**SNOW, "snow_load_kn_m2": 2.6})
    assert ok.status_code == 200, ok.text
    assert ok.json()["spec"]["roof"]["structure"]["snow_load_country"] == "SE"
    assert any(i["code"] == "SNOW_LOAD_NATIONAL_VALUES_MISSING" for i in ok.json()["issues"])
    # kumoa palauttaa FI-arvon
    u = client.post(f"/api/projects/{pid}/undo", headers=h)
    assert u.status_code == 200, u.text
    assert u.json()["spec"]["roof"]["structure"]["snow_load_kn_m2"] == 2.75


def test_purchase_order_truss_order_carries_snow_and_nr(client, owner, project):
    h, pid = owner["headers"], project["id"]
    assert tool(client, h, pid, "set_roof_structure", SNOW).status_code == 200
    r = tool(client, h, pid, "create_purchase_order_draft", {"delivery_address": "Testitie 1, Rovaniemi"})
    assert r.status_code == 200, r.text
    data = client.get(f"/api/projects/{pid}/purchase-orders", headers=h).json()[0]["data"]
    t = data["truss_order"][0]
    assert (t["ground_snow_load_kn_m2"], t["roof_snow_load_kn_m2"]) == (2.75, 2.2)
    assert t["type_name_fi"] == "harjaristikko" and t["height_mm"] > 0 and t["two_part"] is False
    assert (t["min_thickness_mm"], t["min_chord_height_mm"], t["min_web_height_mm"]) == (42, 90, 68)
    sl = data["snow_load"]
    assert (sl["ground_kn_m2"], sl["ground_status"], sl["country"], sl["roof_kn_m2"], sl["roof_status"]) == \
        (2.75, "user_entered", "FI", 2.2, "preliminary")
    assert "ei mitoitus" in sl["note"]


def test_purchase_order_without_snow_load(client, owner, project):
    h, pid = owner["headers"], project["id"]
    assert tool(client, h, pid, "set_roof_structure", {"system": "trusses"}).status_code == 200
    assert tool(client, h, pid, "create_purchase_order_draft", {"delivery_address": "X"}).status_code == 200
    data = client.get(f"/api/projects/{pid}/purchase-orders", headers=h).json()[0]["data"]
    assert data["truss_order"][0]["ground_snow_load_kn_m2"] is None and data["snow_load"]["roof_status"] == "missing"


def test_ai_cannot_set_snow_load_country():
    for ch in ("customer", "internal"):
        err = policy.check_call("set_roof_structure", {"system": "trusses", "snow_load_country": "FI"}, ch)
        assert err and err["code"] == "ARG_NOT_ALLOWED"


def test_countries_api_exposes_fi_snow_values(client):
    c = client.get("/api/countries").json()
    fi = next(x for x in c["countries"] if x["code"] == "FI")
    assert fi["snow_load"]["characteristic_ground_values_kn_m2"] == [2.0, 2.5, 2.75, 3.0, 3.5]
    assert fi["snow_load"]["value"] is None
    se = next(x for x in c["countries"] if x["code"] == "SE")
    assert se["snow_load"]["characteristic_ground_values_kn_m2"] is None


# ------------------------------------------------------------------ konfiguraattori: uudet mallit

NEW = ("katos", "varasto", "konehalli")


def test_options_list_module_templates(client, cfg_org):  # noqa: F811
    o = client.get(P(cfg_org) + "/options", headers={"Origin": ORIGIN}).json()
    by = {t["id"]: t for t in o["templates"]}
    for tid in NEW:
        ps = {p["name"]: p for p in by[tid]["params"]}
        assert ps["width_mm"]["step"] == 2400 and ps["depth_mm"]["step"] == 2400
        assert by[tid]["price_from"]["gross_cents"] > 0
    assert by["katos"]["roof_structure_default"] == "trusses"
    assert {p["name"]: p for p in by["saunamokki"]["params"]}["width_mm"]["step"] == 100   # ennallaan


def test_configurator_module_templates_price_and_step(client, sess):  # noqa: F811
    prices = {}
    for tid in NEW:
        j = change(client, sess, {"template_id": tid})
        assert j.status_code == 200, (tid, j.text)
        s = j.json()
        assert s["price"]["available"] and s["price"]["totals"]["gross_cents"] > 0
        assert not [i for i in s["issues"] if i["severity"] == "error"], tid
        assert_no_internal(s)
        prices[tid] = s["price"]["totals"]["gross_cents"]
    # konehalli on viimeisenä: moduulijaon ulkopuolinen mitta hylätään, moduulin mukainen hyväksytään
    r = change(client, sess, {"params": {"width_mm": 8000}})
    assert r.status_code == 422 and code(r) == "CONFIG_INVALID"
    bigger = change(client, sess, {"params": {"width_mm": 9600}})
    assert bigger.status_code == 200 and bigger.json()["price"]["totals"]["gross_cents"] > prices["konehalli"]
    # sama konfiguraatio → sama hinta (deterministinen)
    again = change(client, sess, {"params": {"width_mm": 7200}})
    assert again.json()["price"]["totals"]["gross_cents"] == prices["konehalli"]


def test_configurator_katos_has_columns_and_open_side(client, cfg_org):  # noqa: F811
    r = start(client, cfg_org, config={"template_id": "katos"})
    assert r.status_code == 201, r.text
    s = r.json()
    assert len(s["spec"]["columns"]) == 4 and s["spec"]["beams"][0]["purpose"] == "open_space"
    codes_ = {i["code"] for i in s["issues"]}
    assert "OPEN_SIDES_BY_DESIGN" in codes_ and "EXTERIOR_PERIMETER_OPEN" not in codes_
    assert s["model"]["structure"]["trusses"][0]["span_mm"] == 4800

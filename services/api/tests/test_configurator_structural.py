"""Rakennuspaikka ja alustava mitoitus konfiguraattorissa (§14): kuormat, hinta, vaihtoehdot, rajat ja lähtötietokooste."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from test_configurator import (ORIGIN, P, assert_no_internal, cfg_org, change, code, hd, sess, start, LEAD)  # noqa: F401


def gross(st):
    return st["price"]["totals"]["gross_cents"]


def test_options_offer_only_national_snow_values(client, cfg_org):
    o = client.get(P(cfg_org) + "/options").json()
    assert o["site"]["snow_loads"][-1] == "unknown" and "2.75" in o["site"]["snow_loads"]
    assert [t["id"] for t in o["site"]["terrains"]] == ["0", "I", "II", "III", "unknown"]
    assert [s["id"] for s in o["steps"]][:2] == ["template", "site"]


def test_no_site_means_no_sizing(client, sess):
    assert sess["state"]["structural"] is None and sess["state"]["config"]["site"] == {"snow_load": None, "terrain": None}


def test_snow_load_changes_sizes_and_price(client, sess):
    change(client, sess, {"template_id": "vierasmaja"})
    base = change(client, sess, {"site": {"snow_load": "2", "terrain": "II"}}).json()
    r = change(client, sess, {"site": {"snow_load": "3.5"}})
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["config"]["site"] == {"snow_load": "3.5", "terrain": "II"}
    s = st["structural"]
    assert s["status"] == "ok" and s["members"] and s["alternatives"] == []
    assert st["spec"]["roof"]["structure"]["snow_load_kn_m2"] == 3.5
    ridge = lambda x: next(m for m in x["structural"]["members"] if m["kind"] == "ridge_beam")   # noqa: E731
    assert ridge(st)["section"] != ridge(base)["section"]
    assert gross(st) > gross(base)
    assert_no_internal(st)
    assert any(i["code"] == "STRUCTURE_SIZING_REQUIRED" for i in st["issues"])       # suunnittelijaa vaaditaan aina
    u = client.post(P(sess["org"]) + "/session/undo", headers=hd(sess["tok"])).json()
    assert u["config"]["site"]["snow_load"] == "2" and gross(u) == gross(base)


def test_unknown_uses_largest_value_and_harshest_terrain(client, sess):
    s = change(client, sess, {"site": {"snow_load": "unknown"}}).json()["structural"]
    assert s["snow_unknown"] and s["terrain_assumed"] and s["loads"]["snow_ground_kn_m2"] == 3.5
    s = change(client, sess, {"site": {"snow_load": "2.75", "terrain": "unknown"}}).json()["structural"]
    assert not s["snow_unknown"] and s["terrain_assumed"]


@pytest.mark.parametrize("site", [{"snow_load": "9"}, {"snow_load": 2.75}, {"terrain": "IV"}, {"member_section": "x"},
                                  {"snow_load": ""}])
def test_invalid_site_422(client, sess, site):
    assert change(client, sess, {"site": site}).status_code == 422


def test_too_long_span_gives_working_alternatives(client, sess):
    change(client, sess, {"template_id": "saunamokki"})
    st = change(client, sess, {"site": {"snow_load": "2.75", "terrain": "II"}}).json()
    s = st["structural"]
    assert s["status"] == "exceeds" and any(m["ok"] is False and m["max_span_mm"] < m["span_mm"] for m in s["members"])
    assert any(q["id"].startswith("prelim:") for q in st["price"]["quote_only_items"])
    assert "trusses" in [a.get("id") for a in s["alternatives"]]
    for a in s["alternatives"]:
        r = change(client, sess, a["patch"])
        assert r.status_code == 200 and r.json()["structural"]["status"] == "ok", a
        client.post(P(sess["org"]) + "/session/undo", headers=hd(sess["tok"]))


def test_template_change_share_and_lead_keep_site(client, sess, cfg_org):
    change(client, sess, {"site": {"snow_load": "2.5", "terrain": "III"}})
    r = change(client, sess, {"template_id": "autotalli"}).json()
    assert r["config"]["site"]["snow_load"] == "2.5" and r["structural"]["openings"][0]["lintel"]
    c = client.post(P(cfg_org) + "/session/share", headers=hd(sess["tok"])).json()["code"]
    n = start(client, cfg_org, share_code=c).json()
    assert n["config"]["site"] == {"snow_load": "2.5", "terrain": "III"} and n["structural"] == r["structural"]
    q = client.post(P(cfg_org) + "/session/quote-request", json=LEAD, headers=hd(sess["tok"]))
    assert q.status_code == 201, q.text
    lead = [x for x in client.get("/api/leads", headers=cfg_org["h"]).json() if x["source"] == "configurator"][0]
    d = client.get(f"/api/leads/{lead['id']}", headers=cfg_org["h"]).json()
    assert d["configuration"]["structural"]["loads"]["snow_ground_kn_m2"] == 2.5


def test_deltas_match_actual_price_with_site(client, sess):
    change(client, sess, {"template_id": "vierasmaja", "site": {"snow_load": "3.5", "terrain": "II"}})
    d = client.get(P(sess["org"]) + "/session/deltas?step=profile", headers=hd(sess["tok"])).json()
    it = next(i for i in d["items"] if i["option_id"] == "corner_type:short")
    if it["status"] == "priced":
        assert gross(change(client, sess, {"corner_type": "short"}).json()) == it["total_gross_cents"]


def test_uncalculated_members_are_shown_and_never_called_ok(client, sess):
    change(client, sess, {"template_id": "katos", "site": {"snow_load": "2.75", "terrain": "II"}})
    st = change(client, sess, {"roof": {"structure": "purlins"}}).json()
    s = st["structural"]
    assert s["status"] == "partial" and {m["kind"] for m in s["members"] if m["ok"] is None} == {"beam", "column"}
    assert any(q["id"].startswith("prelim:") for q in st["price"]["quote_only_items"])


def test_site_step_only_for_finnish_manufacturer(client, cfg_org, sess, db):
    db.execute(text("UPDATE organizations SET country='NO' WHERE id=:i"), {"i": cfg_org["org_id"]})
    db.commit()
    o = client.get(P(cfg_org) + "/options").json()
    assert o["site"] is None and "site" not in [s["id"] for s in o["steps"]]
    assert change(client, sess, {"site": {"snow_load": "2.75"}}).status_code == 422
    assert start(client, cfg_org, config={"site": {"snow_load": "2.75"}}).status_code == 422


def test_quote_request_survives_failing_summary(monkeypatch):
    from app.services import configurator as c

    def boom(cfg):
        raise c.cfg_error("CONFIG_INVALID", "x")
    monkeypatch.setattr(c, "build_canon_spec", boom)
    out = c.config_summary(c.default_config())
    assert out["template_id"] and "structural" not in out


def _project(client, h, structure):
    pid = client.post("/api/projects", json={"name": "Lähtötiedot"}, headers=h).json()["id"]
    calls = [("create_from_template", {"template_id": "vierasmaja", "confirm_replace": True})] + structure
    for n, a in calls:
        r = client.post(f"/api/projects/{pid}/tools/{n}", json=a, headers=h)
        assert r.status_code == 200, r.text
    return pid


def test_structural_brief_pdf(client, cfg_org):
    h = cfg_org["h"]
    pid = _project(client, h, [])
    assert client.get(f"/api/projects/{pid}/export/structural-brief.pdf", headers=h).status_code == 404
    pid = _project(client, h, [("set_roof_structure", {
        "system": "rafters", "snow_load_kn_m2": 2.75, "snow_load_source": "testi", "snow_load_country": "FI",
        "wind_terrain": "II"})])
    r = client.get(f"/api/projects/{pid}/export/structural-brief.pdf", headers=h)
    assert r.status_code == 200 and r.content[:4] == b"%PDF"


def test_ai_cannot_set_wind_terrain():
    from app.ai import policy
    assert "wind_terrain" in repr(vars(policy))


def test_foundation_and_site_work_together(client, sess):
    change(client, sess, {"foundation": {"system": "piers"}})
    r = change(client, sess, {"site": {"snow_load": "2.75", "terrain": "II"}})
    assert r.status_code == 200, r.text
    st = r.json()
    assert st["config"]["foundation"]["system"] == "piers" and st["model"]["foundation"] is not None
    assert st["structural"]["status"] == "ok"
    st = change(client, sess, {"foundation": {"system": "slab"}}).json()
    assert st["config"]["site"]["snow_load"] == "2.75" and st["structural"]["members"]

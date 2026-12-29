"""Konfiguraattorin perustusvalinta (set_foundation): malli, hinta, deltat, jako ja validointi."""
from __future__ import annotations

from test_configurator import (ORIGIN, P, assert_no_internal, cfg_org, change, hd, sess, start)  # noqa: F401

SYSTEMS = ["slab", "strip", "crawl_space", "piers", "screw_piles"]


def _group(state):
    return next((g for g in state["price"]["groups"] if g["id"] == "foundation"), None)


def test_options_and_default(client, cfg_org, sess):
    o = client.get(P(cfg_org) + "/options").json()
    assert [i["id"] for i in o["foundation"]["items"]] == SYSTEMS and "foundation" in o["delta_steps"]
    assert "foundation" in [s["id"] for s in o["steps"]]
    assert sess["state"]["config"]["foundation"] == {"system": None, "height_mm": None}
    assert _group(sess["state"]) is None and "foundation" not in sess["state"]["model"]


def test_selection_adds_priced_group_and_matches_delta(client, sess):
    base = sess["state"]["price"]["totals"]["gross_cents"]
    d = client.get(P(sess["org"]) + "/session/deltas?step=foundation", headers=hd(sess["tok"])).json()
    assert_no_internal(d)
    items = {i["option_id"]: i for i in d["items"]}
    assert set(items) == {"foundation:none", *(f"foundation:{x}" for x in SYSTEMS)}
    for x in SYSTEMS:
        r = change(client, sess, {"foundation": {"system": x}})
        assert r.status_code == 200, r.text
        s = r.json()
        assert_no_internal({k: v for k, v in s.items() if k == "price"})
        assert s["model"]["foundation"]["system"] == x and s["price"]["is_example"]
        assert _group(s)["price_status"] == "priced" and _group(s)["gross_cents"] > 0
        assert s["price"]["totals"]["gross_cents"] == items[f"foundation:{x}"]["total_gross_cents"] > base
    s = change(client, sess, {"foundation": {"system": None}}).json()
    assert s["price"]["totals"]["gross_cents"] == base and _group(s) is None


def test_height_and_invalid(client, sess):
    a = change(client, sess, {"foundation": {"system": "strip"}}).json()
    b = change(client, sess, {"foundation": {"height_mm": 900}}).json()
    assert b["model"]["foundation"]["height_mm"] == 900 and _group(b)["gross_cents"] > _group(a)["gross_cents"]
    c = change(client, sess, {"foundation": {"system": "piers"}}).json()
    assert c["config"]["foundation"]["height_mm"] is None
    for bad in ({"system": "raft"}, {"height_mm": 50}, {"height_mm": 5000}, {"x": 1}, None):
        assert change(client, sess, {"foundation": bad}).status_code == 422, bad
    change(client, sess, {"foundation": {"system": None}})
    assert change(client, sess, {"foundation": {"height_mm": 300}}).status_code == 422


def test_kept_in_template_change_share_and_undo(client, sess, cfg_org):
    change(client, sess, {"foundation": {"system": "piers", "height_mm": 700}})
    r = change(client, sess, {"template_id": "autotalli"}).json()
    assert r["spec"]["foundation"]["system"] == "piers"
    c = client.post(P(cfg_org) + "/session/share", headers=hd(sess["tok"])).json()["code"]
    n = start(client, cfg_org, share_code=c).json()
    assert n["config"]["foundation"] == {"system": "piers", "height_mm": 700.0}
    for _ in range(2):
        u = client.post(P(sess["org"]) + "/session/undo", headers=hd(sess["tok"])).json()
    assert u["config"]["foundation"]["system"] is None

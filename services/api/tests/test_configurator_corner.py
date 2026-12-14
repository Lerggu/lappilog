"""Konfiguraattorin nurkkatyypin valinta (D-007, set_corner_type): sovellus malliin, validointi, deltat, jako ja tarjouspyyntö."""
from __future__ import annotations

import pytest

from test_configurator import (ORIGIN, P, assert_no_internal, cfg_org, change, code, hd, sess, start, LEAD)  # noqa: F401

TYPES = ["cross", "short", "miter", "dovetail", "city"]


def test_options_list_corner_types(client, cfg_org):
    o = client.get(P(cfg_org) + "/options").json()
    assert o["corner_types"]["default"] == "cross" and [c["id"] for c in o["corner_types"]["items"]] == TYPES
    assert all(t["has_log_corners"] for t in o["templates"])


def test_default_and_change_applies_to_model(client, sess):
    assert sess["state"]["config"]["corner_type"] == "cross" and sess["state"]["spec"]["corner_type"] == "cross"
    for ct in ("miter", "dovetail", "city", "short", "cross"):
        r = change(client, sess, {"corner_type": ct})
        assert r.status_code == 200, r.text
        assert r.json()["config"]["corner_type"] == ct and r.json()["spec"]["corner_type"] == ct
    r = change(client, sess, {"corner_type": "miter"}).json()
    assert r["can_undo"]
    u = client.post(P(sess["org"]) + "/session/undo", headers=hd(sess["tok"])).json()
    assert u["config"]["corner_type"] == "cross" and u["spec"]["corner_type"] == "cross"


def test_invalid_corner_type_422(client, sess):
    for bad in ("round", "", None, 3):
        assert change(client, sess, {"corner_type": bad}).status_code == 422, bad


def test_corner_deltas_match_actual_price(client, sess):
    d = client.get(P(sess["org"]) + "/session/deltas?step=profile", headers=hd(sess["tok"])).json()
    items = {i["option_id"]: i for i in d["items"] if i["option_id"].startswith("corner_type:")}
    assert set(items) == {f"corner_type:{c}" for c in TYPES}
    assert items["corner_type:cross"]["delta_gross_cents"] == 0
    assert_no_internal(d)
    for ct in ("short", "miter", "dovetail", "city"):
        it = items[f"corner_type:{ct}"]
        assert it["status"] in ("priced", "quote")
        if it["status"] == "priced":
            after = change(client, sess, {"corner_type": ct}).json()
            assert after["price"]["totals"]["gross_cents"] == it["total_gross_cents"]
            change(client, sess, {"corner_type": "cross"})


def test_template_change_keeps_corner_type(client, sess):
    change(client, sess, {"corner_type": "dovetail"})
    r = change(client, sess, {"template_id": "autotalli"}).json()
    assert r["config"]["corner_type"] == "dovetail" and r["spec"]["corner_type"] == "dovetail"


def test_share_and_quote_request_keep_corner_type(client, sess, cfg_org):
    change(client, sess, {"corner_type": "city"})
    c = client.post(P(cfg_org) + "/session/share", headers=hd(sess["tok"])).json()["code"]
    g = client.get(P(cfg_org) + f"/shares/{c}", headers={"Origin": ORIGIN}).json()
    assert g["config"]["corner_type"] == "city"
    n = start(client, cfg_org, share_code=c).json()
    assert n["config"]["corner_type"] == "city" and n["spec"]["corner_type"] == "city"
    r = client.post(P(cfg_org) + "/session/quote-request", json=LEAD, headers=hd(sess["tok"]))
    assert r.status_code == 201, r.text
    l = [x for x in client.get("/api/leads", headers=cfg_org["h"]).json() if x["source"] == "configurator"][0]
    d = client.get(f"/api/leads/{l['id']}", headers=cfg_org["h"]).json()
    assert d["configuration"]["config"]["corner_type"] == "city"


def test_start_with_config_and_old_config_without_corner(client, cfg_org):
    r = start(client, cfg_org, config={"template_id": "saunamokki", "corner_type": "short"})
    assert r.status_code == 201 and r.json()["spec"]["corner_type"] == "short"
    r = start(client, cfg_org, config={"template_id": "saunamokki"})
    assert r.json()["config"]["corner_type"] == "cross"
    assert start(client, cfg_org, config={"template_id": "saunamokki", "corner_type": "x"}).status_code == 422

"""Konfiguraattori: vertailumalliston mukaiset pohjamallit, saunan lauteiden muoto ja tasot sekä ikkunoiden lisäys ja
poisto (docs/CONFIGURATOR.md §4). Validoidut työkalukutsut (set_sauna_bench, place_window, remove_opening), ovien ja
ulkoseinien suoja, hinta ja hintavaikutukset, ei sisäisiä kenttiä."""
from __future__ import annotations

from sqlalchemy import text

from test_configurator import ORIGIN, P, assert_no_internal, change, code, hd, start  # noqa: F401
from test_configurator import cfg_org, sess  # noqa: F401  (pytest-fixturet)

TPL = "saunamokki-kylpytupa"


def gross(j):
    return j["price"]["totals"]["gross_cents"]


def fixtures(j, kind):
    return [f for fl in j["spec"]["floors"] for f in fl.get("fixtures", []) if f["kind"] == kind]


def windows(j):
    return {o["id"]: o for fl in j["spec"]["floors"] for o in fl["openings"] if o["kind"] == "window"}


def doors(j):
    return {o["id"]: o for fl in j["spec"]["floors"] for o in fl["openings"] if o["kind"] == "door"}


def deltas(client, s, step):
    r = client.get(P(s["org"]) + f"/session/deltas?step={step}", headers=hd(s["tok"]))
    assert r.status_code == 200, r.text
    return {i["option_id"]: i for i in r.json()["items"]}


def test_options_new_templates_sauna_and_window_edit(client, cfg_org):  # noqa: F811
    o = client.get(P(cfg_org) + "/options", headers={"Origin": ORIGIN}).json()
    t = {x["id"]: x for x in o["templates"]}
    for tid in (TPL, "saunamokki-oma-sisaankaynti", "saunamokki-monitoimi", "pihasauna-kuisti", "pihasauna-pukuhuone",
                "aitta-makuuhuone"):
        assert "Tervas" in t[tid]["reference"] and t[tid]["price_from"]["gross_cents"] > 0
    assert t[TPL]["has_sauna"] and not t["aitta-makuuhuone"]["has_sauna"]
    assert [v["id"] for v in t[TPL]["variants"]] == ["M", "L", "XL", "XXL"]
    size = next(p for p in t[TPL]["params"] if p["name"] == "size")
    assert size["kind"] == "choice" and size["step_id"] == "size" and [c["id"] for c in size["choices"]] == ["M", "L", "XL", "XXL"]
    assert next(p for p in t[TPL]["params"] if p["name"] == "heater_type")["step_id"] == "sauna"
    assert [s["id"] for s in o["steps"]][:7] == ["template", "site", "size", "foundation", "layout", "sauna", "profile"]
    assert [x["id"] for x in o["sauna"]["bench_shapes"]] == ["straight", "l_shape", "u_shape", "stepped"]
    assert o["sauna"]["bench_tiers"] == [1, 2, 3] and o["window_edit"]["max_added"] == 6
    assert "sauna" in o["delta_steps"]
    assert_no_internal(o)


def test_size_variant_sets_dimensions(client, sess):  # noqa: F811
    j = change(client, sess, {"template_id": TPL}).json()
    assert j["config"]["params"]["size"] == "L" and j["config"]["params"]["width_mm"] == 6800
    m = change(client, sess, {"params": {"size": "M"}}).json()
    assert m["config"]["params"]["width_mm"] == 4300 and m["config"]["params"]["depth_mm"] == 2200
    assert [r["name"] for r in m["spec"]["floors"][0]["rooms"]] == ["Kylpytupa", "Löylyhuone"]
    assert gross(m) < gross(j)
    w = change(client, sess, {"params": {"size": "XL", "width_mm": 8500}}).json()     # annettu leveys voittaa
    assert w["config"]["params"]["width_mm"] == 8500 and w["config"]["params"]["depth_mm"] == 2400


def test_bench_shape_and_tiers_through_tool(client, sess, db):  # noqa: F811
    base = change(client, sess, {"template_id": TPL}).json()
    assert base["config"]["sauna"] == {"bench_shape": None, "bench_tiers": None}
    j = change(client, sess, {"sauna": {"bench_shape": "l_shape"}}).json()
    b = fixtures(j, "sauna_bench")[0]
    assert b["params"]["shape"] == "l_shape" and b["product_ref"] == "generic-l_shape"
    mb = next(f for f in j["model"]["fixtures"] if f["kind"] == "sauna_bench")
    assert mb["params_used"]["shape"] == "l_shape" and len(mb["footprint"]) == 6
    assert not [i for i in j["issues"] if i["code"].startswith("BENCH_") and i["severity"] != "info"]
    # laudetuotteella ei ole hintaa → tarjouksella (ei nollaa)
    assert any(q["id"] == "generic-l_shape" for q in j["price"]["quote_only_items"])
    t1 = change(client, sess, {"sauna": {"bench_shape": "straight", "bench_tiers": 1}}).json()
    assert fixtures(t1, "sauna_bench")[0]["params"]["tiers"] == 1
    # ei mahdu → CONFIG_INVALID, tila ei muutu
    r = change(client, sess, {"sauna": {"bench_shape": "l_shape", "bench_tiers": 3}})
    assert r.status_code == 422 and code(r) == "CONFIG_INVALID" and "suojaetäisyy" in r.json()["detail"]["message"]
    assert client.get(P(sess["org"]) + "/session", headers=hd(sess["tok"])).json()["config"]["sauna"]["bench_tiers"] == 1
    for bad, c in (({"sauna": {"bench_shape": "kolmio"}}, "VALIDATION_ERROR"),
                   ({"sauna": {"bench_tiers": 4}}, "VALIDATION_ERROR"),
                   ({"sauna": {"bench_shape": "l_shape", "wing_length_mm": 5000}}, "VALIDATION_ERROR")):
        r = change(client, sess, bad)
        assert r.status_code == 422 and code(r) == c, (bad, r.text)
    pid = db.scalar(text("select project_id from embed_sessions where token_hash = encode(sha256(convert_to(:t,'UTF8')),'hex')"),
                    {"t": sess["tok"]})
    calls = [c for (a,) in db.execute(text("select args from tool_events where project_id=:p and tool='configurator_apply'"),
                                       {"p": pid}).all() for c in a["tool_calls"]]
    sb = [c for c in calls if c["tool"] == "set_sauna_bench"]
    assert sb and all(set(c["args"]) <= {"room_id", "shape", "tiers"} for c in sb)
    # aitassa ei saunaa
    change(client, sess, {"sauna": {"bench_shape": None, "bench_tiers": None}})
    a = change(client, sess, {"template_id": "aitta-makuuhuone"}).json()
    assert a["config"]["sauna"] == {"bench_shape": None, "bench_tiers": None}
    r = change(client, sess, {"sauna": {"bench_shape": "l_shape"}})
    assert r.status_code == 422 and code(r) == "CONFIG_OPTION_UNAVAILABLE"


def test_add_and_remove_windows_price_and_deltas(client, sess):  # noqa: F811
    base = change(client, sess, {"template_id": TPL}).json()
    w0 = windows(base)
    assert "O9" in w0                                   # laudeikkuna pohjamallissa
    dl = deltas(client, sess, "windows_doors")
    assert dl["window_add:W3"]["status"] == "priced" and dl["window_add:W3"]["delta_gross_cents"] > 0
    assert dl["window_remove:O2"]["status"] == "priced" and dl["window_remove:O2"]["delta_gross_cents"] < 0
    assert not any(k.startswith("window_remove:D") for k in dl)      # ovia ei tarjota poistettavaksi
    added = change(client, sess, {"windows": {"added": [{"wall_id": "W3"}]}}).json()
    assert "OX1" in windows(added) and windows(added)["OX1"]["wall_id"] == "W3"
    assert gross(added) - gross(base) == dl["window_add:W3"]["delta_gross_cents"]
    assert not [i for i in added["issues"] if i["severity"] == "error"]
    assert added["config"]["windows"]["added"] == [{"wall_id": "W3", "bench_window": False, "product_ref": None}]
    rem = change(client, sess, {"windows": {"removed": ["O2"]}}).json()
    assert "O2" not in windows(rem) and "OX1" in windows(rem) and gross(rem) < gross(added)
    assert set(doors(rem)) == set(doors(base))
    # lisätyn ikkunan poisto = poisto added-listasta
    dl2 = deltas(client, sess, "windows_doors")
    assert dl2["window_remove:OX1"]["status"] == "priced"
    back = change(client, sess, {"windows": {"added": []}}).json()
    assert "OX1" not in windows(back)
    # undo palauttaa lisätyn ikkunan
    u = client.post(P(sess["org"]) + "/session/undo", headers=hd(sess["tok"])).json()
    assert "OX1" in windows(u)
    # laudeikkuna saunan seinälle (itäseinä W2 on jo O9:n käytössä → pohjoisseinälle W3 saunan kohdalle)
    bw = change(client, sess, {"windows": {"added": [{"wall_id": "W3", "bench_window": True}]}}).json()
    o = windows(bw)["OX1"]
    assert o["height_mm"] == 400 and o["sill_mm"] > 1000
    assert_no_internal(bw)


def test_window_edit_guards_doors_and_walls(client, sess):  # noqa: F811
    change(client, sess, {"template_id": TPL})
    for body, c in (
        ({"windows": {"removed": ["D1"]}}, "CONFIG_INVALID"),                 # ovea ei voi poistaa
        ({"windows": {"removed": ["O77"]}}, "CONFIG_INVALID"),                # tuntematon
        ({"windows": {"added": [{"wall_id": "W5"}]}}, "CONFIG_INVALID"),      # väliseinä
        ({"windows": {"added": [{"wall_id": "W99"}]}}, "CONFIG_INVALID"),     # tuntematon seinä
        ({"windows": {"added": [{"wall_id": "W1", "allow_exterior": True}]}}, "VALIDATION_ERROR"),
        ({"windows": {"added": [{"wall_id": "W1", "offset_mm": 100}]}}, "VALIDATION_ERROR"),   # ei vapaata sijaintia
        ({"windows": {"added": [{"wall_id": "W3", "product_ref": "ei-ole"}]}}, "CONFIG_OPTION_UNAVAILABLE"),
        ({"windows": {"added": [{"wall_id": "W3"}] * 7}}, "VALIDATION_ERROR"),
        ({"windows": {"removed": ["W1"]}}, "CONFIG_INVALID"),                 # seinää ei voi poistaa
        ({"windows": {"removed": ["drop table"]}}, "VALIDATION_ERROR"),
        ({"remove_wall": {"wall_id": "W1"}}, "VALIDATION_ERROR"),
        ({"windows": {"removed": ["O2"], "confirm_locked": True}}, "VALIDATION_ERROR"),
    ):
        r = change(client, sess, body)
        assert r.status_code == 422 and code(r) == c, (body, r.status_code, r.text[:300])
    st = client.get(P(sess["org"]) + "/session", headers=hd(sess["tok"])).json()
    assert st["config"]["windows"]["removed"] == [] and len(doors(st)) >= 2
    # moottorin puolustava tarkistus: remove_opening vain ikkunoille
    from app.services import configurator as csvc
    from logengine.ops import ToolError
    spec, _ = csvc.build_canon_spec(st["config"])
    try:
        csvc._run(spec, [], "remove_opening", {"opening_id": "D1"})
        raise AssertionError("ovi poistui")
    except ToolError as e:
        assert e.code == "FORBIDDEN"
    for name, args in (("remove_wall", {"wall_id": "W1", "allow_exterior": True}),
                       ("place_window", {"wall_id": "W3", "sill_mm": 0}),
                       ("set_sauna_bench", {"room_id": "R3", "wing_length_mm": 900})):
        try:
            csvc._run(spec, [], name, args)
            raise AssertionError(name)
        except ToolError as e:
            assert e.code == "FORBIDDEN"


def test_template_switch_resets_window_edits_and_share_roundtrip(client, sess):  # noqa: F811
    change(client, sess, {"template_id": TPL})
    j = change(client, sess, {"windows": {"added": [{"wall_id": "W3"}], "removed": ["O2"]},
                              "sauna": {"bench_shape": "l_shape"}}).json()
    r = client.post(P(sess["org"]) + "/session/share", headers=hd(sess["tok"]))
    assert r.status_code == 201
    st = start(client, sess["org"], share_code=r.json()["code"]).json()
    assert st["config"]["windows"] == j["config"]["windows"] and st["config"]["sauna"] == j["config"]["sauna"]
    assert gross(st) == gross(j)
    rsw = change(client, sess, {"template_id": "saunamokki-monitoimi"})
    assert rsw.status_code == 200, rsw.text
    sw = rsw.json()
    assert sw["config"]["windows"]["added"] == [] and sw["config"]["windows"]["removed"] == []
    assert sw["config"]["sauna"]["bench_shape"] == "l_shape"           # saunallinen malli säilyttää laudevalinnan
    assert fixtures(sw, "sauna_bench")[0]["params"]["shape"] == "l_shape"


def test_sauna_deltas_and_determinism(client, sess):  # noqa: F811
    change(client, sess, {"template_id": TPL})
    d = deltas(client, sess, "sauna")
    assert {"bench_shape:straight", "bench_shape:l_shape", "bench_shape:u_shape", "bench_shape:stepped",
            "bench_tiers:1", "bench_tiers:2", "bench_tiers:3", "heater_type:wood"} <= set(d)
    assert d["bench_shape:l_shape"]["status"] == "quote"        # laudetuotteella ei hintaa (ei keksitä)
    assert d["bench_tiers:3"]["status"] in ("priced", "unavailable", "quote")
    assert d["heater_type:wood"]["delta_gross_cents"] == 0
    a = change(client, sess, {"sauna": {"bench_shape": "u_shape"}, "windows": {"added": [{"wall_id": "W3"}]}}).json()
    r2 = start(client, sess["org"], config=a["config"])
    assert r2.status_code == 201, r2.text
    s2 = r2.json()
    assert s2["config_hash"] == a["config_hash"] and gross(s2) == gross(a)
    assert s2["spec"]["floors"][0]["fixtures"] == a["spec"]["floors"][0]["fixtures"]
    assert_no_internal(d)

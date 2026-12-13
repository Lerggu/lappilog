"""Komponenttityökalut (schema 1.2): set_opening_product, set_opening_trim, add/update/remove_fixture,
list_components; lukitukset ja LIMITS. Testikirjasto: tests/fixtures/components/ (TESTIDATA)."""
from __future__ import annotations

from pathlib import Path

import pytest

from logengine import fixtures as fx
from logengine.generate import generate_model
from logengine.library import load_library
from logengine.model import DesignStatus, Fixture, Point2, Room
from logengine.ops import LIMITS, TOOLS, ToolError, apply_tool, run_list_components, validate_args

FIX = Path(__file__).parent / "fixtures" / "components"
LIB = load_library(components_dir=FIX)


def spec():
    s = fx.test_building()
    s.floors[0].rooms = [Room(id="R1", name="Sauna", function="sauna",
                              polygon=[Point2(x=202, y=202), Point2(x=2702, y=202), Point2(x=2702, y=2702),
                                       Point2(x=202, y=2702)])]
    return s


def run(s, name, args, **kw):
    return apply_tool(s, name, args, library=LIB, **kw)


def err(s, name, args, code="VALIDATION_ERROR", **kw):
    with pytest.raises(ToolError) as e:
        run(s, name, args, **kw)
    assert e.value.code == code, e.value.message
    return e.value


def opening(s, oid):
    return next(o for f in s.floors for o in f.openings if o.id == oid)


def test_tools_registered_with_schemas():
    for n in ("set_opening_product", "set_opening_trim", "add_fixture", "update_fixture", "remove_fixture"):
        assert TOOLS[n].kind == "mutate" and TOOLS[n].input_schema["additionalProperties"] is False
    assert TOOLS["list_components"].kind == "compute"
    sch = TOOLS["add_fixture"].input_schema
    assert sch["required"] == ["kind", "x_mm", "y_mm"]
    assert sch["properties"]["rotation_deg"]["enum"] == [0, 90, 180, 270]
    assert "fixture" in TOOLS["set_lock"].input_schema["properties"]["target"]["enum"]


def test_set_opening_product_and_resize():
    s = spec()
    out = run(s, "set_opening_product", {"opening_id": "O1", "product_ref": "TEST-WIN-1200"})
    assert opening(out.spec, "O1").product_ref == "TEST-WIN-1200"
    assert out.changed_paths == ["floors[F0].openings[O1].product_ref"]
    # resize: kiinteä koko
    s2 = run(s, "update_opening", {"opening_id": "O1", "width_mm": 1000}).spec
    out = run(s2, "set_opening_product", {"opening_id": "O1", "product_ref": "TEST-WIN-1200", "resize": True})
    o = opening(out.spec, "O1")
    assert (o.width_mm, o.height_mm) == (1200, 1200) and "1 000 × 1 200 → 1 200 × 1 200" in out.summary
    # resize: mittasarjaan rajaus (O4 1200 × 1200 → korkeus ≤ 1800 ok, leveys ok → ei muutosta)
    s3 = run(s, "update_opening", {"opening_id": "O1", "width_mm": 300}).spec
    o = opening(run(s3, "set_opening_product", {"opening_id": "O1", "product_ref": "TEST-WIN-RANGE",
                                                "resize": True}).spec, "O1")
    assert (o.width_mm, o.height_mm) == (400, 1200)
    # poisto
    out2 = run(out.spec, "set_opening_product", {"opening_id": "O1", "product_ref": None})
    assert opening(out2.spec, "O1").product_ref is None
    m = generate_model(out.spec, LIB)
    assert "OPENING_PRODUCT_SIZE_MISMATCH" not in [i.code for i in m.issues]


def test_set_opening_product_errors():
    s = spec()
    e = err(s, "set_opening_product", {"opening_id": "O1", "product_ref": "EI-OLE"})
    assert "list_components" in e.message
    err(s, "set_opening_product", {"opening_id": "O1", "product_ref": "TEST-DOOR-EXT"})   # ikkunaan ovi
    err(s, "set_opening_product", {"opening_id": "D1", "product_ref": "TEST-WIN-1200"})   # oveen ikkuna
    err(s, "set_opening_product", {"opening_id": "O1", "product_ref": None, "resize": True})
    err(s, "set_opening_product", {"opening_id": "O1"})                                    # product_ref pakollinen
    err(s, "set_opening_product", {"opening_id": "O9", "product_ref": "TEST-WIN-1200"}, code="NOT_FOUND")
    err(s, "set_opening_product", {"opening_id": "O1", "product_ref": "x\x00"})
    # resize, joka tekisi aukosta virheellisen (yli seinän yläpinnan) → hylätään (BUG-001-tarkistus)
    big = run(s, "update_opening", {"opening_id": "O2", "sill_mm": 1400, "height_mm": 900}).spec
    e = err(big, "set_opening_product", {"opening_id": "O2", "product_ref": "TEST-WIN-1200", "resize": True})
    assert "virheellisiä" in e.message


def test_update_opening_and_add_window_validate_product():
    s = spec()
    err(s, "update_opening", {"opening_id": "O1", "product_ref": "EI-OLE"})
    out = run(s, "add_window", {"wall_id": "W2", "offset_mm": 4500, "product_ref": "TEST-WIN-RANGE"})
    o = opening(out.spec, "O5")
    assert (o.width_mm, o.height_mm, o.product_ref) == (1200, 1200, "TEST-WIN-RANGE")   # oletuskoko
    out = run(s, "add_door", {"wall_id": "W3", "offset_mm": 3500, "product_ref": "TEST-DOOR-SAUNA"})
    o = opening(out.spec, "D2")
    assert (o.width_mm, o.height_mm) == (700, 1900)                                    # tuotteen koko
    out = run(s, "add_door", {"wall_id": "W3", "offset_mm": 3500, "product_ref": "TEST-DOOR-SAUNA",
                              "width_mm": 800})
    assert opening(out.spec, "D2").width_mm == 800
    err(s, "add_door", {"wall_id": "W3", "offset_mm": 3500, "product_ref": "TEST-WIN-1200"})


def test_set_opening_trim():
    s = spec()
    out = run(s, "set_opening_trim", {"opening_id": "O1", "exterior_ref": "TEST-TRIM-EXT",
                                      "interior_ref": "TEST-TRIM-INT"})
    o = opening(out.spec, "O1")
    assert (o.trim_exterior_ref, o.trim_interior_ref) == ("TEST-TRIM-EXT", "TEST-TRIM-INT")
    out2 = run(out.spec, "set_opening_trim", {"opening_id": "O1", "interior_ref": None})
    o = opening(out2.spec, "O1")
    assert (o.trim_exterior_ref, o.trim_interior_ref) == ("TEST-TRIM-EXT", None)
    err(s, "set_opening_trim", {"opening_id": "O1"})
    err(s, "set_opening_trim", {"opening_id": "O1", "exterior_ref": "TEST-WIN-1200"})
    err(s, "set_opening_trim", {"opening_id": "O1", "exterior_ref": "EI-OLE"})
    m = generate_model(out.spec, LIB)
    assert [d.opening_id for d in m.opening_details] == ["O1"] and len(m.opening_details[0].trims) == 2


def test_add_update_remove_fixture():
    s = spec()
    out = run(s, "add_fixture", {"kind": "sauna_heater", "product_ref": "TEST-HEAT-WOOD", "x_mm": 702,
                                 "y_mm": 800, "rotation_deg": 90})
    f = out.spec.floors[0].fixtures[0]
    assert (f.id, f.kind.value, f.rotation_deg, f.params) == ("FX1", "sauna_heater", 90, {})
    assert out.changed_paths == ["floors[F0].fixtures[FX1]"]
    out = run(out.spec, "add_fixture", {"kind": "chimney", "product_ref": "TEST-CHIM-STEEL", "x_mm": 702,
                                        "y_mm": 1300, "params": {"height_mm": 5200}})
    out = run(out.spec, "add_fixture", {"kind": "sauna_bench", "x_mm": 1600, "y_mm": 2200, "id": "LAUDE",
                                        "room_id": "R1", "params": {"length_mm": 1500, "tiers": 3}})
    fs = out.spec.floors[0].fixtures
    assert [x.id for x in fs] == ["FX1", "FX2", "LAUDE"]
    assert fs[2].params == {"length_mm": 1500.0, "tiers": 3.0} and fs[1].params == {"height_mm": 5200.0}
    m = generate_model(out.spec, LIB)
    assert [r.fixture_id for r in m.fixtures] == ["FX1", "FX2", "LAUDE"] and m.fixtures[1].height_mm == 5200
    # update: siirto, parametrien yhdistäminen ja poisto (null)
    up = run(out.spec, "update_fixture", {"fixture_id": "LAUDE", "x_mm": 1650.04,
                                          "params": {"tiers": None, "top_bench_height_mm": 1200}})
    lx = up.spec.floors[0].fixtures[2]
    assert lx.x_mm == 1650.0 and lx.params == {"length_mm": 1500.0, "top_bench_height_mm": 1200.0}
    assert sorted(up.changed_paths) == ["floors[F0].fixtures[LAUDE].params.tiers",
                                        "floors[F0].fixtures[LAUDE].params.top_bench_height_mm",
                                        "floors[F0].fixtures[LAUDE].x_mm"]
    up = run(up.spec, "update_fixture", {"fixture_id": "FX1", "product_ref": "TEST-HEAT-EL", "rotation_deg": 180})
    assert up.spec.floors[0].fixtures[0].product_ref == "TEST-HEAT-EL"
    rm = run(up.spec, "remove_fixture", {"fixture_id": "FX2"})
    assert [x.id for x in rm.spec.floors[0].fixtures] == ["FX1", "LAUDE"]


def test_fixture_tool_errors():
    s = spec()
    err(s, "add_fixture", {"kind": "sauna_heater", "x_mm": 1, "y_mm": 1})                    # tuote puuttuu
    err(s, "add_fixture", {"kind": "chimney", "product_ref": "TEST-HEAT-WOOD", "x_mm": 1, "y_mm": 1})
    err(s, "add_fixture", {"kind": "chimney", "product_ref": "EI-OLE", "x_mm": 1, "y_mm": 1})
    e = err(s, "add_fixture", {"kind": "chimney", "product_ref": "TEST-CHIM-STEEL", "x_mm": 1, "y_mm": 1,
                               "params": {"tiers": 2}})
    assert "sallitut: height_mm" in e.message
    err(s, "add_fixture", {"kind": "sauna_bench", "x_mm": 1, "y_mm": 1, "room_id": "R9"})
    err(s, "add_fixture", {"kind": "sauna_bench", "x_mm": 1, "y_mm": 1, "rotation_deg": 45})
    err(s, "add_fixture", {"kind": "sauna_bench", "x_mm": 1, "y_mm": 1, "params": {"tiers": 9}})
    err(s, "add_fixture", {"kind": "sauna_bench", "x_mm": float("nan"), "y_mm": 1})
    err(s, "add_fixture", {"kind": "sauna_bench", "x_mm": 1e9, "y_mm": 1})
    err(s, "add_fixture", {"kind": "kiuas", "x_mm": 1, "y_mm": 1})
    err(s, "add_fixture", {"kind": "sauna_bench", "x_mm": 1, "y_mm": 1, "id": "W1"})          # id varattu
    err(s, "add_fixture", {"kind": "sauna_bench", "x_mm": 1, "y_mm": 1, "extra": 1})
    out = run(s, "add_fixture", {"kind": "sauna_heater", "product_ref": "TEST-HEAT-WOOD", "x_mm": 702, "y_mm": 800})
    err(out.spec, "update_fixture", {"fixture_id": "FX1"})
    err(out.spec, "update_fixture", {"fixture_id": "FX1", "product_ref": None})               # kiuas vaatii tuotteen
    err(out.spec, "update_fixture", {"fixture_id": "FX1", "x_mm": None})
    err(out.spec, "update_fixture", {"fixture_id": "FX9", "x_mm": 1}, code="NOT_FOUND")
    err(out.spec, "remove_fixture", {"fixture_id": "FX9"}, code="NOT_FOUND")


def test_fixture_lock():
    s = spec()
    s = run(s, "add_fixture", {"kind": "sauna_bench", "x_mm": 1600, "y_mm": 2200}).spec
    s = run(s, "set_lock", {"target": "fixture", "id": "FX1"}).spec
    assert s.floors[0].fixtures[0].locked
    err(s, "update_fixture", {"fixture_id": "FX1", "x_mm": 1500}, code="LOCKED_FIELD")
    err(s, "remove_fixture", {"fixture_id": "FX1"}, code="LOCKED_FIELD")
    assert run(s, "update_fixture", {"fixture_id": "FX1", "x_mm": 1500}, confirm_locked=True).spec \
        .floors[0].fixtures[0].x_mm == 1500
    # locked_fields-polku
    s2 = run(spec(), "add_fixture", {"kind": "sauna_bench", "x_mm": 1600, "y_mm": 2200}).spec
    s2 = run(s2, "set_lock", {"target": "field", "path": "floors[F0].fixtures[FX1].params"}).spec
    err(s2, "update_fixture", {"fixture_id": "FX1", "params": {"tiers": 3}}, code="LOCKED_FIELD")
    run(s2, "update_fixture", {"fixture_id": "FX1", "x_mm": 1500})                            # muu kenttä vapaa
    # lukittu aukko: tuotteen vaihto on lukittu muutos
    s3 = run(spec(), "set_lock", {"target": "opening", "id": "O1"}).spec
    err(s3, "set_opening_product", {"opening_id": "O1", "product_ref": "TEST-WIN-1200"}, code="LOCKED_FIELD")
    err(s3, "set_opening_trim", {"opening_id": "O1", "exterior_ref": "TEST-TRIM-EXT"}, code="LOCKED_FIELD")


def test_fixture_limit():
    s = spec()
    s.floors[0].fixtures = [Fixture(id=f"B{i}", kind="sauna_bench", x_mm=1000, y_mm=1000)
                            for i in range(int(LIMITS["fixtures"]))]
    e = err(s, "add_fixture", {"kind": "sauna_bench", "x_mm": 1, "y_mm": 1})
    assert "enintään 50 kalusteita" in e.message
    run(s, "remove_fixture", {"fixture_id": "B0"})                                          # pienentäminen sallittu


def test_status_reset_on_fixture_change():
    s = spec()
    s.status = DesignStatus.customer_approved
    out = run(s, "add_fixture", {"kind": "sauna_bench", "x_mm": 1600, "y_mm": 2200})
    assert out.spec.status.value == "draft" and "status" in out.changed_paths


def test_list_components_tool():
    r = run_list_components({"category": "sauna_heaters", "room_volume_m3": 20}, LIB)
    assert [x["id"] for x in r["items"]] == ["TEST-HEAT-WOOD"]
    r = run_list_components({"category": "windows", "limit": 1}, LIB)
    assert r["total"] == 2 and len(r["items"]) == 1 and r["truncated"]
    with pytest.raises(ToolError) as e:
        run_list_components({"category": "kiukaat"}, LIB)
    assert e.value.code == "VALIDATION_ERROR"
    with pytest.raises(ToolError):
        run_list_components({"category": "windows", "limit": 0}, LIB)
    with pytest.raises(ToolError):
        run_list_components({"category": "windows", "type": "a\x00"}, LIB)
    validate_args("list_components", {"category": "trims", "use": "exterior"})
    with pytest.raises(ToolError) as e:
        apply_tool(spec(), "list_components", {"category": "trims"}, library=LIB)
    assert e.value.code == "VALIDATION_ERROR"
    # tyhjä kirjasto (manufacturers/components puuttuu tai ei tuotteita) → tyhjä tulos
    empty = load_library(components_dir=FIX / "ei-ole")
    assert run_list_components({"category": "chimneys"}, empty)["items"] == []
    with pytest.raises(ToolError):
        apply_tool(spec(), "add_fixture", {"kind": "chimney", "product_ref": "TEST-CHIM-STEEL", "x_mm": 1,
                                           "y_mm": 1}, library=empty)

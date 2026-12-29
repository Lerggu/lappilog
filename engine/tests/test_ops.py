"""T-005: validoidut työkalut (logengine.ops)."""
import json

import pytest

from logengine import fixtures as fx
from logengine.generate import generate_model
from logengine.library import load_library
from logengine.model import DesignStatus, Severity
from logengine import ops
from logengine.ops import TOOLS, ToolError, apply_tool, blocked_error, changed_paths, validate_args

LIB = load_library("vaara")
EXT, INT = fx.EXT, fx.INT


def spec():
    return fx.test_building()


def run(s, name, args, **kw):
    return apply_tool(s, name, args, library=LIB, **kw)


def errors(s):
    return [i for i in generate_model(s, LIB).issues if i.severity == Severity.error]


def wall(s, wid):
    return next(w for f in s.floors for w in f.walls if w.id == wid)


def opening(s, oid):
    return next(o for f in s.floors for o in f.openings if o.id == oid)


# ------------------------------------------------------------------ rekisteri

def test_registry_kinds_and_schemas():
    expected_mutate = {"create_building", "update_building_dimensions", "create_room", "update_room", "add_wall",
                       "update_wall", "set_log_profile", "add_window", "add_door", "move_opening", "update_opening",
                       "remove_opening", "set_roof_type", "set_roof_pitch", "add_terrace", "set_corner_type",
                       "set_lock",
                       # vaihe 2
                       "add_interior_wall", "remove_wall", "set_roof_overhang", "update_terrace", "remove_terrace",
                       # schema 1.2: komponentit
                       "set_opening_product", "set_opening_trim", "add_fixture", "update_fixture", "remove_fixture",
                       # schema 1.3: pintakäsittely, kate ja pohjamallit
                       "set_wall_finish", "set_roof_material", "create_from_template",
                       # schema 1.4: kantavat rakenteet
                       "set_roof_structure", "add_column", "add_beam", "update_structural_member",
                       "remove_structural_member",
                       # schema 1.5: tontti ja sijoittelu
                       "set_site_boundary", "set_north", "set_building_area", "set_site_rules", "set_terrain",
                       "place_building", "add_site_building", "update_site_building", "remove_site_building",
                       # saunan muokkaus (2026-12-13)
                       "set_sauna_bench", "place_window",
                       # schema 1.6: parvi, polviseinä, terassikatos
                       "set_loft", "remove_loft", "set_knee_wall", "set_terrace_roof",
                       # perustusvaihtoehdot
                       "set_foundation"}
    expected_compute = {"regenerate_geometry", "generate_logs", "validate_design", "calculate_materials",
                        "optimize_raw_material", "calculate_costs", "generate_quotation", "generate_drawings",
                        "create_purchase_order_draft", "list_components", "list_templates"}
    assert {n for n, t in TOOLS.items() if t.kind == "mutate"} == expected_mutate
    assert {n for n, t in TOOLS.items() if t.kind == "compute"} == expected_compute
    assert {n for n, t in TOOLS.items() if t.kind == "blocked"} == {"generate_production_plan",
                                                                      "export_manufacturing_data"}
    for t in TOOLS.values():
        sch = t.input_schema
        assert sch["type"] == "object" and sch["additionalProperties"] is False
        assert "$defs" not in json.dumps(sch) and "$ref" not in json.dumps(sch)
        assert t.description
    # käyttöliittymän olettamat argumenttinimet
    assert set(TOOLS["move_opening"].input_schema["required"]) == {"opening_id", "offset_mm"}
    assert {"opening_id", "width_mm", "height_mm", "sill_mm", "offset_mm"} <= set(
        TOOLS["update_opening"].input_schema["properties"])
    assert set(TOOLS["set_log_profile"].input_schema["required"]) == {"wall_id", "profile_id"}
    assert TOOLS["set_roof_pitch"].input_schema["required"] == ["pitch_deg"]
    assert {"width_mm", "depth_mm", "target_wall_height_mm", "opening_policy"} == set(
        TOOLS["update_building_dimensions"].input_schema["properties"])
    assert TOOLS["update_building_dimensions"].input_schema["properties"]["opening_policy"]["enum"] == [
        "reject", "relocate", "remove"]


# ------------------------------------------------------------------ yleiset ominaisuudet

def test_input_not_mutated_and_deterministic():
    s = spec()
    before = s.model_dump_json()
    a = run(s, "move_opening", {"opening_id": "O1", "offset_mm": 700})
    b = run(s, "move_opening", {"opening_id": "O1", "offset_mm": 700})
    assert s.model_dump_json() == before
    assert a.spec.model_dump_json() == b.spec.model_dump_json()
    assert a.summary == b.summary and a.changed_paths == b.changed_paths
    assert a.spec is not s


def test_unknown_tool_and_validation_errors():
    s = spec()
    with pytest.raises(ToolError) as e:
        run(s, "make_it_pretty", {})
    assert e.value.code == "UNKNOWN_TOOL"
    for args in ({"opening_id": "O1"},                                # puuttuu offset
                 {"opening_id": "O1", "offset_mm": -5},               # negatiivinen
                 {"opening_id": "O1", "offset_mm": "abc"},            # tyyppi
                 {"opening_id": "O1", "offset_mm": 10, "bogus": 1}):  # extra=forbid
        with pytest.raises(ToolError) as e:
            run(s, "move_opening", args)
        assert e.value.code == "VALIDATION_ERROR", args
        assert "Virheelliset argumentit" in e.value.message
    with pytest.raises(ToolError) as e:
        run(s, "set_roof_pitch", {"pitch_deg": 75})
    assert e.value.code == "VALIDATION_ERROR"
    with pytest.raises(ToolError) as e:
        run(s, "update_building_dimensions", {})
    assert e.value.code == "VALIDATION_ERROR"
    with pytest.raises(ToolError) as e:
        apply_tool(s, "move_opening", ["O1"], library=LIB)  # type: ignore[arg-type]
    assert e.value.code == "VALIDATION_ERROR"


def test_compute_and_blocked_tools_not_applied():
    s = spec()
    with pytest.raises(ToolError) as e:
        run(s, "calculate_costs", {})
    assert e.value.code == "VALIDATION_ERROR"
    with pytest.raises(ToolError) as e:
        run(s, "export_manufacturing_data", {})
    assert e.value.code == "PRODUCTION_BLOCKED"
    assert blocked_error("generate_production_plan", False).code == "NOT_IN_MVP"
    assert validate_args("calculate_materials", {"kerf_mm": 4}).kerf_mm == 4
    with pytest.raises(ToolError):
        validate_args("calculate_materials", {"kerf_mm": 99})


def test_status_reset_invalidates_approval():
    s = spec().model_copy(update={"status": DesignStatus.customer_approved})
    out = run(s, "set_roof_pitch", {"pitch_deg": 25})
    assert out.spec.status == DesignStatus.draft
    assert "status" in out.changed_paths and "mitätöity" in out.summary
    assert s.status == DesignStatus.customer_approved


def test_no_change_keeps_status():
    s = spec().model_copy(update={"status": DesignStatus.preliminary})
    out = run(s, "set_roof_pitch", {"pitch_deg": 30})
    assert out.changed_paths == [] and out.spec.status == DesignStatus.preliminary


# ------------------------------------------------------------------ rakennus ja mitat

def test_create_building_matches_fixture_walls():
    out = run(spec(), "create_building", {"width_mm": 6000, "depth_mm": 8000})
    ref = fx.test_building()
    assert [w.model_dump() for w in out.spec.floors[0].walls] == [w.model_dump() for w in ref.floors[0].walls[:4]]
    assert out.spec.floors[0].openings == [] and out.spec.id == ref.id
    assert "48.0 m²" in out.summary
    assert errors(out.spec) == []


def test_create_building_options_and_unknown_profile():
    out = run(spec(), "create_building", {"width_mm": 5000, "depth_mm": 4000, "exterior_profile_id": EXT,
                                         "corner_type": "short", "roof_pitch_deg": 22, "ridge_axis": "x",
                                         "target_wall_height_mm": 2400, "name": "Sauna"})
    s = out.spec
    assert s.corner_type.value == "short" and s.roof.pitch_deg == 22 and s.roof.ridge_axis == "x"
    assert s.target_wall_height_mm == 2400 and s.name == "Sauna"
    with pytest.raises(ToolError) as e:
        run(spec(), "create_building", {"width_mm": 5000, "depth_mm": 4000, "exterior_profile_id": "nope"})
    assert e.value.code == "NOT_FOUND"
    with pytest.raises(ToolError) as e:
        run(spec(), "create_building", {"width_mm": 500, "depth_mm": 4000})
    assert e.value.code == "VALIDATION_ERROR"


def test_update_dimensions_rescales_and_clamps():
    s = spec()
    # Väliseinän W5 T-liitos siirtyy itäseinällä aukon O2 kohdalle → oletuksena hylätään (BUG-001)
    with pytest.raises(ToolError) as e:
        run(s, "update_building_dimensions", {"width_mm": 7000, "depth_mm": 6000})
    assert e.value.code == "VALIDATION_ERROR" and "O2" in e.value.message
    assert [d["opening_id"] for d in e.value.details] == ["O2"] and e.value.details[0]["code"] == "OPENING_AT_JOINT"
    out = run(s, "update_building_dimensions", {"width_mm": 7000, "depth_mm": 6000, "opening_policy": "relocate"})
    n = out.spec
    assert wall(n, "W1").end.x == 7000 - 101 and wall(n, "W3").start.y == 6000 - 101
    # väliseinä 4000 mm keskilinjoilla 101…7899 → skaalattu 101…5899 välille
    assert wall(n, "W5").start.y == pytest.approx(101 + (4000 - 101) * (5899 - 101) / (7899 - 101), abs=0.1)
    assert wall(n, "W5").end.x == 6899
    # O4 (länsiseinä, offset 4000 + 1200) mahtuu edelleen (seinä 5798 mm) → ei rajausta eikä siirtoa
    assert opening(n, "O4").offset_mm == 4000
    assert opening(n, "O2").offset_mm != 2000 and "O2 siirrettiin" in out.summary
    assert not ops.opening_errors(n, LIB)
    out2 = run(s, "update_building_dimensions", {"depth_mm": 5000, "opening_policy": "relocate"})
    # länsiseinä 4798 mm: O4 rajataan ensin 3598 mm:iin (seinän pää = nurkkaliitos) ja siirretään kelvolliseksi
    assert "rajattu" in out2.summary and "O4 siirrettiin" in out2.summary
    assert opening(out2.spec, "O4").offset_mm + 1200 <= 4798 and not ops.opening_errors(out2.spec, LIB)
    out_rm = run(s, "update_building_dimensions", {"depth_mm": 5000, "opening_policy": "remove"})
    assert {o.id for o in out_rm.spec.floors[0].openings} == {"D1", "O1", "O3"}
    assert "O2 poistettiin" in out_rm.summary and "O4 poistettiin" in out_rm.summary
    out3 = run(s, "update_building_dimensions", {"target_wall_height_mm": 2800})
    assert out3.spec.target_wall_height_mm == 2800 and out3.changed_paths == ["target_wall_height_mm"]


def test_update_dimensions_requires_rectangle():
    s = run(spec(), "add_wall", {"start": {"x": 101, "y": 100}, "end": {"x": 101, "y": 50}, "kind": "exterior"}).spec
    with pytest.raises(ToolError) as e:
        run(s, "update_building_dimensions", {"width_mm": 7000})
    assert e.value.code == "VALIDATION_ERROR" and "suorakulmai" in e.value.message


def test_set_log_profile_all_exterior_keeps_outer_dims():
    out = run(spec(), "set_log_profile", {"wall_id": "all_exterior", "profile_id": "vaara-stabil-270x260"})
    n = out.spec
    assert all(w.profile_id == "vaara-stabil-270x260" for w in n.floors[0].walls[:4])
    assert wall(n, "W5").profile_id == INT
    assert wall(n, "W1").start.x == 135 and wall(n, "W2").start.x == 6000 - 135
    assert errors(n) == []


def test_set_log_profile_single_and_errors():
    out = run(spec(), "set_log_profile", {"wall_id": "W5", "profile_id": "vaara-stabil-134x210"})
    assert wall(out.spec, "W5").profile_id == "vaara-stabil-134x210"
    assert out.changed_paths == ["floors[F0].walls[W5].profile_id"]
    for args, code in (({"wall_id": "W9", "profile_id": EXT}, "NOT_FOUND"),
                       ({"wall_id": "W1", "profile_id": "x"}, "NOT_FOUND"),
                       ({"wall_id": "W1"}, "VALIDATION_ERROR")):
        with pytest.raises(ToolError) as e:
            run(spec(), "set_log_profile", args)
        assert e.value.code == code


# ------------------------------------------------------------------ huoneet, seinät

def test_rooms():
    out = run(spec(), "create_room", {"name": "Sauna", "function": "sauna",
                                     "polygon": [{"x": 202, "y": 202}, {"x": 3000, "y": 202}, {"x": 3000, "y": 3945}]})
    r = out.spec.floors[0].rooms[0]
    assert r.id == "R1" and r.function == "sauna"
    out2 = run(out.spec, "update_room", {"room_id": "R1", "name": "Löyly"})
    assert out2.spec.floors[0].rooms[0].name == "Löyly"
    with pytest.raises(ToolError) as e:
        run(out.spec, "update_room", {"room_id": "R9", "name": "x"})
    assert e.value.code == "NOT_FOUND"
    with pytest.raises(ToolError) as e:
        run(spec(), "create_room", {"name": "x", "polygon": [{"x": 0, "y": 0}]})
    assert e.value.code == "VALIDATION_ERROR"


def test_add_and_update_wall():
    out = run(spec(), "add_wall", {"start": {"x": 4500, "y": 101}, "end": {"x": 4500, "y": 4000}})
    w = wall(out.spec, "W6")
    assert w.kind.value == "interior" and w.profile_id == INT
    assert errors(out.spec) == []
    with pytest.raises(ToolError) as e:
        run(spec(), "add_wall", {"start": {"x": 0, "y": 0}, "end": {"x": 1000, "y": 1000}})
    assert e.value.code == "VALIDATION_ERROR"
    with pytest.raises(ToolError) as e:
        run(spec(), "add_wall", {"start": {"x": 0, "y": 0}, "end": {"x": 1000, "y": 0}, "id": "W1"})
    assert e.value.code == "VALIDATION_ERROR"
    up = run(out.spec, "update_wall", {"wall_id": "W6", "end": {"x": 4500, "y": 3000}})
    assert wall(up.spec, "W6").end.y == 3000
    # seinän lyhentäminen niin, ettei aukko mahdu → virhe
    with pytest.raises(ToolError) as e:
        run(spec(), "update_wall", {"wall_id": "W1", "end": {"x": 2000, "y": 101}})
    assert e.value.code == "VALIDATION_ERROR"


# ------------------------------------------------------------------ aukot

def test_add_window_and_door_defaults():
    out = run(spec(), "add_window", {"wall_id": "W3", "offset_mm": 4000})
    o = opening(out.spec, "O5")
    assert (o.width_mm, o.height_mm, o.sill_mm, o.kind.value) == (1200, 1200, 900, "window")
    out = run(spec(), "add_door", {"wall_id": "W2", "offset_mm": 5000})
    d = opening(out.spec, "D2")
    assert (d.width_mm, d.height_mm, d.sill_mm, d.kind.value) == (1000, 2100, 0, "door")
    assert errors(out.spec) == []
    with pytest.raises(ToolError) as e:
        run(spec(), "add_window", {"wall_id": "W1", "offset_mm": 5500})   # ei mahdu (W1 5798 mm)
    assert e.value.code == "VALIDATION_ERROR"
    with pytest.raises(ToolError) as e:
        run(spec(), "add_window", {"wall_id": "W99", "offset_mm": 100})
    assert e.value.code == "NOT_FOUND"


def test_move_update_remove_opening():
    s = spec()
    m = run(s, "move_opening", {"opening_id": "O2", "offset_mm": 5000})
    assert opening(m.spec, "O2").offset_mm == 5000 and errors(m.spec) == []
    m2 = run(s, "move_opening", {"opening_id": "O2", "offset_mm": 1000, "wall_id": "W4"})
    assert opening(m2.spec, "O2").wall_id == "W4"
    u = run(s, "update_opening", {"opening_id": "O1", "width_mm": 1000, "sill_mm": 800})
    o = opening(u.spec, "O1")
    assert (o.width_mm, o.sill_mm, o.height_mm) == (1000, 800, 1200)
    with pytest.raises(ToolError) as e:
        run(s, "update_opening", {"opening_id": "O1"})
    assert e.value.code == "VALIDATION_ERROR"
    r = run(s, "remove_opening", {"opening_id": "O3"})
    assert all(o.id != "O3" for o in r.spec.floors[0].openings)
    assert r.changed_paths == ["floors[F0].openings[O3]"]
    with pytest.raises(ToolError) as e:
        run(s, "remove_opening", {"opening_id": "O3x"})
    assert e.value.code == "NOT_FOUND"
    with pytest.raises(ToolError) as e:
        run(s, "move_opening", {"opening_id": "O1", "offset_mm": 9000})
    assert e.value.code == "VALIDATION_ERROR"


# ------------------------------------------------------------------ katto, terassi, nurkka

def test_roof_terrace_corner():
    s = spec()
    assert run(s, "set_roof_pitch", {"pitch_deg": 25}).spec.roof.pitch_deg == 25
    rt = run(s, "set_roof_type", {"type": "shed", "ridge_axis": "x"})
    assert rt.spec.roof.type.value == "shed" and "pulpetti" in rt.summary
    t = run(s, "add_terrace", {"x_mm": 0, "y_mm": -3000, "width_mm": 6000, "depth_mm": 3000})
    assert t.spec.terraces[0].id == "T1" and "18.0 m²" in t.summary
    t2 = run(t.spec, "add_terrace", {"polygon": [{"x": 6000, "y": 0}, {"x": 7000, "y": 0}, {"x": 6000, "y": 1000}]})
    assert t2.spec.terraces[1].id == "T2"
    with pytest.raises(ToolError):
        run(s, "add_terrace", {"x_mm": 0})
    c = run(s, "set_corner_type", {"corner_type": "miter", "corner_overhang_mm": 0})
    assert c.spec.corner_type.value == "miter" and c.spec.corner_overhang_mm == 0


# ------------------------------------------------------------------ lukitukset

def test_locked_wall_and_opening():
    s = spec()
    s.floors[0].walls[0] = s.floors[0].walls[0].model_copy(update={"locked": True})   # W1
    with pytest.raises(ToolError) as e:
        run(s, "move_opening", {"opening_id": "O1", "offset_mm": 600})   # O1 on W1:llä
    assert e.value.code == "LOCKED_FIELD"
    with pytest.raises(ToolError) as e:
        run(s, "set_log_profile", {"wall_id": "W1", "profile_id": "vaara-stabil-240x260"})
    assert e.value.code == "LOCKED_FIELD"
    with pytest.raises(ToolError) as e:
        run(s, "update_building_dimensions", {"width_mm": 7000})
    assert e.value.code == "LOCKED_FIELD"
    ok = run(s, "move_opening", {"opening_id": "O1", "offset_mm": 600}, confirm_locked=True)
    assert opening(ok.spec, "O1").offset_mm == 600
    # muut seinät vapaasti
    assert run(s, "move_opening", {"opening_id": "O2", "offset_mm": 2100}).spec

    s2 = spec()
    s2.floors[0].openings[2] = s2.floors[0].openings[2].model_copy(update={"locked": True})  # O2
    with pytest.raises(ToolError) as e:
        run(s2, "update_opening", {"opening_id": "O2", "width_mm": 1000})
    assert e.value.code == "LOCKED_FIELD"
    with pytest.raises(ToolError) as e:
        run(s2, "remove_opening", {"opening_id": "O2"})
    assert e.value.code == "LOCKED_FIELD"


def test_locked_roof_and_fields():
    s = spec().model_copy(update={"roof": spec().roof.model_copy(update={"locked": True})})
    with pytest.raises(ToolError) as e:
        run(s, "set_roof_pitch", {"pitch_deg": 20})
    assert e.value.code == "LOCKED_FIELD"
    s = spec().model_copy(update={"locked_fields": ["target_wall_height_mm", "floors[F0].walls[W5]"]})
    with pytest.raises(ToolError) as e:
        run(s, "update_building_dimensions", {"target_wall_height_mm": 2700})
    assert e.value.code == "LOCKED_FIELD"
    with pytest.raises(ToolError) as e:
        run(s, "set_log_profile", {"wall_id": "W5", "profile_id": "vaara-stabil-134x210"})
    assert e.value.code == "LOCKED_FIELD"
    assert run(s, "set_roof_pitch", {"pitch_deg": 20}).spec.roof.pitch_deg == 20


def test_set_lock_and_unlock_requires_confirm():
    s = run(spec(), "set_lock", {"target": "wall", "id": "W2"}).spec
    assert wall(s, "W2").locked
    with pytest.raises(ToolError) as e:
        run(s, "set_lock", {"target": "wall", "id": "W2", "locked": False})
    assert e.value.code == "LOCKED_FIELD"
    s2 = run(s, "set_lock", {"target": "wall", "id": "W2", "locked": False}, confirm_locked=True).spec
    assert not wall(s2, "W2").locked
    f = run(spec(), "set_lock", {"target": "field", "path": "roof.pitch_deg"}).spec
    assert f.locked_fields == ["roof.pitch_deg"]
    with pytest.raises(ToolError) as e:
        run(f, "set_roof_pitch", {"pitch_deg": 10})
    assert e.value.code == "LOCKED_FIELD"
    with pytest.raises(ToolError) as e:
        run(f, "set_lock", {"target": "field", "path": "roof.pitch_deg", "locked": False})
    assert e.value.code == "LOCKED_FIELD"
    g = run(f, "set_lock", {"target": "field", "path": "roof.pitch_deg", "locked": False}, confirm_locked=True).spec
    assert g.locked_fields == []


def test_create_building_over_locked_requires_confirm():
    s = spec()
    s.floors[0].openings[0] = s.floors[0].openings[0].model_copy(update={"locked": True})
    with pytest.raises(ToolError) as e:
        run(s, "create_building", {"width_mm": 5000, "depth_mm": 5000})
    assert e.value.code == "LOCKED_FIELD"
    assert run(s, "create_building", {"width_mm": 5000, "depth_mm": 5000}, confirm_locked=True).spec


def test_changed_paths_diff():
    a = spec()
    b = run(a, "add_window", {"wall_id": "W3", "offset_mm": 4000}).spec
    assert changed_paths(a, b) == ["floors[F0].openings[O5]"]
    assert changed_paths(a, a) == []


# ------------------------------------------------------------------ syötteiden kovennus (BUG-001/003/004/006/012, SEC-001)

@pytest.mark.parametrize("name,args", [
    ("move_opening", {"opening_id": "O1", "offset_mm": 0}),                                   # liitosalueelle
    ("add_window", {"wall_id": "W1", "offset_mm": 2000, "id": "W9X"}),                          # toisen aukon päälle
    ("update_opening", {"opening_id": "D1", "height_mm": 3000, "sill_mm": 1000}),            # seinän yläpuolelle
    ("update_building_dimensions", {"target_wall_height_mm": 1500}),                          # aukot yli seinän
])
def test_tools_reject_changes_that_make_openings_invalid(name, args):
    with pytest.raises(ToolError) as e:
        run(spec(), name, args)
    assert e.value.code == "VALIDATION_ERROR"
    assert e.value.details and all(d["code"].startswith("OPENING_") and d["opening_id"] for d in e.value.details)


def test_preexisting_invalid_opening_does_not_block_other_changes():
    s = spec()
    bad = s.model_copy(deep=True)
    bad.floors[0].openings = [o.model_copy(update={"offset_mm": 0}) if o.id == "O1" else o for o in bad.floors[0].openings]
    assert ("O1", "OPENING_AT_JOINT") in ops.opening_errors(bad, LIB)
    out = run(bad, "set_roof_pitch", {"pitch_deg": 25})
    assert out.changed_paths == ["roof.pitch_deg"]
    fixed = run(bad, "move_opening", {"opening_id": "O1", "offset_mm": 900})      # korjaava muutos sallitaan
    assert not ops.opening_errors(fixed.spec, LIB)


@pytest.mark.parametrize("name,args", [
    ("add_terrace", {"x_mm": float("nan"), "y_mm": 0, "width_mm": 3000, "depth_mm": 3000}),
    ("add_terrace", {"x_mm": float("inf"), "y_mm": 0, "width_mm": 3000, "depth_mm": 3000}),
    ("add_terrace", {"x_mm": 99_000, "y_mm": 0, "width_mm": 3000, "depth_mm": 3000}),
    ("add_wall", {"start": {"x": float("nan"), "y": 0}, "end": {"x": 100, "y": 0}}),
    ("set_roof_pitch", {"pitch_deg": float("nan")}),
    ("calculate_costs", {"extras": {"labour": float("inf")}}),
    ("calculate_costs", {"extras": {"foo": 1}}),
    ("create_room", {"name": "a\x00b", "polygon": [{"x": 0, "y": 0}, {"x": 1000, "y": 0}, {"x": 0, "y": 1000}]}),
    ("add_window", {"wall_id": "W2", "offset_mm": 4500, "product_ref": "x\x07y"}),
    ("generate_quotation", {"customer_name": "a\x00"}),
    ("set_lock", {"target": "field", "path": "roof.pich_deg"}),
    ("set_lock", {"target": "field", "path": "floors[F0].walls[W99]"}),
    ("set_lock", {"target": "field", "path": "status"}),
])
def test_invalid_inputs_are_validation_errors(name, args):
    with pytest.raises(ToolError) as e:
        if TOOLS[name].kind == "mutate":
            run(spec(), name, args)
        else:
            validate_args(name, args)
    assert e.value.code == "VALIDATION_ERROR"


def test_text_fields_keep_newlines_and_tabs():
    assert validate_args("generate_quotation", {"notes": "rivi 1\nrivi 2\ttab"}).notes == "rivi 1\nrivi 2\ttab"


@pytest.mark.parametrize("path", ["roof.pitch_deg", "roof", "target_wall_height_mm", "floors[F0].walls[W5]",
                                  "floors[F0].openings[O1].offset_mm", "corner_type"])
def test_set_lock_accepts_existing_paths(path):
    out = run(spec(), "set_lock", {"target": "field", "path": path})
    assert path in out.spec.locked_fields


def test_structure_limits():
    s = spec()
    n0 = len(s.floors[0].walls)
    for i in range(ops.LIMITS["walls"] - n0):
        s = run(s, "add_wall", {"start": {"x": 1000 + i * 50, "y": 1000}, "end": {"x": 1000 + i * 50, "y": 1200}}).spec
    with pytest.raises(ToolError) as e:
        run(s, "add_wall", {"start": {"x": 990, "y": 2000}, "end": {"x": 990, "y": 2200}})
    assert e.value.code == "VALIDATION_ERROR" and "enintään" in e.value.message
    with pytest.raises(ToolError):      # liian pitkä seinä
        run(spec(), "add_wall", {"start": {"x": 0, "y": 0}, "end": {"x": 35_000, "y": 0}})
    with pytest.raises(ToolError):      # ulottuma (terassi kaukana)
        run(spec(), "add_terrace", {"x_mm": 60_000, "y_mm": 0, "width_mm": 3000, "depth_mm": 3000})
    assert run(spec(), "add_terrace", {"x_mm": 6000, "y_mm": 0, "width_mm": 3000, "depth_mm": 3000}).changed_paths

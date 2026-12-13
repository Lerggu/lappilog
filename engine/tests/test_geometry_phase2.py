"""Vaihe 2: pohjamuodot (L/T/U), katto, terassit, huoneet, työkalut ja kustannusrivit.

Kaikki odotusarvot ovat analyyttisiä (mm, m²) tai rakenteellisia invariantteja; ei valmistajatietoja.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import textwrap

import pytest

from logengine import fixtures as fx
from logengine.costs import calculate_costs, load_pricing
from logengine.costs.calc import EXAMPLE_ITEM_DEFAULTS
from logengine.generate import generate_model
from logengine.geometry.footprint import centerline_loop, make_shape, normalize_ccw, polygon_area
from logengine.library import load_library
from logengine.model import (SCHEMA_VERSION, BuildingSpec, CuttingParams, Floor, Point2, Room, RoofType, Severity)
from logengine.ops import ToolError, apply_tool, validate_args
from logengine.optimize import optimize_cutting

LIB = load_library()
COS30 = math.cos(math.radians(30))
TAN30 = math.tan(math.radians(30))
EMPTY = BuildingSpec(id="p2", floors=[Floor(id="F0")])

SHAPES = {
    "L-n": dict(shape="L", width_mm=10000, depth_mm=9000, main_depth_mm=6000, wing_width_mm=5000),
    "L-s-right": dict(shape="L", width_mm=10000, depth_mm=9000, main_depth_mm=6000, wing_width_mm=5000,
                      wing_position="right", wing_direction="south"),
    "L-e": dict(shape="L", width_mm=9000, depth_mm=11000, main_depth_mm=5000, wing_width_mm=4000,
                wing_direction="east"),
    "T-n": dict(shape="T", width_mm=12000, depth_mm=10000, main_depth_mm=6000, wing_width_mm=5000),
    "T-w-offset": dict(shape="T", width_mm=9000, depth_mm=12000, main_depth_mm=6000, wing_width_mm=4000,
                       wing_offset_mm=2000, wing_direction="west"),
    "U-n": dict(shape="U", width_mm=14000, depth_mm=10000, main_depth_mm=6000, wing_width_mm=5000),
    "U-e": dict(shape="U", width_mm=10000, depth_mm=14000, main_depth_mm=5000, wing_width_mm=4500,
                wing_direction="east"),
}
N_WALLS = {"L": 6, "T": 8, "U": 8}
N_INNER = {"L": 1, "T": 2, "U": 2}


def build(args: dict, spec: BuildingSpec = EMPTY) -> BuildingSpec:
    return apply_tool(spec, "create_building", args, library=LIB).spec


def errors(m):
    return [i for i in m.issues if i.severity == Severity.error]


def expected_gable_plan(args: dict, o: float = 500.0) -> float:
    """Harjakaton vaakaprojektio: päärunko räystäineen + siivet päärungon räystäästä siiven päätyräystääseen."""
    vertical = args.get("wing_direction", "north") in ("north", "south")
    U, V = (args["width_mm"], args["depth_mm"]) if vertical else (args["depth_mm"], args["width_mm"])
    d, w = args["main_depth_mm"], args["wing_width_mm"]
    n = 2 if args["shape"] == "U" else 1
    return ((U + 2 * o) * (d + 2 * o) + n * (w + 2 * o) * (V - d)) / 1e6


# ---------------------------------------------------------------- muodot ja seinät

def test_schema_version_bumped_and_old_spec_loads():
    assert SCHEMA_VERSION == "1.4"   # 1.4: kantavat rakenteet (test_geometry_structure.py); 1.3: pintakäsittely ja kate; 1.2: komponentit (test_geometry_components.py); 1.0/1.1-speksit latautuvat
    old = fx.test_building().model_dump(mode="json")
    old["schema_version"] = "1.0"
    for k in ("footprint",):
        old.pop(k)
    for f in old["floors"]:
        f.pop("fixtures")
        for o in f["openings"]:
            o.pop("trim_exterior_ref")
            o.pop("trim_interior_ref")
    for k in ("wings", "shed_high_side"):
        old["roof"].pop(k)
    spec = BuildingSpec.model_validate(old)       # vanha 1.0-speksi latautuu oletusarvoin
    m = generate_model(spec, LIB)
    ref = generate_model(fx.test_building(), LIB)
    assert [lg.model_dump() for lg in m.logs] == [lg.model_dump() for lg in ref.logs]
    assert m.roof is not None and m.roof.area_m2 == ref.roof.area_m2


def test_rectangle_create_building_unchanged():
    """shape-oletus = suorakaide, seinät kuten MVP:ssä (W1 etelä … W4 länsi), ei footprintia eikä siipiä."""
    s = build({"width_mm": 6000, "depth_mm": 8000})
    walls = s.floors[0].walls
    assert [(w.id, w.start.x, w.start.y, w.end.x, w.end.y) for w in walls] == [
        ("W1", 101, 101, 5899, 101), ("W2", 5899, 101, 5899, 7899), ("W3", 5899, 7899, 101, 7899),
        ("W4", 101, 7899, 101, 101)]
    assert s.footprint is None and s.roof.wings == [] and s.roof.ridge_axis == "y"


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_shapes_walls_closed_axis_aligned_and_area(name):
    args = SHAPES[name]
    s = build(args)
    walls = s.floors[0].walls
    assert len(walls) == N_WALLS[args["shape"]]
    for i, w in enumerate(walls):
        nxt = walls[(i + 1) % len(walls)]
        assert (w.end.x, w.end.y) == (nxt.start.x, nxt.start.y)            # suljettu ketju
        assert w.start.x == w.end.x or w.start.y == w.end.y                 # akselinsuuntainen
    fp = s.footprint
    assert fp is not None and fp.shape.value == args["shape"] and fp.wall_ids == [w.id for w in walls]
    outline = [(p.x, p.y) for p in fp.outline]
    assert polygon_area(outline) > 0                                        # vastapäivään
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    assert (max(xs) - min(xs), max(ys) - min(ys)) == (args["width_mm"], args["depth_mm"])
    vertical = args.get("wing_direction", "north") in ("north", "south")
    U, V = (args["width_mm"], args["depth_mm"]) if vertical else (args["depth_mm"], args["width_mm"])
    n = 2 if args["shape"] == "U" else 1
    exp = U * args["main_depth_mm"] + n * args["wing_width_mm"] * (V - args["main_depth_mm"])
    assert abs(polygon_area(outline) - exp) < 1e-6
    assert len(s.roof.wings) == 1 + n and s.roof.wings[0].role == "main"
    assert s.roof.ridge_axis == ("x" if vertical else "y")


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_shapes_generate_without_errors_corners_and_inner_corners(name):
    args = SHAPES[name]
    m = generate_model(build(args), LIB)
    assert not errors(m), [(i.code, i.message) for i in errors(m)]
    corners = [j for j in m.joints if j.kind.value.startswith("corner_")]
    assert len(corners) == N_WALLS[args["shape"]]
    inner = {op.params["joint_id"] for lg in m.logs for op in lg.machining if op.params.get("inner_corner") == "yes"}
    assert len(inner) == N_INNER[args["shape"]]
    assert any(i.code == "INNER_CORNER_NO_OVERHANG" for i in m.issues)
    ids = [lg.id for lg in m.logs]
    assert len(ids) == len(set(ids))
    assert [lg.number for lg in m.logs] == list(range(1, len(m.logs) + 1))
    codes = {i.code for i in m.issues}
    assert not codes & {"ROOF_WINGS_MISMATCH", "ROOF_GABLE_WALL_MISSING", "ROOF_WING_NOT_ADJACENT",
                        "ROOF_EAVES_CLASH", "ROOF_WING_RIDGE_HIGHER"}


@pytest.mark.parametrize("args,needle", [
    (dict(shape="L", width_mm=10000, depth_mm=9000, main_depth_mm=8500, wing_width_mm=5000), "ulkonee"),
    (dict(shape="L", width_mm=6000, depth_mm=9000, main_depth_mm=4000, wing_width_mm=5500), "lähes koko"),
    (dict(shape="U", width_mm=10000, depth_mm=9000, main_depth_mm=5000, wing_width_mm=4800), "siipien väliin"),
    (dict(shape="T", width_mm=10000, depth_mm=9000, main_depth_mm=5000, wing_width_mm=4000, wing_offset_mm=300),
     "molemmille puolille"),
    (dict(shape="L", width_mm=10000, depth_mm=12000, main_depth_mm=4000, wing_width_mm=5000), "päärungon syvyys"),
])
def test_invalid_shape_parameters_rejected(args, needle):
    with pytest.raises(ToolError) as e:
        build(args)
    assert e.value.code == "VALIDATION_ERROR" and needle in e.value.message


@pytest.mark.parametrize("args", [
    dict(width_mm=8000, depth_mm=8000, shape="L"),                                  # parametrit puuttuvat
    dict(width_mm=8000, depth_mm=8000, main_depth_mm=4000),                         # suorakaiteelle siipiparametri
    dict(width_mm=8000, depth_mm=8000, shape="L", main_depth_mm=4000, wing_width_mm=1000),   # alle 1500
    dict(width_mm=8000, depth_mm=8000, shape="U", main_depth_mm=4000, wing_width_mm=2000, wing_position="left"),
    dict(width_mm=8000, depth_mm=8000, shape="L", main_depth_mm=4000, wing_width_mm=2000, wing_offset_mm=100),
    dict(width_mm=8000, depth_mm=8000, shape="Z"),
])
def test_invalid_shape_arguments_schema(args):
    with pytest.raises(ToolError) as e:
        validate_args("create_building", args)
    assert e.value.code == "VALIDATION_ERROR"


def test_wide_wing_allowed_for_flat_roof_but_gable_rejected():
    flat = apply_tool(EMPTY, "set_roof_type", {"type": "flat"}, library=LIB).spec
    args = dict(shape="L", width_mm=10000, depth_mm=12000, main_depth_mm=4000, wing_width_mm=5000)
    s = build(args, flat)
    m = generate_model(s, LIB)
    assert not errors(m) and m.roof.type == RoofType.flat
    with pytest.raises(ToolError) as e:
        apply_tool(s, "set_roof_type", {"type": "gable"}, library=LIB)
    assert e.value.code == "VALIDATION_ERROR" and "leveämpi" in e.value.message


def test_shed_roof_rejected_for_shapes():
    s = build(SHAPES["L-n"])
    with pytest.raises(ToolError) as e:
        apply_tool(s, "set_roof_type", {"type": "shed"}, library=LIB)
    assert e.value.code == "VALIDATION_ERROR"
    shed = apply_tool(EMPTY, "set_roof_type", {"type": "shed"}, library=LIB).spec
    with pytest.raises(ToolError):
        build(SHAPES["L-n"], shed)
    # jos speksi silti on ristiriitainen (suora muokkaus), moottori varoittaa eikä kaadu
    bad = s.model_copy(update={"roof": s.roof.model_copy(update={"type": RoofType.shed})})
    m = generate_model(bad, LIB)
    assert m.roof is None and any(i.code == "ROOF_SHAPE_UNSUPPORTED" for i in m.issues) and not errors(m)


def test_update_dimensions_rejected_for_shapes_height_allowed():
    s = build(SHAPES["T-n"])
    with pytest.raises(ToolError) as e:
        apply_tool(s, "update_building_dimensions", {"width_mm": 13000}, library=LIB)
    assert e.value.code == "VALIDATION_ERROR" and "create_building" in e.value.message
    out = apply_tool(s, "update_building_dimensions", {"target_wall_height_mm": 2800}, library=LIB)
    assert out.spec.target_wall_height_mm == 2800


def test_set_log_profile_on_shape_keeps_outer_outline():
    s = build(SHAPES["U-n"])
    s = apply_tool(s, "add_window", {"wall_id": "W1", "offset_mm": 4000}, library=LIB).spec
    before = {o.id: o for o in s.floors[0].openings}
    out = apply_tool(s, "set_log_profile", {"wall_id": "all_exterior", "profile_id": "vaara-stabil-270x260"},
                     library=LIB)
    walls = out.spec.floors[0].walls
    rebuilt = centerline_loop([(p.x, p.y) for p in out.spec.footprint.outline], [270.0] * len(walls))
    assert [((w.start.x, w.start.y), (w.end.x, w.end.y)) for w in walls] == rebuilt
    o1 = out.spec.floors[0].openings[0]
    # aukon paikka maailmassa säilyy: alkupiste siirtyi 34 mm (270/2 − 202/2)
    assert o1.offset_mm == before["O1"].offset_mm - 34
    m = generate_model(out.spec, LIB)
    assert not errors(m) and not any(i.code == "ROOF_WINGS_MISMATCH" for i in m.issues)


# ---------------------------------------------------------------- katto

def test_test_building_roof_analytic():
    m = generate_model(fx.test_building(), LIB)
    r = m.roof
    assert r.type == RoofType.gable and r.base_z_mm == 2500
    assert r.ridge_z_mm == round(2500 + 3000 * TAN30, 1)
    assert r.eave_z_mm == round(2500 - 500 * TAN30, 1)
    assert r.plan_area_m2 == 7.0 * 9.0
    assert r.area_m2 == round(63.0 / COS30, 3)
    assert [p.id for p in r.planes] == ["RF-A-S1", "RF-A-S2"]
    ridge = [ln for ln in r.lines if ln.kind == "ridge"]
    assert len(ridge) == 1 and ridge[0].length_mm == 9000 and ridge[0].start.x == 3000
    assert r.gable_wall_ids == ["W1", "W3"]
    assert r.rafters[0].count == 11 and r.rafters[0].status.value == "simulated"     # 9000 / 900 + 1
    assert r.rafters[0].length_mm == round(3500 / COS30, 1)


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_shape_gable_roof_areas_and_lines(name):
    args = SHAPES[name]
    m = generate_model(build(args), LIB)
    r = m.roof
    exp_plan = expected_gable_plan(args)
    assert abs(r.plan_area_m2 - exp_plan) < 2e-3
    assert abs(r.area_m2 - exp_plan / COS30) < 2e-3
    n = 2 if args["shape"] == "U" else 1
    assert len([ln for ln in r.lines if ln.kind == "valley"]) == 2 * n
    assert len([ln for ln in r.lines if ln.kind == "ridge"]) == 1 + n
    assert len(r.planes) == 2 + 2 * n
    # päärungon harja ylimpänä, siivet eivät korkeammalla; räystäät tasossa eave_z
    for p in r.planes:
        zs = [q.z for q in p.polygon]
        assert min(zs) >= r.eave_z_mm - 0.05 and max(zs) <= r.ridge_z_mm + 0.05
    # laakso päättyy siiven harjalle: korkeus = T + w/2 · tan
    for ln in r.lines:
        if ln.kind == "valley":
            assert abs(max(ln.start.z, ln.end.z) - (2500 + args["wing_width_mm"] / 2 * TAN30)) < 0.11
    # päätykolmiohirret eivät nouse katon harjan yli
    assert max(lg.origin.z + lg.height_mm for lg in m.logs) <= r.ridge_z_mm + 0.1


def test_l_shape_gable_walls_follow_wing_ridges():
    s = build(SHAPES["L-n"])            # A: 10000 × 6000 harja x, B: länsisiipi 5000 leveä harja y
    m = generate_model(s, LIB)
    assert m.roof.gable_wall_ids == ["W2", "W5", "W6"]
    by_wall: dict[str, list] = {}
    for lg in m.logs:
        if lg.top_cut is not None:
            by_wall.setdefault(lg.wall_id, []).append(lg)
    # W6 (länsiseinä, y 0…9000): päätykolmio vain päärungon kohdalla (y 0…6000) → leveys 6000 alimmassa kerrassa
    base = min(by_wall["W6"], key=lambda lg: lg.course)
    assert base.length_mm == 6000 and base.origin.y == 6000 and base.origin.z == 2500
    # W5 (siiven pääty, x 0…5000): kolmion leveys 5000
    assert min(by_wall["W5"], key=lambda lg: lg.course).length_mm == 5000
    # W2 (itäpääty y 0…6000)
    assert min(by_wall["W2"], key=lambda lg: lg.course).length_mm == 6000
    # räystässeinät (W1, W3, W4) eivät saa päätykolmiota
    assert not {"W1", "W3", "W4"} & set(by_wall)


def test_roof_overhang_tool_and_lock():
    s = fx.test_building()
    out = apply_tool(s, "set_roof_overhang", {"overhang_mm": 800}, library=LIB)
    m = generate_model(out.spec, LIB)
    assert m.roof.overhang_mm == 800 and m.roof.plan_area_m2 == 7.6 * 9.6
    locked = s.model_copy(update={"roof": s.roof.model_copy(update={"locked": True})})
    with pytest.raises(ToolError) as e:
        apply_tool(locked, "set_roof_overhang", {"overhang_mm": 800}, library=LIB)
    assert e.value.code == "LOCKED_FIELD"
    for bad in (-1, 2001, "x"):
        with pytest.raises(ToolError):
            validate_args("set_roof_overhang", {"overhang_mm": bad})


@pytest.mark.parametrize("side", ["max", "min"])
def test_shed_roof_rectangle(side):
    s = apply_tool(fx.test_building(), "set_roof_type", {"type": "shed", "shed_high_side": side}, library=LIB).spec
    m = generate_model(s, LIB)
    r = m.roof
    assert r.type == RoofType.shed and len(r.planes) == 1
    assert r.plan_area_m2 == 63.0 and r.area_m2 == round(63.0 / COS30, 3)
    assert r.ridge_z_mm == round(2500 + 6500 * TAN30, 1)
    high = "W2" if side == "max" else "W4"
    assert r.gable_wall_ids == sorted(["W1", "W3", high], key=lambda w: int(w[1:]))
    assert not errors(m) and not any(i.code == "ROOF_TYPE_NOT_IN_MVP" for i in m.issues)
    assert any(i.code == "SHED_WALLS_SIMPLIFIED" for i in m.issues)


@pytest.mark.parametrize("name", ["L-n", "U-e"])
def test_flat_roof_shapes(name):
    flat = apply_tool(EMPTY, "set_roof_type", {"type": "flat"}, library=LIB).spec
    m = generate_model(build(SHAPES[name], flat), LIB)
    r = m.roof
    assert r.type == RoofType.flat and r.area_m2 == r.plan_area_m2
    assert abs(r.plan_area_m2 - expected_gable_plan(SHAPES[name])) < 2e-3
    assert r.ridge_z_mm == r.eave_z_mm == 2500 and r.gable_wall_ids == []
    assert all(lg.top_cut is None for lg in m.logs)
    assert {rf.kind for rf in r.rafters} == {"joist"}


def test_roof_without_wings_on_non_rectangle_warns():
    s = build(SHAPES["L-n"])
    s = s.model_copy(update={"roof": s.roof.model_copy(update={"wings": []})})
    m = generate_model(s, LIB)
    assert m.roof is None and any(i.code == "ROOF_FOOTPRINT_NOT_RECTANGLE" for i in m.issues)
    assert not errors(m)


def test_roof_wings_mismatch_after_wall_edit():
    s = build(SHAPES["L-n"])
    out = apply_tool(s, "update_wall", {"wall_id": "W2", "start": {"x": 9500, "y": 101},
                                        "end": {"x": 9500, "y": 5899}}, library=LIB)
    m = generate_model(out.spec, LIB)
    assert any(i.code == "ROOF_WINGS_MISMATCH" and "W2" in i.message for i in m.issues)


# ---------------------------------------------------------------- terassit ja huoneet

def test_terrace_result_and_tools():
    s = apply_tool(fx.test_building(), "add_terrace",
                   {"x_mm": 6000, "y_mm": 0, "width_mm": 3000, "depth_mm": 5000, "level_mm": 300}, library=LIB).spec
    m = generate_model(s, LIB)
    t = m.terraces[0]
    assert t.terrace_id == "T1" and t.area_m2 == 15.0 and t.perimeter_mm == 16000 and t.level_mm == 300
    mats = {x.item: x for x in t.materials}
    assert mats["decking"].quantity == 15.0 and mats["decking_length"].quantity == 125.0      # 15 m² / 0,12 m
    assert mats["joists"].quantity == 13 * 3.0          # 5000 / 400 + 1 = 13 kpl × 3,0 m
    assert mats["posts"].quantity == (2 + 1) * (3 + 1)  # ceil(3000/1800)+1, ceil(5000/1800)+1
    assert all(x.status.value == "simulated" for x in t.materials)
    out = apply_tool(s, "update_terrace", {"terrace_id": "T1", "level_mm": 450, "x_mm": 6000, "y_mm": 0,
                                           "width_mm": 4000, "depth_mm": 5000}, library=LIB)
    t2 = generate_model(out.spec, LIB).terraces[0]
    assert t2.area_m2 == 20.0 and t2.level_mm == 450
    assert "terraces[T1].level_mm" in out.changed_paths
    assert apply_tool(out.spec, "remove_terrace", {"terrace_id": "T1"}, library=LIB).spec.terraces == []
    with pytest.raises(ToolError) as e:
        apply_tool(s, "update_terrace", {"terrace_id": "T9", "level_mm": 1}, library=LIB)
    assert e.value.code == "NOT_FOUND"
    with pytest.raises(ToolError) as e:
        apply_tool(s, "update_terrace", {"terrace_id": "T1", "polygon": [{"x": 0, "y": 0}, {"x": 1, "y": 0},
                                                                         {"x": 2, "y": 0}]}, library=LIB)
    assert e.value.code == "VALIDATION_ERROR"
    for bad in ({"terrace_id": "T1"}, {"terrace_id": "T1", "x_mm": 0},
                {"terrace_id": "T1", "level_mm": 9000}):
        with pytest.raises(ToolError):
            validate_args("update_terrace", bad)
    locked = s.model_copy(update={"locked_fields": ["terraces[T1]"]})
    with pytest.raises(ToolError) as e:
        apply_tool(locked, "update_terrace", {"terrace_id": "T1", "level_mm": 1}, library=LIB)
    assert e.value.code == "LOCKED_FIELD"


def test_room_areas():
    s = fx.test_building()
    s.floors[0].rooms = [Room(id="R1", name="Tupa", function="olohuone",
                              polygon=[Point2(x=202, y=202), Point2(x=5798, y=202), Point2(x=5798, y=3945),
                                       Point2(x=202, y=3945)])]
    m = generate_model(s, LIB)
    assert len(m.rooms) == 1
    r = m.rooms[0]
    assert r.room_id == "R1" and r.area_m2 == round(5.596 * 3.743, 3) and r.perimeter_mm == 2 * (5596 + 3743)


# ---------------------------------------------------------------- kustannukset

def _plan(m):
    return optimize_cutting(m.logs, LIB, CuttingParams(), None, time_limit_s=2)


def test_costs_roof_and_terrace_lines_from_model():
    s = apply_tool(fx.test_building(), "add_terrace", {"x_mm": 6000, "y_mm": 0, "width_mm": 3000, "depth_mm": 5000},
                   library=LIB).spec
    m = generate_model(s, LIB)
    pr = load_pricing()
    plan = _plan(m)
    c = calculate_costs(m.logs, plan, pr, spec=s, library=LIB, model=m)
    roof = [ln for ln in c.internal_lines if ln.category == "roof"]
    ter = [ln for ln in c.internal_lines if ln.category == "terrace"]
    assert len(roof) == 1 and roof[0].quantity == m.roof.area_m2 and roof[0].unit == "m2"
    assert roof[0].unit_price_eur == pr["items"]["roof"]["price"] and roof[0].is_example_price
    assert len(ter) == 1 and ter[0].quantity == 15.0 and ter[0].unit == "m2"
    if "terrace" not in pr.get("items", {}):
        assert ter[0].unit_price_eur == EXAMPLE_ITEM_DEFAULTS["terrace"]["price"]
        assert "ESIMERKKI" in ter[0].description and ter[0].is_example_price
    # extras ohittaa mallin katon
    c2 = calculate_costs(m.logs, plan, pr, spec=s, library=LIB, model=m, extras={"roof": 10})
    assert [ln.quantity for ln in c2.internal_lines if ln.category == "roof"] == [10.0]
    # ilman mallia (vanha kutsu) ei katto- eikä terassiriviä
    c3 = calculate_costs(m.logs, plan, pr, spec=s, library=LIB)
    assert not [ln for ln in c3.internal_lines if ln.category in ("roof", "terrace")]


def test_costs_roof_example_default_when_pricing_lacks_roof():
    m = generate_model(fx.test_building(), LIB)
    pr = load_pricing()
    pr = {**pr, "items": {k: v for k, v in pr["items"].items() if k != "roof"}}
    c = calculate_costs(m.logs, _plan(m), pr, spec=fx.test_building(), library=LIB, model=m)
    roof = [ln for ln in c.internal_lines if ln.category == "roof"][0]
    assert roof.unit_price_eur == EXAMPLE_ITEM_DEFAULTS["roof"]["price"] and roof.is_example_price
    assert "ESIMERKKI" in roof.description and c.contains_example_prices


# ---------------------------------------------------------------- determinismi

def test_shapes_deterministic_in_process():
    for args in SHAPES.values():
        a = generate_model(build(args), LIB).model_dump_json()
        b = generate_model(build(args), LIB).model_dump_json()
        assert a == b


_CHILD = textwrap.dedent("""
    import hashlib, json
    from logengine.model import BuildingSpec, Floor
    from logengine.ops import apply_tool
    from logengine.generate import generate_model
    from logengine.library import load_library
    lib = load_library()
    out = []
    for args in json.loads(ARGS):
        s = apply_tool(BuildingSpec(id="p2", floors=[Floor(id="F0")]), "create_building", args, library=lib).spec
        s = apply_tool(s, "add_terrace", {"x_mm": -3000, "y_mm": 0, "width_mm": 3000, "depth_mm": 4000}, library=lib).spec
        out.append(generate_model(s, lib).model_dump(mode="json"))
    print(hashlib.sha256(json.dumps(out, sort_keys=True).encode()).hexdigest())
""")


def test_shapes_deterministic_across_processes():
    code = _CHILD.replace("ARGS", repr(json.dumps(list(SHAPES.values()))))
    outs = set()
    for seed in ("0", "777"):
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                           env={**os.environ, "PYTHONHASHSEED": seed}, timeout=120)
        assert r.returncode == 0, r.stderr
        outs.add(r.stdout.strip())
    assert len(outs) == 1


def test_normalize_ccw_and_make_shape_helpers():
    assert normalize_ccw([(0, 10), (10, 10), (10, 0), (0, 0)]) == [(0, 0), (10, 0), (10, 10), (0, 10)]
    assert normalize_ccw([(0, 0), (5, 0), (10, 0), (10, 10), (0, 10)]) == [(0, 0), (10, 0), (10, 10), (0, 10)]
    r = make_shape("rectangle", 6000, 8000)
    assert r.outline == [(0, 0), (6000, 0), (6000, 8000), (0, 8000)] and r.wings == []

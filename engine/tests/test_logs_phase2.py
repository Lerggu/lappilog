"""Vaihe 2: väliseinät (T- ja X-liitokset, add_interior_wall, remove_wall), sisänurkat ja pulpettikaton hirret."""
from __future__ import annotations

import math

import pytest

from logengine import fixtures as fx
from logengine.generate import generate_model
from logengine.library import load_library
from logengine.logs.params import LogRuleParams
from logengine.model import BuildingSpec, CornerType, Floor, JointKind, MachiningKind, RoofType, Severity
from logengine.ops import ToolError, apply_tool, validate_args

LIB = load_library()
TAN30 = math.tan(math.radians(30))


def errors(m):
    return [i for i in m.issues if i.severity == Severity.error]


def with_cross_wall(x: float = 2150.0):
    """Testirakennus + väliseinä W6 x = 2150: T-liitokset W1/W3, ristiliitos W5:n kanssa (y = 4000)."""
    return apply_tool(fx.test_building(), "add_interior_wall",
                      {"start": {"x": x, "y": 300}, "end": {"x": x, "y": 7800}}, library=LIB)


# ---------------------------------------------------------------- add_interior_wall

def test_add_interior_wall_snaps_to_centerlines_and_forms_joints():
    out = with_cross_wall()
    w6 = out.spec.floors[0].walls[-1]
    assert w6.id == "W6" and w6.kind.value == "interior" and w6.profile_id == "vaara-stabil-110x210"
    assert (w6.start.x, w6.start.y, w6.end.x, w6.end.y) == (2150, 101, 2150, 7899)   # päät keskilinjoille
    assert "T-liitos W1" in out.summary and "T-liitos W3" in out.summary and "ristiliitos W5" in out.summary
    m = generate_model(out.spec, LIB)
    assert not errors(m)
    kinds = {j.id: j.kind for j in m.joints if "W6" in j.wall_ids}
    assert kinds == {"F0-JT-W1-W6": JointKind.t_joint, "F0-JT-W3-W6": JointKind.t_joint,
                     "F0-JX-W5-W6": JointKind.x_joint}
    assert any(i.code == "X_JOINT_PRELIMINARY" for i in m.issues)


def test_x_joint_notches_both_walls_continuous():
    m = generate_model(with_cross_wall().spec, LIB)
    w5 = [lg for lg in m.logs if lg.wall_id == "W5"]
    w6 = [lg for lg in m.logs if lg.wall_id == "W6"]
    # molemmat jatkuvat: yksi kappale per kerta
    assert all(lg.segment == 1 for lg in w5 + w6)
    for lg in w6:
        xs = [op for op in lg.machining if op.kind == MachiningKind.cross_notch]
        assert len(xs) == 1 and xs[0].position_mm == 3899 - 55 and xs[0].length_mm == 110
        assert xs[0].params["joint_id"] == "F0-JX-W5-W6" and xs[0].params["dimensions_status"] == "missing"
    for lg in w5:
        xs = [op for op in lg.machining if op.kind == MachiningKind.cross_notch]
        assert len(xs) == 1 and xs[0].position_mm == 2150 - 101 - 55
    # väliseinät eivät nouse ulkoseinää korkeammalle
    assert max(lg.origin.z + lg.height_mm for lg in w5 + w6) <= 2500 + 0.05


def test_x_joint_cnc_cost_falls_back_to_corner_notch_price():
    from logengine.costs import calculate_costs, load_pricing
    from logengine.model import CuttingParams
    from logengine.optimize import optimize_cutting
    s = with_cross_wall().spec
    m = generate_model(s, LIB)
    pr = load_pricing()
    plan = optimize_cutting(m.logs, LIB, CuttingParams(), None, time_limit_s=2)
    c = calculate_costs(m.logs, plan, pr, spec=s, library=LIB, model=m)
    line = [ln for ln in c.internal_lines if ln.description.startswith("CNC cross_notch")]
    n = sum(1 for lg in m.logs for op in lg.machining if op.kind == MachiningKind.cross_notch)
    assert len(line) == 1 and line[0].quantity == n and line[0].is_example_price
    if "cross_notch" not in pr["cnc"]:
        assert line[0].unit_price_eur == pr["cnc"]["corner_notch"]["price"] and "corner_notch" in line[0].description


def test_opening_at_x_joint_is_error():
    s = with_cross_wall().spec
    s = apply_tool(s, "add_wall", {"start": {"x": 4500, "y": 4000 - 1500}, "end": {"x": 4500, "y": 4000 + 1500}},
                   library=LIB).spec          # vapaa väliseinä, ristiliitos W5:n kanssa
    m = generate_model(s, LIB)
    assert any(j.id == "F0-JX-W5-W7" for j in m.joints)
    with pytest.raises(ToolError) as e:
        apply_tool(s, "add_door", {"wall_id": "W5", "offset_mm": 4300, "width_mm": 800}, library=LIB)
    assert e.value.code == "VALIDATION_ERROR" and "OPENING_AT_JOINT" in str(e.value.details)


def test_interior_wall_through_exterior_rejected():
    with pytest.raises(ToolError) as e:
        apply_tool(fx.test_building(), "add_interior_wall",
                   {"start": {"x": 3000, "y": 1000}, "end": {"x": 3000, "y": 9000}, "require_attached": False},
                   library=LIB)
    assert e.value.code == "VALIDATION_ERROR" and "ulkoseinän" in e.value.message


def test_interior_wall_overlap_rejected():
    with pytest.raises(ToolError) as e:
        apply_tool(fx.test_building(), "add_interior_wall",
                   {"start": {"x": 101, "y": 4050}, "end": {"x": 5899, "y": 4050}}, library=LIB)
    assert e.value.code == "VALIDATION_ERROR" and "päällekkäin" in e.value.message


def test_interior_wall_require_attached_and_free_end():
    args = {"start": {"x": 4500, "y": 101}, "end": {"x": 4500, "y": 2500}}
    with pytest.raises(ToolError) as e:
        apply_tool(fx.test_building(), "add_interior_wall", args, library=LIB)
    assert e.value.code == "VALIDATION_ERROR" and "loppupää" in e.value.message
    out = apply_tool(fx.test_building(), "add_interior_wall", {**args, "require_attached": False}, library=LIB)
    m = generate_model(out.spec, LIB)
    assert not errors(m) and any(i.code == "FREE_WALL_END" and i.entity_id == "W6" for i in m.issues)
    # snap_mm = 0: alkupää ei kiinnity, jos se ei ole tarkalleen keskilinjalla
    with pytest.raises(ToolError):
        apply_tool(fx.test_building(), "add_interior_wall",
                   {"start": {"x": 4500, "y": 150}, "end": {"x": 4500, "y": 4000}, "snap_mm": 0}, library=LIB)


@pytest.mark.parametrize("args", [
    {"start": {"x": 0, "y": 0}, "end": {"x": 100, "y": 100}},
    {"start": {"x": 0, "y": 0}, "end": {"x": 0, "y": 1000}, "snap_mm": 5000},
    {"start": {"x": 0, "y": 0}, "end": {"x": 0, "y": 1000}, "kind": "exterior"},
    {"start": {"x": 0, "y": 0}},
])
def test_add_interior_wall_invalid_args(args):
    with pytest.raises(ToolError) as e:
        if "kind" in args or "end" not in args or args.get("snap_mm", 0) > 1000:
            validate_args("add_interior_wall", args)
        else:
            apply_tool(fx.test_building(), "add_interior_wall", args, library=LIB)
    assert e.value.code == "VALIDATION_ERROR"


# ---------------------------------------------------------------- remove_wall

def test_remove_wall_and_openings_and_lock():
    s = fx.test_building()
    out = apply_tool(s, "remove_wall", {"wall_id": "W5"}, library=LIB)
    assert [w.id for w in out.spec.floors[0].walls] == ["W1", "W2", "W3", "W4"]
    assert "floors[F0].walls[W5]" in out.changed_paths
    m = generate_model(out.spec, LIB)
    assert not any(j.kind == JointKind.t_joint for j in m.joints)
    with pytest.raises(ToolError) as e:
        apply_tool(s, "remove_wall", {"wall_id": "W1", "remove_openings": False, "allow_exterior": True},
                   library=LIB)
    assert e.value.code == "VALIDATION_ERROR" and "D1" in e.value.message
    out = apply_tool(s, "remove_wall", {"wall_id": "W2", "allow_exterior": True}, library=LIB)
    assert all(o.wall_id != "W2" for o in out.spec.floors[0].openings) and "O2" in out.summary
    locked = apply_tool(s, "set_lock", {"target": "wall", "id": "W5"}, library=LIB).spec
    with pytest.raises(ToolError) as e:
        apply_tool(locked, "remove_wall", {"wall_id": "W5"}, library=LIB)
    assert e.value.code == "LOCKED_FIELD"
    assert apply_tool(locked, "remove_wall", {"wall_id": "W5"}, confirm_locked=True, library=LIB).spec
    with pytest.raises(ToolError) as e:
        apply_tool(s, "remove_wall", {"wall_id": "W99"}, library=LIB)
    assert e.value.code == "NOT_FOUND"


# ---------------------------------------------------------------- sisänurkat

def _l_spec(corner=CornerType.cross):
    s = apply_tool(BuildingSpec(id="l", floors=[Floor(id="F0")]), "create_building",
                   {"shape": "L", "width_mm": 10000, "depth_mm": 9000, "main_depth_mm": 6000,
                    "wing_width_mm": 5000, "corner_type": corner.value}, library=LIB).spec
    return s


def test_inner_corner_no_overhang_outer_corners_overhang():
    m = generate_model(_l_spec(), LIB)
    full = [lg for lg in m.logs if lg.top_cut is None]
    # W3 (x 9899 → 4899): ulkonurkka alussa (ulkonema 250), sisänurkka lopussa (päättyy W4:n sisäpintaan)
    for lg in full:
        if lg.wall_id == "W3" and lg.segment == 1:
            assert lg.start_mm == -351 and lg.start_mm + lg.length_mm == 5000 + 101
        if lg.wall_id == "W4":
            assert lg.start_mm == -101
    params = LogRuleParams(inner_corner_overhang=True)
    m2 = generate_model(_l_spec(), LIB, params=params)
    w4 = [lg for lg in m2.logs if lg.wall_id == "W4" and lg.top_cut is None]
    assert all(lg.start_mm == -351 for lg in w4)


@pytest.mark.parametrize("corner", list(CornerType))
def test_shapes_all_corner_types_unique_ids(corner):
    m = generate_model(_l_spec(corner), LIB)
    assert not errors(m)
    ids = [lg.id for lg in m.logs]
    assert len(ids) == len(set(ids))
    ops = [op.id for lg in m.logs for op in lg.machining]
    assert len(ops) == len(set(ops))


# ---------------------------------------------------------------- pulpettikatto

@pytest.mark.parametrize("side", ["max", "min"])
def test_shed_end_walls_and_raised_high_wall(side):
    s = apply_tool(fx.test_building(), "set_roof_type", {"type": "shed", "shed_high_side": side}, library=LIB).spec
    m = generate_model(s, LIB)
    high, low = ("W2", "W4") if side == "max" else ("W4", "W2")
    z_in = 2500 + (6000 - 202) * TAN30          # korkean seinän sisäpinnan kattolinja
    raised = [lg for lg in m.logs if lg.wall_id == high and lg.origin.z >= 2500 - 0.05]
    assert raised and all(lg.length_mm == 8000 and lg.start_mm == -101 for lg in raised)
    assert max(lg.origin.z + lg.height_mm for lg in raised) == pytest.approx(z_in, abs=0.1)
    assert not [lg for lg in m.logs if lg.wall_id == low and lg.origin.z >= 2500 - 0.05]
    for wid in ("W1", "W3"):
        tri = sorted((lg for lg in m.logs if lg.wall_id == wid and lg.top_cut is not None), key=lambda lg: lg.course)
        assert tri, wid
        base = tri[0]
        assert base.origin.z == 2500 and base.length_mm == 6000 - 202     # matalan ulkopinnasta korkean sisäpintaan
        for lg in tri:
            cuts = [op for op in lg.machining if op.kind == MachiningKind.gable_cut]
            ends = [op for op in lg.machining if op.kind == MachiningKind.end_cut
                    and op.params.get("reason") == "shed_high_wall_abutment"]
            assert len(cuts) == 1 and len(ends) == 1            # viisto vain matalassa päässä
            assert (lg.top_cut["start_setback_mm"] == 0.0) != (lg.top_cut["end_setback_mm"] == 0.0) or \
                lg.top_cut["top_length_mm"] == 0.0
            assert lg.origin.z + lg.height_mm <= z_in + 0.1
    ids = [lg.id for lg in m.logs]
    assert len(ids) == len(set(ids)) and not errors(m)


def test_shed_without_gable_logs_has_no_extra_courses():
    s = fx.test_building()
    s = s.model_copy(update={"roof": s.roof.model_copy(update={"type": RoofType.shed, "gable_logs": False})})
    m = generate_model(s, LIB)
    plain = fx.test_building()
    plain = plain.model_copy(update={"roof": plain.roof.model_copy(update={"gable_logs": False})})
    ref = generate_model(plain, LIB)
    assert [lg.id for lg in m.logs] == [lg.id for lg in ref.logs]       # vain seinäkerrat, ei päätyjä
    assert all(lg.top_cut is None for lg in m.logs)
    assert m.roof is not None and m.roof.gable_wall_ids == []


def test_gable_volume_matches_triangle_bound():
    """Päätykolmiohirsien tilavuus ≤ kolmion pinta-ala × seinäpaksuus × nimellis/H (hirret limittyvät pontin
    verran, 260 vs 250 mm)."""
    m = generate_model(fx.test_building(), LIB)
    tri = [lg for lg in m.logs if lg.wall_id == "W1" and lg.top_cut is not None]
    vol = sum(lg.volume_m3 for lg in tri)
    area = 6000 * (3000 * TAN30) / 2 / 1e6        # ulkopinnasta ulkopintaan, korkeus harjaan
    assert 0.8 * area * 0.202 < vol <= area * 0.202 * 260 / 250 + 1e-6

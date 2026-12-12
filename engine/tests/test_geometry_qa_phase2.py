"""Vaiheen 2 QA-löydösten regressiotestit (docs/QA_PHASE2.md): BUG-017, BUG-018, BUG-022, OBS-8, OBS-11."""
from __future__ import annotations

import pytest

from logengine import fixtures as fx
from logengine.generate import generate_model
from logengine.geometry.footprint import polygon_area
from logengine.geometry.polygons import (exterior_loop, inside_tol, is_simple, overlap_area_orthogonal,
                                         polygon_within)
from logengine.library import load_library
from logengine.model import BuildingSpec, Floor, Severity
from logengine.ops import ToolError, apply_tool
from logengine.validate import validate_spec

LIB = load_library("vaara")


def run(s, name, args, **kw):
    return apply_tool(s, name, args, library=LIB, **kw)


def _shape(shape: str, **kw) -> BuildingSpec:
    args = {"shape": shape, "width_mm": 14000 if shape == "U" else 10000, "depth_mm": 10000 if shape == "U" else 9000,
            "main_depth_mm": 6000, "wing_width_mm": 5000}
    args.update(kw)
    return run(BuildingSpec(id=f"s-{shape}", floors=[Floor(id="F0")]), "create_building", args).spec


def _codes(spec):
    return {i.code: i for i in validate_spec(spec, LIB)}


def _poly(*pts):
    return [{"x": x, "y": y} for x, y in pts]


# ------------------------------------------------------------------ monikulmioapurit

def test_is_simple():
    assert is_simple([(0, 0), (10, 0), (10, 10), (0, 10)])
    assert not is_simple([(0, 0), (5000, 5000), (5000, 0), (0, 5000)])            # rusetti
    assert not is_simple([(0, 0), (1000, 0), (2000, 0)])                           # kollineaarinen
    assert not is_simple([(0, 0), (10, 0), (10, 10), (0, 10), (0, 10)][:4] + [(10, 0)])   # paluu
    assert not is_simple([(0, 0), (4000, 0), (3000, 3000), (2000, -500), (0, 2000)])     # epäsymmetrinen rusetti


def test_exterior_loop_ccw_and_cw_same_outline():
    s = fx.test_building()
    ext = [((w.start.x, w.start.y), (w.end.x, w.end.y), 202.0) for w in s.floors[0].walls if w.kind.value == "exterior"]
    outer, inner = exterior_loop(ext)
    assert sorted(outer) == [(0, 0), (0, 8000), (6000, 0), (6000, 8000)]
    assert sorted(inner) == [(202, 202), (202, 7798), (5798, 202), (5798, 7798)]
    rev = [(b, a, t) for a, b, t in reversed(ext)]
    o2, i2 = exterior_loop(rev)
    assert sorted(o2) == sorted(outer) and sorted(i2) == sorted(inner)
    assert exterior_loop(ext[:3]) is None                    # avoin kehä


def test_exterior_loop_mixed_thickness_l_shape():
    s = run(_shape("L"), "set_log_profile", {"wall_id": "W1", "profile_id": "vaara-stabil-270x260"}).spec
    widths = {p.id: p.width_mm for p in LIB.profiles}
    ext = [((w.start.x, w.start.y), (w.end.x, w.end.y), widths[w.profile_id]) for w in s.floors[0].walls]
    outer, inner = exterior_loop(ext)
    fp = [(p.x, p.y) for p in s.footprint.outline]
    assert sorted(outer) == sorted(fp)                       # ulkomitat säilyvät profiilinvaihdossa
    assert min(y for _, y in inner) == pytest.approx(270.0)  # W1 (etelä) 270 mm


def test_within_and_overlap_helpers():
    sq = [(0, 0), (1000, 0), (1000, 1000), (0, 1000)]
    assert polygon_within([(10, 10), (990, 10), (990, 990)], sq, 0)
    assert polygon_within([(-40, 0), (1000, 0), (1000, 1000)], sq, 50)
    assert not polygon_within([(-60, 0), (1000, 0), (1000, 1000)], sq, 50)
    u = [(0, 0), (3000, 0), (3000, 3000), (2000, 3000), (2000, 1000), (1000, 1000), (1000, 3000), (0, 3000)]
    # kärjet siivissä, sivu kulkee pihan kautta
    assert not polygon_within([(500, 2500), (2500, 2500), (2500, 500), (500, 500)], u, 1)
    assert inside_tol((1500, 1000), u, 1) and not inside_tol((1500, 2000), u, 1)
    assert overlap_area_orthogonal(sq, sq, 10) > 0.9e6                   # identtinen
    assert overlap_area_orthogonal([(1000, 0), (2000, 0), (2000, 1000), (1000, 1000)], sq, 10) == 0   # vierekkäin
    assert overlap_area_orthogonal([(995, 0), (2000, 0), (2000, 1000), (995, 1000)], sq, 10) == 0      # 5 mm limitys
    assert overlap_area_orthogonal([(950, 0), (2000, 0), (2000, 1000), (950, 1000)], sq, 10) > 0       # 50 mm
    assert overlap_area_orthogonal([(1200, 1500), (1800, 1500), (1800, 2500), (1200, 2500)], u, 10) == 0  # U:n piha


# ------------------------------------------------------------------ BUG-017

def test_remove_exterior_wall_requires_allow_exterior():
    s = fx.test_building()
    with pytest.raises(ToolError) as e:
        run(s, "remove_wall", {"wall_id": "W1"})
    assert e.value.code == "VALIDATION_ERROR"
    assert e.value.message.startswith("Ulkoseinää ei voi poistaa; muuta rakennuksen muotoa tai mittoja")
    # väliseinän poisto toimii ilman lisäargumenttia
    assert [w.id for w in run(s, "remove_wall", {"wall_id": "W5"}).spec.floors[0].walls] == ["W1", "W2", "W3", "W4"]


def test_remove_exterior_wall_allowed_roof_warning():
    s = fx.test_building()
    assert "ROOF_NOT_GENERATED" not in _codes(s) and "EXTERIOR_PERIMETER_OPEN" not in _codes(s)
    out = run(s, "remove_wall", {"wall_id": "W1", "allow_exterior": True})
    assert "ulkokehä on nyt avoin" in out.summary and out.issues == []     # suorakaiteella ei pohjamuotoa
    m = generate_model(out.spec, LIB)
    assert m.roof is None
    codes = {i.code: i for i in m.issues}
    assert codes["ROOF_NOT_GENERATED"].severity == Severity.warning
    assert codes["EXTERIOR_PERIMETER_OPEN"].severity == Severity.warning


def test_remove_exterior_wall_l_clears_footprint():
    s = _shape("L")
    out = run(s, "remove_wall", {"wall_id": "W1", "allow_exterior": True})
    assert out.spec.footprint is None and "footprint" in out.changed_paths
    assert [(i.code, i.severity) for i in out.issues] == [("FOOTPRINT_CLEARED", Severity.info)]
    assert "EXTERIOR_PERIMETER_OPEN" in _codes(out.spec)


def test_remove_exterior_wall_blocked_by_footprint_lock_and_wall_lock():
    s = run(_shape("L"), "set_lock", {"target": "field", "path": "footprint"}).spec
    with pytest.raises(ToolError) as e:
        run(s, "remove_wall", {"wall_id": "W2", "allow_exterior": True})
    assert e.value.code == "LOCKED_FIELD"
    assert run(s, "remove_wall", {"wall_id": "W2", "allow_exterior": True}, confirm_locked=True).spec.footprint is None
    r = run(fx.test_building(), "set_lock", {"target": "wall", "id": "W3"}).spec
    with pytest.raises(ToolError) as e:
        run(r, "remove_wall", {"wall_id": "W3", "allow_exterior": True})
    assert e.value.code == "LOCKED_FIELD"


def test_footprint_lock_protects_rectangle_outline_obs8():
    s = run(fx.test_building(), "set_lock", {"target": "field", "path": "footprint"}).spec
    with pytest.raises(ToolError) as e:
        run(s, "update_building_dimensions", {"width_mm": 7000})
    assert e.value.code == "LOCKED_FIELD" and "footprint" in e.value.message
    with pytest.raises(ToolError) as e:
        run(s, "update_wall", {"wall_id": "W2", "start": {"x": 6899, "y": 101}, "end": {"x": 6899, "y": 7899}})
    assert e.value.code == "LOCKED_FIELD"
    # ulkoääriviiva säilyy: profiilinvaihto (keskilinjat siirtyvät) ja seinäkorkeus sallittuja
    run(s, "set_log_profile", {"wall_id": "all_exterior", "profile_id": "vaara-stabil-240x260"})
    run(s, "update_building_dimensions", {"target_wall_height_mm": 2800})
    assert run(s, "update_building_dimensions", {"width_mm": 7000}, confirm_locked=True).spec


# ------------------------------------------------------------------ BUG-018 huoneet

def test_room_valid_in_building17():
    s = fx.test_building()
    out = run(s, "create_room", {"name": "Olohuone", "polygon": _poly((202, 202), (5798, 202), (5798, 3945),
                                                                     (202, 3945))})
    assert out.spec.floors[0].rooms[0].id == "R1"
    # 40 mm yli sisäpinnan: toleranssin sisällä
    run(s, "create_room", {"name": "x", "polygon": _poly((162, 202), (3000, 202), (3000, 3000), (162, 3000))})


@pytest.mark.parametrize("poly,word", [
    (((0, 0), (5000, 5000), (5000, 0), (0, 5000)), "leikkaa itseään"),
    (((1000, 1000), (2000, 2000), (3000, 3000)), "leikkaa itseään"),
    (((-9000, -9000), (90000, 0), (0, 9000)), "ulkopuolelle"),
    (((300, 300), (900, 300), (900, 900), (300, 900)), "pinta-ala"),          # 0,36 m²
    (((150, 202), (3000, 202), (3000, 3000), (150, 3000)), "ulkopuolelle"),   # 52 mm yli
])
def test_room_invalid(poly, word):
    s = fx.test_building()
    with pytest.raises(ToolError) as e:
        run(s, "create_room", {"name": "x", "polygon": _poly(*poly)})
    assert e.value.code == "VALIDATION_ERROR" and word in e.value.message


def test_update_room_validated():
    s = run(fx.test_building(), "create_room",
            {"name": "a", "polygon": _poly((202, 202), (3000, 202), (3000, 3000), (202, 3000))}).spec
    with pytest.raises(ToolError) as e:
        run(s, "update_room", {"room_id": "R1", "polygon": _poly((202, 202), (9000, 202), (9000, 3000))})
    assert e.value.code == "VALIDATION_ERROR"
    assert run(s, "update_room", {"room_id": "R1", "name": "b"}).spec.floors[0].rooms[0].name == "b"


def test_room_l_shape_notch():
    s = _shape("L")      # 10 × 9 m, päärunko 0…6 m, siipi x 0…5 m, y 6…9 m
    run(s, "create_room", {"name": "siipi", "polygon": _poly((300, 6500), (4700, 6500), (4700, 8700), (300, 8700))})
    with pytest.raises(ToolError) as e:   # ulottuu L:n sisänurkan ulkopuolelle
        run(s, "create_room", {"name": "x", "polygon": _poly((300, 6500), (8000, 6500), (8000, 8700), (300, 8700))})
    assert "ulkopuolelle" in e.value.message


def test_room_open_perimeter_skips_containment_only():
    s = run(fx.test_building(), "remove_wall", {"wall_id": "W1", "allow_exterior": True}).spec
    run(s, "create_room", {"name": "x", "polygon": _poly((-500, -500), (3000, -500), (3000, 3000))})
    with pytest.raises(ToolError):
        run(s, "create_room", {"name": "x", "polygon": _poly((0, 0), (5000, 5000), (5000, 0), (0, 5000))})


# ------------------------------------------------------------------ BUG-018 terassit

def test_terrace_overlap_rejected():
    s = fx.test_building()
    with pytest.raises(ToolError) as e:
        run(s, "add_terrace", {"x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 5000})
    assert e.value.code == "VALIDATION_ERROR" and "päällekkäin rakennuksen" in e.value.message
    with pytest.raises(ToolError):
        run(s, "add_terrace", {"x_mm": 0, "y_mm": -3000, "width_mm": 6000, "depth_mm": 3050})   # 50 mm sisään
    ok = run(s, "add_terrace", {"x_mm": 0, "y_mm": -3000, "width_mm": 6000, "depth_mm": 3005})  # 5 mm: toleranssi
    assert ok.spec.terraces[0].id == "T1"
    adj = run(s, "add_terrace", {"x_mm": 0, "y_mm": -3000, "width_mm": 6000, "depth_mm": 3000}).spec
    with pytest.raises(ToolError):
        run(adj, "update_terrace", {"terrace_id": "T1", "x_mm": 1000, "y_mm": 1000, "width_mm": 2000, "depth_mm": 2000})
    assert run(adj, "update_terrace", {"terrace_id": "T1", "level_mm": 200}).spec.terraces[0].level_mm == 200


def test_terrace_self_intersecting_rejected():
    s = fx.test_building()
    with pytest.raises(ToolError) as e:   # epäsymmetrinen rusetti, merkitty ala > 0
        run(s, "add_terrace", {"polygon": _poly((7000, 0), (11000, 0), (10000, 3000), (9000, -500), (7000, 2000))})
    assert "leikkaa itseään" in e.value.message


def test_terrace_in_u_courtyard_allowed_inside_wing_rejected():
    s = _shape("U")      # siivet x 0…5 m ja 9…14 m, y 6…10 m
    run(s, "add_terrace", {"x_mm": 5000, "y_mm": 6000, "width_mm": 4000, "depth_mm": 4000})
    with pytest.raises(ToolError):
        run(s, "add_terrace", {"x_mm": 4000, "y_mm": 6000, "width_mm": 5000, "depth_mm": 4000})


# ------------------------------------------------------------------ BUG-022

def test_interior_wall_across_u_courtyard_rejected():
    s = _shape("U")
    with pytest.raises(ToolError) as e:
        run(s, "add_interior_wall", {"start": {"x": 5101, "y": 8000}, "end": {"x": 8899, "y": 8000}})
    assert e.value.code == "VALIDATION_ERROR" and "ulkopuolella" in e.value.message
    with pytest.raises(ToolError):
        run(s, "add_wall", {"start": {"x": 5500, "y": 8000}, "end": {"x": 8500, "y": 8000}, "kind": "interior"})
    # päärungon väliseinä on edelleen sallittu
    out = run(s, "add_interior_wall", {"start": {"x": 7000, "y": 101}, "end": {"x": 7000, "y": 5899}})
    assert out.spec.floors[0].walls[-1].kind.value == "interior"


def test_update_wall_interior_outside_rejected():
    s = fx.test_building()
    with pytest.raises(ToolError):
        run(s, "update_wall", {"wall_id": "W5", "start": {"x": 101, "y": 9000}, "end": {"x": 5899, "y": 9000}})


# ------------------------------------------------------------------ OBS-11, determinismi, §17

def test_gable_log_volume_is_trimmed_obs11():
    m = generate_model(_shape("L"), LIB)
    gl = [lg for lg in m.logs if lg.top_cut is not None]
    assert gl
    prof = {p.id: p.width_mm for p in LIB.profiles}
    for lg in gl:
        rect = prof[lg.profile_id] * lg.height_mm * lg.length_mm / 1e9
        assert lg.volume_m3 < rect - 1e-9


def test_building17_unchanged_and_deterministic():
    s = fx.test_building()
    codes = _codes(s)
    assert not {"ROOF_NOT_GENERATED", "EXTERIOR_PERIMETER_OPEN", "FOOTPRINT_CLEARED"} & set(codes)
    a = run(s, "remove_wall", {"wall_id": "W1", "allow_exterior": True})
    b = run(s, "remove_wall", {"wall_id": "W1", "allow_exterior": True})
    assert a.spec == b.spec and a.summary == b.summary
    assert abs(polygon_area([(0, 0), (6000, 0), (6000, 8000), (0, 8000)])) / 1e6 == 48.0

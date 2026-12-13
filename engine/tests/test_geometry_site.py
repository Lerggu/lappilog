"""Schema 1.5: tontti ja sijoittelu (docs/GEOMETRY_ENGINE.md "Tontti").

Testirakennus §17 (6 000 × 8 000, ulkopinta (0,0)…(6000,8000) paikallisesti). Kaikki kaava-arvot ovat TESTIARVOJA
(käyttäjän syöttämiä), eivät todellisia määräyksiä.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from logengine import fixtures as fx
from logengine.generate import canonical_spec_json, generate_model, spec_hash
from logengine.geometry.site import (DISCLAIMER, closest_points, compass_azimuth, compass_vector, cos_sin, to_local,
                                     to_site)
from logengine.library import load_library
from logengine.model import SCHEMA_VERSION, SITE_SCHEMA_VERSION, BuildingSpec, DesignStatus, Severity
from logengine.ops import TOOLS, ToolError, apply_tool, validate_args

LIB = load_library()
GOLDEN = Path(__file__).parent / "golden" / "test_building_model.json"
BOUNDARY = [{"x": 0, "y": 0}, {"x": 20000, "y": 0}, {"x": 20000, "y": 30000}, {"x": 0, "y": 30000}]


def tool(spec: BuildingSpec, name: str, args: dict, **kw) -> BuildingSpec:
    return apply_tool(spec, name, args, library=LIB, **kw).spec


def sited(**place) -> BuildingSpec:
    s = tool(fx.test_building(), "set_site_boundary", {"points": BOUNDARY, "source": "TESTI"})
    return tool(s, "place_building", {"x_mm": 7000, "y_mm": 10000, **place})


def site_issues(m, code=None):
    return [i for i in m.issues if i.code.startswith("SITE_") and (code is None or i.code == code)]


def bres(m, bid="main"):
    return next(b for b in m.site.buildings if b.id == bid)


# ------------------------------------------------------------------ yhteensopivuus ja determinismi

def test_no_site_hash_and_model_unchanged():
    s = fx.test_building()
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert s.site is None and '"site"' not in canonical_spec_json(s)
    assert spec_hash(s, LIB) == golden["spec_hash"]
    d = generate_model(s, LIB).model_dump(mode="json")
    assert "site" not in d and d["schema_version"] == golden["schema_version"]
    assert SCHEMA_VERSION == "1.4" and SITE_SCHEMA_VERSION == "1.5"
    assert BuildingSpec(id="x", floors=[]).schema_version == "1.4"


def test_old_spec_json_without_site_loads():
    d = fx.test_building().model_dump(mode="json")
    d.pop("site")
    assert BuildingSpec.model_validate(d).site is None


def test_site_changes_hash_and_schema_version():
    s = sited()
    m = generate_model(s, LIB)
    assert m.schema_version == "1.5" and m.site is not None
    assert spec_hash(s, LIB) != spec_hash(fx.test_building(), LIB)
    # hirret eivät muutu sijoittelusta
    base = generate_model(fx.test_building(), LIB)
    assert [l.model_dump() for l in m.logs] == [l.model_dump() for l in base.logs]
    assert m.production_blocked == base.production_blocked


def test_deterministic_json():
    s = tool(sited(rotation_deg=33.3), "add_site_building",
             {"name": "Sauna", "kind": "sauna", "width_mm": 4000, "depth_mm": 3000, "x_mm": 15000, "y_mm": 25000,
              "rotation_deg": 12})
    a = generate_model(s, LIB).model_dump_json()
    b = generate_model(BuildingSpec.model_validate(json.loads(s.model_dump_json())), LIB).model_dump_json()
    assert a == b
    assert spec_hash(s, LIB) == spec_hash(BuildingSpec.model_validate_json(s.model_dump_json()), LIB)


def test_empty_site_object_is_v15():
    s = tool(fx.test_building(), "set_north", {"north_deg": 10})
    m = generate_model(s, LIB)
    assert m.schema_version == "1.5" and m.site.north_deg == 10
    assert site_issues(m, "SITE_BOUNDARY_MISSING") and site_issues(m, "SITE_NOT_COMPLIANCE_CHECK")


# ------------------------------------------------------------------ muunnokset ja ilmansuunnat

def test_rotation_exact_and_roundtrip():
    assert cos_sin(90) == (0.0, 1.0) and cos_sin(450) == (0.0, 1.0) and cos_sin(180) == (-1.0, 0.0)
    assert to_site((6000, 0), 100, 200, 90) == (100.0, 6200.0)
    for deg in (0, 17.5, 90, 123.4, 270, 359.9):
        p = to_site((1234.5, -987.6), 5000, -300, deg)
        q = to_local(p, 5000, -300, deg)
        assert math.isclose(q[0], 1234.5, abs_tol=1e-9) and math.isclose(q[1], -987.6, abs_tol=1e-9)


def test_compass():
    assert compass_azimuth(0, 1, 0) == 0 and compass_azimuth(1, 0, 0) == 90
    # pohjoinen 30° myötäpäivään +y:stä → +y-akseli osoittaa 330°:een
    assert math.isclose(compass_azimuth(0, 1, 30), 330)
    vx, vy = compass_vector(0, 30)
    assert math.isclose(compass_azimuth(vx, vy, 30), 0, abs_tol=1e-6) or math.isclose(compass_azimuth(vx, vy, 30), 360)


def test_main_polygon_rotated_90():
    m = generate_model(sited(rotation_deg=90), LIB)
    poly = [(p.x, p.y) for p in bres(m).polygon]
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    # 6000 (x) × 8000 (y) kierrettynä 90° vastapäivään origon (7000, 10000) ympäri → x -1000…7000, y 10000…16000
    assert (min(xs), max(xs), min(ys), max(ys)) == (-1000.0, 7000.0, 10000.0, 16000.0)
    assert bres(m).footprint_area_m2 == 48.0
    assert bres(m).inside_boundary is False
    assert site_issues(m, "SITE_BUILDING_OUTSIDE_BOUNDARY")


def test_closest_points_parallel_boxes():
    a = [(0, 0), (1000, 0), (1000, 1000), (0, 1000)]
    b = [(3000, 200), (4000, 200), (4000, 800), (3000, 800)]
    d, p, q = closest_points(a, b)
    assert d == 2000 and p[0] == 1000 and q[0] == 3000


# ------------------------------------------------------------------ tarkistukset

def test_inside_boundary_and_distance():
    m = generate_model(sited(), LIB)
    b = bres(m)
    assert b.inside_boundary is True and b.boundary_distance.distance_mm == 7000.0
    assert m.site.boundary_area_m2 == 600.0 and m.site.boundary_valid is True
    assert not site_issues(m, "SITE_BUILDING_OUTSIDE_BOUNDARY")


def test_min_boundary_distance_only_when_user_given():
    s = tool(sited(), "place_building", {"x_mm": 2000})
    m = generate_model(s, LIB)
    assert not site_issues(m, "SITE_BOUNDARY_DISTANCE_BELOW_MIN")          # ei käyttäjän rajaa → ei tarkistusta
    assert site_issues(m, "SITE_RULES_MISSING")
    s = tool(s, "set_site_rules", {"min_boundary_distance_mm": 4000, "source": "TESTIARVO"})
    iss = site_issues(generate_model(s, LIB), "SITE_BOUNDARY_DISTANCE_BELOW_MIN")
    assert len(iss) == 1 and iss[0].severity == Severity.warning and "2000 mm" in iss[0].message
    s = tool(s, "place_building", {"x_mm": 4000})
    assert not site_issues(generate_model(s, LIB), "SITE_BOUNDARY_DISTANCE_BELOW_MIN")


def test_building_area():
    s = tool(sited(), "set_building_area", {"areas": [{"polygon": [{"x": 6000, "y": 9000}, {"x": 14000, "y": 9000},
                                                                   {"x": 14000, "y": 19000}, {"x": 6000, "y": 19000}],
                                                       "label": "TESTI-ala"}]})
    assert s.site.building_areas[0].id == "BA1"
    m = generate_model(s, LIB)
    assert bres(m).inside_building_area is True and not site_issues(m, "SITE_BUILDING_OUTSIDE_BUILDING_AREA")
    m = generate_model(tool(s, "place_building", {"x_mm": 9000}), LIB)
    assert bres(m).inside_building_area is False and site_issues(m, "SITE_BUILDING_OUTSIDE_BUILDING_AREA")


def test_buildings_distance_fire_and_overlap():
    s = tool(sited(), "add_site_building", {"name": "Sauna", "kind": "sauna", "width_mm": 4000, "depth_mm": 3000,
                                            "x_mm": 16000, "y_mm": 10000})
    m = generate_model(s, LIB)
    d = m.site.distances[0]
    assert (d.from_id, d.to_id, d.distance_mm, d.overlaps) == ("main", "SB1", 3000.0, False)
    assert not site_issues(m, "SITE_FIRE_DISTANCE_BELOW_USER_VALUE")      # ohjelma ei keksi paloetäisyyttä
    s2 = tool(s, "set_site_rules", {"min_building_distance_mm": 4000, "fire_distance_mm": 8000})
    m2 = generate_model(s2, LIB)
    assert site_issues(m2, "SITE_BUILDING_DISTANCE_BELOW_MIN") and site_issues(m2, "SITE_FIRE_DISTANCE_BELOW_USER_VALUE")
    m3 = generate_model(tool(s2, "place_building", {"building_id": "SB1", "x_mm": 12000}), LIB)
    assert m3.site.distances[0].overlaps and site_issues(m3, "SITE_BUILDINGS_OVERLAP")


def test_floor_area_vs_rights_and_floors_height():
    s = tool(sited(), "add_site_building", {"name": "Talli", "kind": "garage", "width_mm": 5000, "depth_mm": 4000,
                                            "x_mm": 2000, "y_mm": 22000, "floors": 2, "height_mm": 7000})
    m = generate_model(s, LIB)
    assert m.site.floor_area_total_m2 == 48.0 + 40.0 and m.site.floor_area_status.value == "simulated"
    assert site_issues(m, "SITE_FLOOR_AREA_PRELIMINARY")
    s = tool(s, "set_site_rules", {"building_rights_m2": 80, "building_rights_source": "TESTI", "max_floors": 1,
                                   "max_height_mm": 6000})
    m = generate_model(s, LIB)
    assert m.site.building_rights_used_pct == 110.0 and site_issues(m, "SITE_FLOOR_AREA_EXCEEDS_RIGHTS")
    assert [i.entity_id for i in site_issues(m, "SITE_MAX_FLOORS_EXCEEDED")] == ["SB1"]
    assert [i.entity_id for i in site_issues(m, "SITE_HEIGHT_EXCEEDS_LIMIT")] == ["SB1"]   # päärakennus ~4,2 m
    s = tool(s, "set_site_rules", {"building_rights_m2": None, "max_floors": None, "max_height_mm": None})
    m = generate_model(s, LIB)
    assert m.site.building_rights_m2 is None and not site_issues(m, "SITE_FLOOR_AREA_EXCEEDS_RIGHTS")


def test_terrain_slope_and_points():
    s = tool(sited(), "set_terrain", {"slope_pct": 10, "slope_direction_deg": 90})   # laskee itään
    b = bres(generate_model(s, LIB))
    assert math.isclose(b.terrain_max_z_mm - b.terrain_min_z_mm, 600.0, abs_tol=0.11)   # 6 m × 10 %
    s = tool(s, "set_terrain", {"points": [{"x": 0, "y": 0, "z_mm": 0}, {"x": 20000, "y": 0, "z_mm": 1000}]})
    m = generate_model(s, LIB)
    assert site_issues(m, "SITE_TERRAIN_HEIGHT_DIFFERENCE")
    with pytest.raises(ToolError):
        tool(fx.test_building(), "set_terrain", {"slope_pct": 5})
    assert tool(s, "set_terrain", {"clear": True}).site.terrain is None


def test_all_site_issues_carry_disclaimer():
    s = tool(sited(), "set_site_rules", {"building_rights_m2": 10, "min_boundary_distance_mm": 50000})
    m = generate_model(s, LIB)
    assert m.site.disclaimer == DISCLAIMER
    for i in site_issues(m):
        assert "ei määräystenmukaisuustarkastus" in i.message.lower(), i.code
        assert i.severity in (Severity.warning, Severity.info)       # ei koskaan estä tuotantoa eikä generointia


def test_invalid_boundary_in_spec_is_warning():
    s = sited()
    bad = s.model_copy(deep=True)
    bad.site.boundary = [bad.site.boundary[0], bad.site.boundary[2], bad.site.boundary[1], bad.site.boundary[3]]
    m = generate_model(bad, LIB)
    assert site_issues(m, "SITE_BOUNDARY_INVALID") and m.site.boundary_valid is False
    assert bres(m).inside_boundary is None


# ------------------------------------------------------------------ työkalut

def test_tool_validation_errors():
    with pytest.raises(ToolError) as e:      # itseään leikkaava
        tool(fx.test_building(), "set_site_boundary", {"points": [{"x": 0, "y": 0}, {"x": 10, "y": 10},
                                                                   {"x": 10, "y": 0}, {"x": 0, "y": 10}]})
    assert e.value.code == "VALIDATION_ERROR"
    for args in ({"points": [{"x": 0, "y": 0}, {"x": 1e9, "y": 0}, {"x": 0, "y": 1}]}, {"points": "x"}):
        with pytest.raises(ToolError):
            tool(fx.test_building(), "set_site_boundary", args)
    with pytest.raises(ToolError) as e:
        tool(fx.test_building(), "place_building", {"building_id": "SB9", "x_mm": 1})
    assert e.value.code == "NOT_FOUND"
    with pytest.raises(ToolError):
        tool(fx.test_building(), "place_building", {})
    with pytest.raises(ToolError):
        tool(fx.test_building(), "set_north", {"north_deg": 360})
    with pytest.raises(ToolError):
        tool(fx.test_building(), "set_site_rules", {})
    with pytest.raises(ToolError):
        tool(fx.test_building(), "add_site_building", {"name": "x"})
    with pytest.raises(ToolError):
        tool(fx.test_building(), "add_site_building", {"name": "x", "width_mm": 3000, "depth_mm": 3000,
                                                       "outline": BOUNDARY})
    with pytest.raises(ToolError):
        validate_args("set_site_rules", {"building_rights_m2": -5})


def test_ids_unique_and_limits():
    s = sited()
    s = tool(s, "add_site_building", {"name": "A", "width_mm": 3000, "depth_mm": 3000})
    s = tool(s, "add_site_building", {"name": "B", "width_mm": 3000, "depth_mm": 3000})
    assert [b.id for b in s.site.buildings] == ["SB1", "SB2"]
    with pytest.raises(ToolError):
        tool(s, "add_site_building", {"id": "W1", "name": "C", "width_mm": 3000, "depth_mm": 3000})
    with pytest.raises(ToolError):
        tool(s, "add_site_building", {"id": "SB1", "name": "C", "width_mm": 3000, "depth_mm": 3000})
    for i in range(18):
        s = tool(s, "add_site_building", {"name": f"X{i}", "width_mm": 1000, "depth_mm": 1000})
    with pytest.raises(ToolError):
        tool(s, "add_site_building", {"name": "liikaa", "width_mm": 1000, "depth_mm": 1000})


def test_update_remove_and_rotation_normalized():
    s = tool(sited(), "add_site_building", {"name": "A", "width_mm": 3000, "depth_mm": 3000, "rotation_deg": -90})
    assert s.site.buildings[0].rotation_deg == 270
    s = tool(s, "update_site_building", {"building_id": "SB1", "width_mm": 5000, "floors": 2, "name": "Talli"})
    b = s.site.buildings[0]
    assert (b.name, b.floors, max(p.x for p in b.outline), max(p.y for p in b.outline)) == ("Talli", 2, 5000, 3000)
    out = apply_tool(s, "remove_site_building", {"building_id": "SB1"}, library=LIB)
    assert out.spec.site.buildings == [] and out.changed_paths == ["site.buildings[SB1]"]


def test_locked_placement_requires_confirm():
    s = tool(sited(), "set_lock", {"target": "field", "path": "site.placement"})
    with pytest.raises(ToolError) as e:
        tool(s, "place_building", {"x_mm": 1000})
    assert e.value.code == "LOCKED_FIELD"
    assert tool(s, "place_building", {"x_mm": 1000}, confirm_locked=True).site.placement.x_mm == 1000
    # muu tontin muutos ei ole lukittu
    tool(s, "set_north", {"north_deg": 5})


def test_site_survives_building_tools():
    s = sited()
    s = tool(s, "create_building", {"width_mm": 7000, "depth_mm": 9000})
    assert s.site is not None and s.site.placement.x_mm == 7000
    s = tool(s, "create_from_template", {"template_id": "aitta"}, confirm_locked=True)
    assert s.site is not None and s.site.boundary


def test_rules_null_and_absent_semantics():
    s = tool(sited(), "set_site_rules", {"min_boundary_distance_mm": 4000, "notes": "TESTI: kaavamääräys"})
    s = tool(s, "set_site_rules", {"max_floors": 2})
    r = s.site.rules
    assert (r.min_boundary_distance_mm, r.max_floors, r.notes, r.status.value) == (4000, 2, "TESTI: kaavamääräys",
                                                                                   "user_entered")
    s = tool(s, "set_site_rules", {"notes": None})
    assert s.site.rules.notes is None and s.site.rules.max_floors == 2


def test_tool_schemas_registered():
    for n in ("set_site_boundary", "set_north", "set_building_area", "set_site_rules", "set_terrain", "place_building",
              "add_site_building", "update_site_building", "remove_site_building"):
        assert TOOLS[n].kind == "mutate" and TOOLS[n].input_schema["additionalProperties"] is False


def test_status_reset_on_site_change():
    s = sited().model_copy(update={"status": DesignStatus.customer_approved})
    out = apply_tool(s, "place_building", {"x_mm": 7500}, library=LIB)
    assert out.spec.status.value == "draft" and "status" in out.changed_paths

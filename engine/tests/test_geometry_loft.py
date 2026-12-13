"""Parvi, 1,5-kerros (polviseinä), päätykolmion aukot ja katettu terassi (schema 1.6, logengine/loft.py).

Testirakennus CLAUDE.md §17 (6 000 × 8 000, harja y-suunnassa 30°, ulkoseinä 202 × 260, simuloitu nousukorkeus
250 mm). Kaikki arvot ovat luonnosta; testit varmistavat geometrian, determinismin, taaksepäin yhteensopivuuden ja
työkalujen palvelinvalidoinnin.
"""
from __future__ import annotations

import json
import math

import pytest

from logengine import fixtures as fx
from logengine.costs.calc import calculate_costs, load_pricing
from logengine.generate import canonical_spec_json, generate_model, spec_hash
from logengine.library import load_library
from logengine.loft import DEFAULT_LOFT_PARAMS, uses_loft
from logengine.model import (BuildingSpec, Loft, LoftAccess, Opening, OpeningKind, Point2, Terrace, TerraceRoof)
from logengine.ops import TOOLS, ToolError, apply_tool
from logengine.optimize import optimize_cutting

LIB = load_library("vaara")
TAN30 = math.tan(math.radians(30))
COS30 = math.cos(math.radians(30))


def base() -> BuildingSpec:
    return fx.test_building()


def tool(spec: BuildingSpec, name: str, args: dict, **kw) -> BuildingSpec:
    return apply_tool(spec, name, args, library=LIB, **kw).spec


def south_terrace(roof: TerraceRoof | None = None, tid: str = "T1") -> Terrace:
    return Terrace(id=tid, polygon=[Point2(x=0, y=-2500), Point2(x=6000, y=-2500), Point2(x=6000, y=0),
                                    Point2(x=0, y=0)], roof=roof)


def east_terrace(roof: TerraceRoof | None = None, tid: str = "T2") -> Terrace:
    return Terrace(id=tid, polygon=[Point2(x=6000, y=1000), Point2(x=8500, y=1000), Point2(x=8500, y=7000),
                                    Point2(x=6000, y=7000)], roof=roof)


# ------------------------------------------------------------------ taaksepäin yhteensopivuus

def test_spec_without_16_fields_unchanged():
    s = base()
    s.terraces = [south_terrace()]
    assert not uses_loft(s)
    canon = json.loads(canonical_spec_json(s))
    assert "loft" not in canon and "knee_wall_mm" not in canon and "roof" not in canon["terraces"][0]
    m = generate_model(s, LIB)
    assert m.schema_version != "1.6"
    d = m.model_dump(mode="json")
    assert "loft" not in d and "terrace_roofs" not in d
    # sama hash kuin speksillä, jossa kenttiä ei ole lainkaan (vanha JSON)
    raw = json.loads(s.model_dump_json())
    for k in ("loft", "knee_wall_mm"):
        raw.pop(k)
    raw["terraces"][0].pop("roof")
    assert spec_hash(BuildingSpec.model_validate(raw), LIB) == spec_hash(s, LIB)


def test_gable_opening_rejected_without_loft():
    s = base()
    s.floors[0].openings.append(Opening(id="G1", wall_id="W1", kind=OpeningKind.window, offset_mm=2400,
                                        width_mm=800, height_mm=800, sill_mm=2800))
    m = generate_model(s, LIB)
    assert any(i.code == "OPENING_ABOVE_WALL_TOP" and i.entity_id == "G1" for i in m.issues)


# ------------------------------------------------------------------ polviseinä

def test_knee_wall_raises_exterior_walls_only():
    s0 = generate_model(base(), LIB)
    s = base()
    s.knee_wall_mm = 800
    m = generate_model(s, LIB)
    assert m.schema_version == "1.6"
    top = {w.wall_id: w.top_z_mm for w in m.walls}
    top0 = {w.wall_id: w.top_z_mm for w in s0.walls}
    # 2600 + 800 = 3400 → 14 × 250 = 3500 (simuloitu nousukorkeus); väliseinä ennallaan
    assert all(top[w] == 3500.0 for w in ("W1", "W2", "W3", "W4"))
    assert top["W5"] == top0["W5"]
    assert m.roof.base_z_mm == 3500.0 and m.roof.ridge_z_mm > s0.roof.ridge_z_mm
    assert len(m.logs) > len(s0.logs)
    assert any(i.code == "KNEE_WALL" for i in m.issues)


# ------------------------------------------------------------------ parvi

def loft_spec(knee: float | None = 800) -> BuildingSpec:
    s = base()
    s.knee_wall_mm = knee
    s.loft = Loft(side="start", depth_mm=3000,
                  access=LoftAccess(kind="ladder", x_mm=3000, y_mm=3202 + 600, size_x_mm=600, size_y_mm=1200))
    return s


def test_loft_geometry_and_clear_height_zones_analytic():
    m = generate_model(loft_spec(), LIB)
    L = m.loft
    assert L.region[0].x == 5798.0 and {p.y for p in L.region} == {202.0, 3202.0}
    assert L.open_edges == ["+y"]
    assert L.ground_storey_top_z_mm == 2500.0 and L.joist_top_z_mm == 2500.0
    assert L.floor_z_mm == 2500.0 + DEFAULT_LOFT_PARAMS.floor_build_up_mm
    assert L.wall_top_z_mm == 3500.0 and L.knee_height_above_floor_mm == 3500.0 - L.floor_z_mm
    # vapaa korkeus h(d) = T + d·tan30 − rb/cos30 − lattia, d = etäisyys räystässeinän ulkopinnasta
    rb = DEFAULT_LOFT_PARAMS.roof_build_up_mm / COS30
    for zone in L.zones:
        d_min = (zone.min_clear_height_mm + L.floor_z_mm + rb - 3500.0) / TAN30
        width = max(0.0, 2 * (3000.0 - max(d_min, 202.0)))
        assert zone.area_m2 == pytest.approx(width * 3000.0 / 1e6, abs=0.002)
    assert L.usable_area_m2 == L.zones[0].area_m2 and L.full_height_area_m2 == L.zones[1].area_m2
    assert L.clear_height_max_mm == pytest.approx(3500.0 + 3000 * TAN30 - rb - L.floor_z_mm, abs=0.1)
    assert L.gross_area_m2 == pytest.approx(5.596 * 3.0, abs=1e-3)


def test_loft_without_knee_wall_low_headroom_warning():
    m = generate_model(loft_spec(knee=None), LIB)
    assert m.loft.usable_area_m2 == 0.0
    assert any(i.code == "LOFT_LOW_HEADROOM" for i in m.issues)


def test_loft_railing_gap_and_members():
    m = generate_model(loft_spec(), LIB)
    L = m.loft
    assert [r.length_mm for r in L.railings] == [2498.0, 2498.0]       # 5596 − 600 tikkaiden aukko
    assert L.access.railing_gap_mm == 600.0 and L.access.hole is None
    loft_members = [x for x in m.structure.members if x.source == "loft"]
    joists = [x for x in loft_members if x.kind == "floor_joist"]
    assert joists and all(x.section_id == "c24-48x223" for x in joists)       # rakennekirjaston oletus (joists)
    j = joists[0]
    # vasa räystässeinästä toiseen (x), tukipituus 100 mm kummassakin päässä, yläpinta välipohjan tasossa
    assert j.start.x == 102.0 and j.end.x == 5898.0 and j.start.z == 2500.0 - 223 / 2
    assert sum(1 for x in loft_members if x.kind == "railing") == 2
    keys = {mt.key for mt in m.structure.materials}
    assert {"loft:sawn:c24-48x223", "loft:misc:loft_flooring", "loft:misc:loft_railing"} <= keys
    assert any(s.target == "L1:floor_joist" and s.result == "not_checked" for s in m.structure.sizing)
    codes = {i.code for i in m.issues}
    assert {"LOFT_JOIST_POCKETS_NOT_MACHINED", "STRUCTURE_SIZING_REQUIRED", "LOFT_GEOMETRY_SIMULATED"} <= codes
    assert m.production_blocked


def test_stair_hole_trimmers_headers_and_area():
    s = loft_spec()
    s.loft = s.loft.model_copy(update={"side": "full", "depth_mm": None, "kind": "half_storey",
                                       "access": LoftAccess(kind="stair", x_mm=1500, y_mm=1600, size_x_mm=1000,
                                                            size_y_mm=2400)})
    m = generate_model(s, LIB)
    L = m.loft
    assert L.open_edges == [] and L.railings == []
    assert L.access.hole_area_m2 == 2.4
    assert L.gross_area_m2 == pytest.approx(5.596 * 7.596 - 2.4, abs=1e-3)
    kinds = [x.kind for x in m.structure.members if x.source == "loft"]
    assert kinds.count("trimmer") == 2 and kinds.count("header") == 2
    # aukon kohdalla ei kokonaisia vasoja (u = y aukon alueella 400…2800)
    for x in m.structure.members:
        if x.kind == "floor_joist" and 400 < x.start.y < 2800:
            assert not (x.start.x < 1000 and x.end.x > 2000)


def test_loft_determinism_and_ids():
    a = generate_model(loft_spec(), LIB).model_dump_json()
    b = generate_model(loft_spec(), LIB).model_dump_json()
    assert a == b
    ids = [x.id for x in generate_model(loft_spec(), LIB).structure.members]
    assert len(ids) == len(set(ids)) and "LF-L1-J01" in ids and "LF-L1-RL1" in ids


def test_gable_window_with_loft_cuts_gable_logs():
    s = loft_spec(knee=None)
    s.roof.pitch_deg = 38
    s.floors[0].openings.append(Opening(id="G1", wall_id="W1", kind=OpeningKind.window, offset_mm=2500,
                                        width_mm=800, height_mm=700, sill_mm=2900))
    m = generate_model(s, LIB)
    assert any(i.code == "OPENING_IN_GABLE" and i.entity_id == "G1" for i in m.issues)
    assert not any(i.severity.value == "error" for i in m.issues)
    cut = [lg for lg in m.logs if lg.wall_id == "W1" and lg.top_cut is not None
           and any(op.params.get("opening_id") == "G1" for op in lg.machining)]
    assert cut and min(lg.origin.z for lg in cut) >= 2500.0
    # liian korkea: aukon yläpuolelle ei jää kertaa → virhe
    s.floors[0].openings[-1] = s.floors[0].openings[-1].model_copy(update={"sill_mm": 4200})
    assert any(i.code == "OPENING_ABOVE_WALL_TOP" and i.entity_id == "G1" for i in generate_model(s, LIB).issues)


# ------------------------------------------------------------------ katettu terassi

def test_shed_terrace_roof_on_gable_side():
    s = base()
    s.terraces = [south_terrace(TerraceRoof(type="shed"))]
    m = generate_model(s, LIB)
    r = m.terrace_roofs[0]
    assert r.attached_side == "+y" and r.attached_wall_ids == ["W1"]
    assert r.pitch_deg == 14.0 and r.pitch_status.value == "simulated"
    # korkea reuna seinän pinnassa (päätyseinä: seinän yläpinta 2 500), räystäs 300 mm terassin ulkopuolella
    assert r.high_z_mm == 2500.0
    assert r.eave_z_mm == pytest.approx(2500.0 - 2800 * math.tan(math.radians(14)), abs=0.1)
    assert r.area_m2 == pytest.approx(6.6 * 2.8 / math.cos(math.radians(14)), abs=0.002)
    mem = [x for x in m.structure.members if x.source == "terrace_roof"]
    assert sum(1 for x in mem if x.kind == "column") == r.posts == 4
    assert any(x.id == "TR-T1-LG" for x in mem)                   # seinäpalkki
    assert r.clear_height_mm is not None and r.clear_height_mm < 2000
    assert any(i.code == "TERRACE_ROOF_LOW_CLEARANCE" for i in m.issues)


def test_extension_on_eave_side_and_rejected_on_gable_side():
    s = base()
    s.terraces = [east_terrace()]
    s = tool(s, "set_terrace_roof", {"terrace_id": "T2", "type": "extension"})
    m = generate_model(s, LIB)
    r = m.terrace_roofs[0]
    assert r.type == "extension" and r.attached_side == "-x" and r.pitch_deg == 30.0
    pl = r.planes[0]
    xs = sorted({p.x for p in pl.polygon})
    assert xs == [6500.0, 8800.0]                                # päärakennuksen räystäästä terassin räystääseen
    z_at = {p.x: p.z for p in pl.polygon}
    assert z_at[6500.0] == pytest.approx(m.roof.eave_z_mm, abs=0.1)   # jatkuu samassa tasossa
    s2 = base()
    s2.terraces = [south_terrace()]
    with pytest.raises(ToolError) as e:
        tool(s2, "set_terrace_roof", {"terrace_id": "T1", "type": "extension"})
    assert e.value.code == "VALIDATION_ERROR"


def test_gable_and_freestanding_terrace_roof():
    s = base()
    s.terraces = [south_terrace(TerraceRoof(type="gable")),
                  Terrace(id="T3", polygon=[Point2(x=10000, y=0), Point2(x=13000, y=0), Point2(x=13000, y=2000),
                                            Point2(x=10000, y=2000)], roof=TerraceRoof(type="shed", pitch_deg=10))]
    m = generate_model(s, LIB)
    g, f = m.terrace_roofs
    assert g.type == "gable" and len(g.planes) == 2 and any(ln.kind == "ridge" for ln in g.lines)
    assert g.high_z_mm == pytest.approx(2500.0 + 3000 * TAN30, abs=0.1)
    assert f.attached_side is None and f.pitch_status.value == "user_entered"
    assert any(i.code == "TERRACE_ROOF_FREESTANDING" for i in m.issues)
    ids = [x.id for x in m.structure.members]
    assert len(ids) == len(set(ids))
    assert any(x.id == "TR-T1-RB" and x.kind == "ridge_beam" for x in m.structure.members)
    assert sum(1 for x in m.structure.members if x.id.startswith("TR-T3-") and x.kind == "column") >= 4


def test_terrace_roof_and_loft_costs_example_prices():
    s = loft_spec()
    s.terraces = [south_terrace(TerraceRoof(type="shed"))]
    m = generate_model(s, LIB)
    plan = optimize_cutting(m.logs, LIB, time_limit_s=1)
    c = calculate_costs(m.logs, plan, load_pricing(), library=LIB, spec=s, model=m)
    cats = {ln.category for ln in c.internal_lines}
    assert {"loft_structure", "terrace_roof"} <= cats
    cover = [ln for ln in c.internal_lines if "katoksen kate" in ln.description]
    assert cover and cover[0].is_example_price and cover[0].unit_price_eur == 42.0
    floor = [ln for ln in c.internal_lines if "lattia" in ln.description and ln.category == "loft_structure"]
    assert floor and floor[0].is_example_price
    # organisaation hinnasto ilman misc-rivejä → tiedoston esimerkkirivi merkittynä
    pr = load_pricing()
    pr["structure"] = {k: v for k, v in pr["structure"].items() if k != "misc"}
    c2 = calculate_costs(m.logs, plan, pr, library=LIB, spec=s, model=m)
    rail = [ln for ln in c2.internal_lines if "kaide" in ln.description]
    assert rail and rail[0].is_example_price and "ESIMERKKI-oletushinta" in rail[0].description


# ------------------------------------------------------------------ työkalut

def test_tools_registered_with_schema():
    for n in ("set_loft", "remove_loft", "set_knee_wall", "set_terrace_roof"):
        assert TOOLS[n].kind == "mutate" and TOOLS[n].input_schema["additionalProperties"] is False


def test_set_loft_tool_defaults_and_validation():
    s = tool(base(), "set_loft", {})
    assert s.loft.kind == "loft" and s.loft.side == "start" and s.loft.depth_mm == 3000.0
    assert s.loft.access.kind == "ladder"
    s = tool(s, "set_loft", {"kind": "half_storey"})
    assert s.loft.side == "full" and s.loft.depth_mm is None and s.loft.access is not None
    for bad in ({"side": "start", "depth_mm": 9000}, {"depth_mm": 2000},
                {"joist_section": "gl30c-140x140"}, {"rooms": [{"name": "X", "polygon": [
                    {"x": 0, "y": 0}, {"x": 9000, "y": 0}, {"x": 9000, "y": 9000}]}]}):
        with pytest.raises(ToolError) as e:
            tool(s, "set_loft", bad)
        assert e.value.code == "VALIDATION_ERROR"
    s = tool(s, "set_loft", {"rooms": [{"name": "Makuuhuone", "function": "makuuhuone", "polygon": [
        {"x": 202, "y": 202}, {"x": 5798, "y": 202}, {"x": 5798, "y": 3500}, {"x": 202, "y": 3500}]}]})
    m = generate_model(s, LIB)
    assert m.loft.rooms[0].room_id == "LR1" and m.loft.rooms[0].area_m2 == pytest.approx(5.596 * 3.298, abs=1e-3)
    s = tool(s, "remove_loft", {})
    assert s.loft is None
    with pytest.raises(ToolError) as e:
        tool(s, "remove_loft", {})
    assert e.value.code == "NOT_FOUND"


def test_knee_wall_tool_and_locks():
    s = tool(base(), "set_knee_wall", {"knee_wall_mm": 600})
    assert s.knee_wall_mm == 600.0
    s = tool(s, "set_knee_wall", {"knee_wall_mm": 0})
    assert s.knee_wall_mm is None
    with pytest.raises(ToolError):
        tool(s, "set_knee_wall", {"knee_wall_mm": 5000})
    s = tool(s, "set_loft", {})
    s = tool(s, "set_lock", {"target": "field", "path": "loft"})
    with pytest.raises(ToolError) as e:
        tool(s, "set_loft", {"depth_mm": 2000})
    assert e.value.code == "LOCKED_FIELD"
    assert tool(s, "set_loft", {"depth_mm": 2000}, confirm_locked=True).loft.depth_mm == 2000.0
    s = s.model_copy(update={"terraces": [south_terrace(TerraceRoof(type="shed", locked=True))]})
    with pytest.raises(ToolError) as e:
        tool(s, "set_terrace_roof", {"terrace_id": "T1", "type": "none"})
    assert e.value.code == "LOCKED_FIELD"


def test_set_terrace_roof_tool_errors():
    s = base()
    s.terraces = [south_terrace()]
    with pytest.raises(ToolError) as e:
        tool(s, "set_terrace_roof", {"terrace_id": "T1", "type": "none"})
    assert e.value.code == "NOT_FOUND"
    with pytest.raises(ToolError) as e:
        tool(s, "set_terrace_roof", {"terrace_id": "T1", "type": "shed", "post_section": "c24-48x98"})
    assert e.value.code == "VALIDATION_ERROR"
    with pytest.raises(ToolError) as e:
        tool(s, "set_terrace_roof", {"terrace_id": "T9", "type": "shed"})
    assert e.value.code == "NOT_FOUND"
    s = tool(s, "set_terrace_roof", {"terrace_id": "T1", "type": "gable", "pitch_deg": 25, "overhang_mm": 400})
    assert s.terraces[0].roof.pitch_deg == 25 and s.terraces[0].roof.overhang_mm == 400
    s = tool(s, "update_terrace", {"terrace_id": "T1", "level_mm": 200})
    assert s.terraces[0].roof is not None                         # katos säilyy terassin muutoksessa
    s = tool(s, "create_building", {"width_mm": 6000, "depth_mm": 8000})
    assert s.terraces == [] and s.loft is None


# ------------------------------------------------------------------ pohjamalli

def test_villa_template_has_loft_and_options():
    s = tool(BuildingSpec(id="v", floors=[]), "create_from_template", {"template_id": "hirsihuvila-parvi"})
    assert s.loft is not None and s.loft.side == "end" and s.loft.access.kind == "ladder"
    m = generate_model(s, LIB)
    assert m.loft.usable_area_m2 > 0 and m.loft.railings
    s2 = tool(BuildingSpec(id="v", floors=[]), "create_from_template",
              {"template_id": "hirsihuvila-parvi", "loft": "no", "knee_wall_mm": 800, "terrace_roof": "extension"})
    assert s2.loft is None and s2.knee_wall_mm == 800.0 and s2.terraces[0].roof.type == "extension"
    s3 = tool(BuildingSpec(id="v", floors=[]), "create_from_template",
              {"template_id": "hirsihuvila-parvi", "size": "L", "knee_wall_mm": 800})
    m3 = generate_model(s3, LIB)
    assert any(o.id == "O8" for o in s3.floors[0].openings)            # parven päätyikkuna mahtuu
    assert m3.loft.usable_area_m2 > m.loft.usable_area_m2


def test_terrace_roof_param_on_other_templates_defaults_none():
    s = tool(BuildingSpec(id="v", floors=[]), "create_from_template", {"template_id": "vierasmaja"})
    assert all(t.roof is None for t in s.terraces) and not uses_loft(s)

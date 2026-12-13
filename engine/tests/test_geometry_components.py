"""Komponentit (schema 1.2): kirjaston lataus, aukkotuotteet, vuorilaudat, kalusteet, tarkistukset, kustannukset.

Testikirjasto: tests/fixtures/components/ (TESTIDATA, ei oikeita tuotteita).
"""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import pytest

from logengine import fixtures as fx
from logengine.components import find_component, list_components, load_components
from logengine.costs import calculate_costs, load_pricing
from logengine.costs.calc import component_cost_lines
from logengine.generate import canonical_spec_json, generate_model, spec_hash
from logengine.library import load_library
from logengine.model import (LEGACY_SCHEMA_VERSION, SCHEMA_VERSION, BuildingSpec, CostBreakdown, Fixture,
                             GeneratedModel, Point2, RoofType, Room, Severity)
from logengine.optimize import optimize_cutting
from logengine.validate import validate_spec

FIX = Path(__file__).parent / "fixtures" / "components"
LIB = load_library(components_dir=FIX)
GOLDEN = Path(__file__).parent / "golden" / "test_building_model.json"


def sauna_spec(*, fixtures: list[Fixture] | None = None, products: bool = True) -> BuildingSpec:
    """§17-testirakennus + sauna R1 (2,5 × 2,5 m lounaisnurkassa), puukiuas, savupiippu ja laude."""
    s = fx.test_building()
    f = s.floors[0]
    f.rooms = [Room(id="R1", name="Sauna", function="sauna",
                    polygon=[Point2(x=202, y=202), Point2(x=2702, y=202), Point2(x=2702, y=2702),
                             Point2(x=202, y=2702)])]
    if products:
        ops = []
        for o in f.openings:
            if o.id == "O1":
                o = o.model_copy(update={"product_ref": "TEST-WIN-1200", "trim_exterior_ref": "TEST-TRIM-EXT",
                                         "trim_interior_ref": "TEST-TRIM-INT"})
            elif o.id == "D1":
                o = o.model_copy(update={"product_ref": "TEST-DOOR-EXT"})
            ops.append(o)
        f.openings = ops
    f.fixtures = fixtures if fixtures is not None else [
        Fixture(id="FX1", kind="sauna_heater", product_ref="TEST-HEAT-WOOD", x_mm=702, y_mm=800, rotation_deg=90),
        Fixture(id="FX2", kind="chimney", product_ref="TEST-CHIM-STEEL", x_mm=702, y_mm=1300),
        Fixture(id="FX3", kind="sauna_bench", product_ref="TEST-BENCH-STRAIGHT", x_mm=1600, y_mm=2200,
                params={"length_mm": 1500}),
    ]
    return BuildingSpec.model_validate(s.model_dump(mode="json"))


def with_fixtures(*fxs: Fixture, products: bool = False) -> BuildingSpec:
    return sauna_spec(fixtures=list(fxs), products=products)


def heater(**kw) -> Fixture:
    d = dict(id="FX1", kind="sauna_heater", product_ref="TEST-HEAT-WOOD", x_mm=702, y_mm=800, rotation_deg=90)
    d.update(kw)
    return Fixture(**d)


def chimney(**kw) -> Fixture:
    d = dict(id="FX2", kind="chimney", product_ref="TEST-CHIM-STEEL", x_mm=702, y_mm=1300)
    d.update(kw)
    return Fixture(**d)


def bench(**kw) -> Fixture:
    d = dict(id="FX3", kind="sauna_bench", product_ref="TEST-BENCH-STRAIGHT", x_mm=1600, y_mm=2200,
             params={"length_mm": 1500})
    d.update(kw)
    return Fixture(**d)


BASE_CODES = {i.code for i in generate_model(fx.test_building(), LIB).issues}


def new_issues(spec: BuildingSpec, lib=LIB):
    return [i for i in validate_spec(spec, lib) if i.code not in BASE_CODES]


def ncodes(spec: BuildingSpec, lib=LIB) -> list[str]:
    return [i.code for i in new_issues(spec, lib)]


def by_code(spec: BuildingSpec, code: str):
    return [i for i in validate_spec(spec, LIB) if i.code == code]


# ------------------------------------------------------------------ lataus

def test_load_fixture_library():
    c = LIB.components
    assert [len(getattr(c, k)) for k in ("windows", "doors", "trims", "chimneys", "sauna_heaters", "sauna_benches")] \
        == [2, 2, 4, 2, 4, 2]
    assert c.load_issues == []
    assert c.version.startswith("windows=test-1;doors=test-1")
    assert len(c.digest) == 64
    assert load_components(FIX).digest == c.digest            # deterministinen
    cat, item = find_component(LIB, "TEST-HEAT-WOOD")
    assert cat == "sauna_heaters" and item.power_kw == 16 and item.room_max_m3 == 30
    assert find_component(LIB, "nope") == (None, None)
    w = find_component(LIB, "TEST-WIN-1200")[1]
    assert not hasattr(w, "extra_unknown_field")              # tuntematon kenttä ohitettu


def test_missing_dir_gives_empty_library(tmp_path):
    c = load_components(tmp_path / "ei-ole")
    assert c.version == "none" and c.windows == [] and c.load_issues == []
    lib = load_library(components_dir=tmp_path / "ei-ole")
    assert lib.components is not None and lib.components.sauna_heaters == []


def test_lenient_load_skips_bad_rows(tmp_path):
    (tmp_path / "windows.json").write_text("{ rikki", encoding="utf-8")
    (tmp_path / "doors.json").write_text(json.dumps([1, 2]), encoding="utf-8")
    (tmp_path / "sauna_heaters.json").write_text(json.dumps({"catalog_version": 3, "items": [
        {"id": "A", "power_kw": "abc", "room_min_m3": "4,5", "status": "verified", "uusi": {"x": 1}},
        {"id": "A", "power_kw": 5},
        {"power_kw": 5},
        "ei objekti",
        {"id": "B", "width_mm": True, "size_range": 5},
    ]}), encoding="utf-8")
    c = load_components(tmp_path)
    assert c.windows == [] and c.doors == []
    assert [h.id for h in c.sauna_heaters] == ["A", "B"]
    a = c.sauna_heaters[0]
    assert a.power_kw is None and a.room_min_m3 == 4.5
    assert c.sauna_heaters[1].width_mm is None
    assert len(c.load_issues) >= 6
    assert "sauna_heaters=3" in c.version


def test_library_issue_info_when_used(tmp_path):
    shutil.copytree(FIX, tmp_path / "c")
    (tmp_path / "c" / "sauna_benches.json").write_text(json.dumps({"items": [{"no_id": 1}]}), encoding="utf-8")
    lib = load_library(components_dir=tmp_path / "c")
    s = with_fixtures(heater(), chimney())
    assert "COMPONENT_LIBRARY_ISSUES" in [i.code for i in validate_spec(s, lib)]
    assert "COMPONENT_LIBRARY_ISSUES" not in [i.code for i in validate_spec(fx.test_building(), lib)]


# ------------------------------------------------------------------ yhteensopivuus ja determinismi

def test_schema_version_and_golden_unchanged_with_components_library():
    assert SCHEMA_VERSION == "1.4" and LEGACY_SCHEMA_VERSION == "1.1"   # 1.4: kantavat rakenteet; 1.3: finish
    m = generate_model(fx.test_building(), LIB)
    cur = json.dumps(m.model_dump(mode="json"), ensure_ascii=False, indent=1, sort_keys=False) + "\n"
    assert cur == GOLDEN.read_text(encoding="utf-8")       # komponenttikirjasto ei vaikuta, kun sitä ei käytetä
    d = m.model_dump(mode="json")
    assert d["schema_version"] == "1.1"
    assert "fixtures" not in d and "opening_details" not in d and "component_catalog" not in d
    assert "finish" not in d


def test_old_spec_without_v12_fields_loads_and_hashes_same():
    d = fx.test_building().model_dump(mode="json")
    d["schema_version"] = "1.1"
    for f in d["floors"]:
        f.pop("fixtures")
        for o in f["openings"]:
            o.pop("trim_exterior_ref")
            o.pop("trim_interior_ref")
    old = BuildingSpec.model_validate(d)
    assert spec_hash(old, LIB) == spec_hash(fx.test_building(), LIB)
    assert '"fixtures"' not in canonical_spec_json(fx.test_building())


def test_components_change_hash_and_schema():
    s = sauna_spec()
    m = generate_model(s, LIB)
    assert m.schema_version == "1.2" and m.component_catalog.startswith("windows=test-1")
    assert spec_hash(s, LIB) != spec_hash(s, load_library(components_dir=FIX / "ei-ole"))
    # komponenttikirjaston sisällön muutos muuttaa hashin (API:n mallivälimuisti)
    lib2 = LIB.model_copy(update={"components": LIB.components.model_copy(update={"digest": "0" * 64})})
    assert spec_hash(s, lib2) != spec_hash(s, LIB)
    assert spec_hash(fx.test_building(), lib2) == spec_hash(fx.test_building(), LIB)


def test_deterministic_json():
    a = generate_model(sauna_spec(), LIB).model_dump_json()
    b = generate_model(sauna_spec(), load_library(components_dir=FIX)).model_dump_json()
    assert a == b
    assert GeneratedModel.model_validate_json(a).model_dump_json() == a


def test_logs_unchanged_by_components():
    base = generate_model(fx.test_building(), LIB)
    m = generate_model(sauna_spec(), LIB)
    assert [l.model_dump() for l in m.logs] == [l.model_dump() for l in base.logs]


# ------------------------------------------------------------------ perustapaus: sauna ilman varoituksia

def test_sauna_baseline_geometry_and_issues():
    s = sauna_spec()
    m = generate_model(s, LIB)
    codes = [i.code for i in m.issues if i.code not in BASE_CODES]
    assert set(codes) == {"COMPONENT_DATA_UNVERIFIED", "CHIMNEY_HEIGHT_SIMULATED", "SAUNA_CEILING_ASSUMED"}
    assert all(i.severity == Severity.info for i in m.issues if i.code in codes)
    h, c, b = m.fixtures
    # kiuas: 90° → leveys y-suunnassa, syvyys x-suunnassa; takapinta 200 mm länsiseinästä (= suojaetäisyys)
    assert (h.bbox.min.x, h.bbox.min.y, h.bbox.max.x, h.bbox.max.y, h.bbox.max.z) == (402, 550, 1002, 1050, 800)
    assert h.room_id == "R1" and h.connects_to == "FX2"
    # tilavuus: 6,25 m² × 2,4 m (matalin seinän yläpinta, väliseinä) = 15 m³; × 1,5 + ikkuna 1,44 m² × 1,2
    assert h.room_volume_m3 == 15.0 and h.effective_room_volume_m3 == pytest.approx(15 * 1.5 + 1.44 * 1.2, abs=0.01)
    # savupiippu: harja + 800 mm + 100 mm / lapemetri harjaan (simuloitu), pyöreä, katon pinta keskikohdassa
    slope_m = (3000 - 702) / math.cos(math.radians(30)) / 1000         # harja x = 3000 (ridge_axis y)
    assert c.round and c.height_mm == pytest.approx(m.roof.ridge_z_mm + 800 + 100 * slope_m, abs=0.1)
    assert c.params_used["slope_m_to_ridge"] == pytest.approx(slope_m, abs=0.001)
    assert c.bbox.min.z == 0 and m.roof.eave_z_mm < c.roof_z_mm < m.roof.ridge_z_mm
    # laude: 2 tasoa, ylin = sisäkorkeus 2400 − 1100 (tuotteen top_bench_to_ceiling), nousu 400
    assert [p.tier for p in b.parts] == [1, 2]
    assert [p.box.max.z for p in b.parts] == [1300, 900]
    assert b.parts[0].box.min.y == 2100 and b.parts[0].box.max.y == 2700      # ylin taso takana (+y)
    assert b.parts[1].box.min.y == 1700 and b.parts[1].box.max.y == 2100
    assert b.params_used["length_mm"] == 1500 and "lower_depth_mm" in b.notes[0]


def test_opening_frame_and_trims():
    m = generate_model(sauna_spec(), LIB)
    d1, o1 = m.opening_details
    assert d1.opening_id == "D1" and d1.trims == [] and d1.frame_depth_mm == 130
    assert o1.product_category == "windows" and o1.frame_depth_mm == 170
    assert (o1.frame.min.y, o1.frame.max.y) == (16.0, 186.0)                 # keskellä seinää (y = 101)
    ext, inn = o1.trims
    assert ext.side == "exterior" and ext.face_normal.y == -1.0            # W1 = eteläseinä, ulkona -y
    assert (ext.pieces[0].box.min.y, ext.pieces[0].box.max.y) == (-22.0, 0.0)
    assert [p.position for p in ext.pieces] == ["head", "sill", "left", "right"]
    assert [p.length_mm for p in ext.pieces] == [1440, 1440, 1200, 1200]
    assert ext.total_length_mm == 5280
    assert inn.side == "interior" and (inn.pieces[0].box.min.y, inn.pieces[0].box.max.y) == (202.0, 214.0)
    assert inn.total_length_mm == 2 * 1340 + 2 * 1200


def test_door_trim_has_no_sill_and_interior_wall_gets_both_faces():
    s = sauna_spec(fixtures=[])
    f = s.floors[0]
    f.openings = f.openings + [f.openings[0].model_copy(update={
        "id": "D2", "wall_id": "W5", "offset_mm": 3000, "width_mm": 900, "height_mm": 2000, "product_ref": None,
        "trim_exterior_ref": "TEST-TRIM-EXT", "trim_interior_ref": "TEST-TRIM-INT"})]
    f.openings = [o.model_copy(update={"trim_exterior_ref": "TEST-TRIM-EXT"}) if o.id == "D1" else o
                  for o in f.openings]
    m = generate_model(s, LIB)
    det = {d.opening_id: d for d in m.opening_details}
    assert [p.position for p in det["D1"].trims[0].pieces] == ["head", "left", "right"]
    d2 = det["D2"]
    assert [(t.side, t.face_normal.y) for t in d2.trims] == [("interior", 1.0), ("interior", -1.0)]
    assert len({p.id for t in d2.trims for p in t.pieces}) == 6
    assert "TRIM_EXTERIOR_ON_INTERIOR_WALL" in [i.code for i in m.issues]


# ------------------------------------------------------------------ kiuas

def test_heater_not_in_sauna():
    s = with_fixtures(heater(), chimney())
    s.floors[0].rooms[0].function = "pesuhuone"
    s.floors[0].rooms[0].name = "Pesu"
    assert "HEATER_NOT_IN_SAUNA" in ncodes(s)
    s2 = with_fixtures(heater(x_mm=4000, y_mm=2000), chimney(x_mm=4000, y_mm=2600))   # ei huonetta
    i = by_code(s2, "HEATER_NOT_IN_SAUNA")
    assert i and "ei missään huoneessa" in i[0].message and i[0].severity == Severity.warning


def test_heater_room_volume_out_of_range():
    s = with_fixtures(heater(product_ref="TEST-HEAT-EL", params={"ceiling_height_mm": 2100}))
    i = by_code(s, "HEATER_ROOM_VOLUME")
    assert len(i) == 1 and i[0].severity == Severity.warning and "5–8 m³" in i[0].message
    m = generate_model(s, LIB)
    # 6,25 × 2,1 × 1,5 + 1,44 × 1,2 (ikkuna O1 saunan seinällä)
    assert m.fixtures[0].effective_room_volume_m3 == pytest.approx(6.25 * 2.1 * 1.5 + 1.728, abs=0.01)
    assert "SAUNA_CEILING_ASSUMED" not in ncodes(s)


def test_sauna_glass_door_counts_as_glass():
    s = with_fixtures(heater(), chimney())
    f = s.floors[0]
    f.openings = f.openings + [f.openings[0].model_copy(update={
        "id": "D9", "wall_id": "W4", "offset_mm": 6000, "width_mm": 700, "height_mm": 1900, "product_ref":
            "TEST-DOOR-SAUNA"})]
    base = generate_model(with_fixtures(heater(), chimney()), LIB).fixtures[0].effective_room_volume_m3
    # W4 kulkee pohjoisesta etelään: offset 6000 → y 1899…1199, saunan länsiseinällä
    got = generate_model(s, LIB).fixtures[0].effective_room_volume_m3
    assert got == pytest.approx(base + 0.7 * 1.9 * 1.2, abs=0.01)


def test_heater_clearance_to_log_walls():
    s = with_fixtures(heater(x_mm=650), chimney())          # takapinta 148 mm länsiseinästä < 200
    i = by_code(s, "HEATER_CLEARANCE")
    assert len(i) == 1 and "takapuoli" in i[0].message and "W4" in i[0].message
    s = with_fixtures(heater(y_mm=600), chimney())          # vasen sivu (−y) 148 mm eteläseinästä < 300
    i = by_code(s, "HEATER_CLEARANCE")
    assert len(i) == 1 and "vasen sivu" in i[0].message and "W1" in i[0].message


def test_heater_ceiling_clearance():
    s = with_fixtures(heater(params={"ceiling_height_mm": 1700}), chimney())
    msgs = [i.message for i in by_code(s, "HEATER_CLEARANCE")]
    assert any("kattoon" in m for m in msgs)


def test_heater_inside_wall_collides():
    s = with_fixtures(heater(x_mm=300), chimney())
    assert "FIXTURE_COLLIDES_WALL" in ncodes(s)


def test_wood_heater_without_or_far_from_chimney_and_flue_mismatch():
    assert "HEATER_NO_CHIMNEY" in ncodes(with_fixtures(heater()))
    assert "HEATER_NO_CHIMNEY" not in ncodes(with_fixtures(heater(product_ref="TEST-HEAT-EL")))
    far = with_fixtures(heater(), chimney(x_mm=2400, y_mm=2400))
    assert "HEATER_CHIMNEY_FAR" in ncodes(far)
    mis = with_fixtures(heater(), chimney(product_ref="TEST-CHIM-BLOCK", x_mm=702, y_mm=1500))
    assert "HEATER_FLUE_MISMATCH" in ncodes(mis)


def test_round_heater_and_room_height():
    s = with_fixtures(heater(product_ref="TEST-HEAT-ROUND", x_mm=1000, y_mm=1000))
    m = generate_model(s, LIB)
    h = m.fixtures[0]
    assert h.round and h.bbox.max.x - h.bbox.min.x == 400 and h.height_mm == 700
    assert "HEATER_ROOM_HEIGHT" in [i.code for i in m.issues]                 # 2400 < 2500
    s = with_fixtures(heater(product_ref="TEST-HEAT-ROUND", x_mm=1000, y_mm=1000,
                             params={"ceiling_height_mm": 2600}))
    assert "HEATER_ROOM_HEIGHT" not in ncodes(s)


def test_heater_missing_data_blocks_production():
    s = with_fixtures(heater(product_ref="TEST-HEAT-NULLS"), chimney())
    i = [x for x in by_code(s, "COMPONENT_DATA_MISSING") if x.entity_id == "TEST-HEAT-NULLS"]
    assert i and all(x.severity == Severity.blocks_production for x in i)
    assert any("room_min_m3" in x.message for x in i) and any("clearance_front_mm" in x.message for x in i)
    m = generate_model(s, LIB)
    assert m.production_blocked and m.fixtures[0].effective_room_volume_m3 is not None


# ------------------------------------------------------------------ savupiippu

def test_chimney_clearance_and_missing_clearance():
    s = with_fixtures(chimney(x_mm=330, y_mm=1300))          # 18 mm länsiseinästä < 50
    i = by_code(s, "CHIMNEY_CLEARANCE")
    assert len(i) == 1 and "W4" in i[0].message
    s = with_fixtures(chimney(product_ref="TEST-CHIM-BLOCK", x_mm=1200, y_mm=1300))
    m = generate_model(s, LIB)
    assert not m.fixtures[0].round and m.fixtures[0].bbox.max.x - m.fixtures[0].bbox.min.x == 400
    assert any(x.entity_id == "TEST-CHIM-BLOCK" for x in by_code(s, "COMPONENT_DATA_MISSING"))


def test_chimney_height_param_and_low_warning():
    s = with_fixtures(chimney(params={"height_mm": 3000}))
    m = generate_model(s, LIB)
    assert m.fixtures[0].height_mm == 3000 and "CHIMNEY_HEIGHT_LOW" in [i.code for i in m.issues]
    s = with_fixtures(chimney(params={"height_mm": 6000}))
    assert "CHIMNEY_HEIGHT_LOW" not in ncodes(s)


def test_bench_length_from_product(tmp_path):
    shutil.copytree(FIX, tmp_path / "c")
    p = tmp_path / "c" / "sauna_benches.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["items"][0]["length_mm"] = 2100
    p.write_text(json.dumps(d), encoding="utf-8")
    lib = load_library(components_dir=tmp_path / "c")
    s = with_fixtures(bench(params={}, x_mm=1400))
    b = generate_model(s, lib).fixtures[0]
    assert b.params_used["length_mm"] == 2100 and b.bbox.max.x - b.bbox.min.x == 2100


def test_chimney_without_roof_uses_wall_top():
    s = with_fixtures(chimney())
    s.roof.type = RoofType.flat
    m = generate_model(s, LIB)
    assert m.fixtures[0].height_mm == pytest.approx(m.roof.ridge_z_mm + 800, abs=0.1)


# ------------------------------------------------------------------ laude

def test_bench_outside_room_and_heater_clash_and_clearance():
    s = with_fixtures(bench(x_mm=2400))                       # x 1650…3150 > huoneen 2702
    assert "BENCH_OUTSIDE_ROOM" in ncodes(s)
    s = with_fixtures(heater(), chimney(), bench(y_mm=1500))  # y 1000…2000 limittyy kiukaan kanssa
    assert "BENCH_HEATER_CLASH" in ncodes(s)
    s = with_fixtures(heater(), chimney(), bench(y_mm=1800))  # y 1300…2300: kiukaan sivuetäisyys 300 → 1350
    c = ncodes(s)
    assert "BENCH_HEATER_CLEARANCE" in c and "BENCH_HEATER_CLASH" not in c


def test_bench_parametric_without_product_and_rotation():
    s = with_fixtures(Fixture(id="B1", kind="sauna_bench", x_mm=2200, y_mm=1500, rotation_deg=90,
                              params={"length_mm": 2000, "tiers": 3, "top_bench_height_mm": 1200,
                                      "step_rise_mm": 350, "depth_mm": 500, "lower_depth_mm": 300}))
    m = generate_model(s, LIB)
    b = m.fixtures[0]
    assert b.product_ref is None and [p.box.max.z for p in b.parts] == [1200, 850, 500]
    # 90°: takapuoli (+y paikallinen) → −x; syvyys 500 + 2 × 300 = 1100 x-suunnassa, pituus y-suunnassa
    assert b.bbox.max.x - b.bbox.min.x == 1100 and b.bbox.max.y - b.bbox.min.y == 2000
    assert b.parts[0].box.min.x == b.bbox.min.x                # ylin taso takana (länsi)
    assert "B1" not in [i.entity_id for i in validate_spec(s, LIB) if i.code == "COMPONENT_DATA_UNVERIFIED"]


def test_bench_tiers_invalid_and_shape_simplified():
    s = with_fixtures(bench(product_ref="TEST-BENCH-L", params={"length_mm": 1500, "top_bench_height_mm": 500,
                                                                "tiers": 4}))
    c = ncodes(s)
    # L-laude piirretään L-muotoisena (2026-12-13, laudemuodot); yksinkertaistus koskee vain muita tyyppejä
    assert "BENCH_TIERS_INVALID" in c and "BENCH_SHAPE_SIMPLIFIED" not in c
    b = generate_model(s, LIB).fixtures[0]
    assert len(b.parts) >= 1 and min(p.box.min.z for p in b.parts) > 0
    assert b.params_used["shape"] == "l_shape" and len(b.footprint) == 6


def test_fixture_param_invalid_and_unknown():
    s = with_fixtures(bench(params={"length_mm": "pitkä", "height_mm": 5}))
    c = ncodes(s)
    assert "FIXTURE_PARAM_INVALID" in c and "FIXTURE_PARAM_UNKNOWN" in c
    assert generate_model(s, LIB).fixtures[0].params_used["length_mm"] == 1800      # oletus


# ------------------------------------------------------------------ virheelliset syötteet

def test_unknown_product_and_wrong_category_drop_fixture():
    s = with_fixtures(heater(product_ref="EI-OLE"), chimney(product_ref="TEST-HEAT-WOOD"),
                      Fixture(id="FX4", kind="chimney", x_mm=1000, y_mm=1000))
    iss = validate_spec(s, LIB)
    got = {(i.code, i.entity_id, i.severity) for i in iss}
    assert ("COMPONENT_UNKNOWN", "FX1", Severity.error) in got
    assert ("FIXTURE_PRODUCT_KIND_MISMATCH", "FX2", Severity.error) in got
    assert ("FIXTURE_PRODUCT_REQUIRED", "FX4", Severity.error) in got
    m = generate_model(s, LIB)
    assert m.fixtures == [] and m.production_blocked
    from logengine.generate import SpecValidationError
    with pytest.raises(SpecValidationError):
        generate_model(s, LIB, strict=True)


def test_duplicate_fixture_ids():
    s = with_fixtures(heater(), chimney(id="FX1"), bench(id="W1"))
    dup = [i.entity_id for i in by_code(s, "DUPLICATE_ID")]
    assert dup == ["FX1", "W1"]
    assert [f.fixture_id for f in generate_model(s, LIB).fixtures] == ["FX1"]


def test_fixture_room_unknown_and_outside_and_overlap():
    s = with_fixtures(chimney(room_id="R9"))
    assert "FIXTURE_ROOM_UNKNOWN" in ncodes(s)
    assert generate_model(s, LIB).fixtures[0].room_id == "R1"
    s = with_fixtures(chimney(x_mm=-500, y_mm=1000))
    assert "FIXTURE_OUTSIDE_BUILDING" in ncodes(s)
    s = with_fixtures(chimney(), chimney(id="FX5", x_mm=750))
    assert "FIXTURE_OVERLAP" in ncodes(s)


def test_opening_product_checks():
    s = sauna_spec(fixtures=[])
    f = s.floors[0]
    f.openings = [
        o.model_copy(update={"product_ref": "EI-OLE"}) if o.id == "O2" else
        o.model_copy(update={"product_ref": "TEST-DOOR-EXT"}) if o.id == "O3" else
        o.model_copy(update={"product_ref": "TEST-WIN-RANGE", "width_mm": 2400, "height_mm": 1000,
                             "offset_mm": 400}) if o.id == "O4" else
        o.model_copy(update={"product_ref": "TEST-WIN-1200", "width_mm": 1000}) if o.id == "O1" else o
        for o in f.openings]
    got = {(i.code, i.entity_id) for i in validate_spec(s, LIB)}
    assert ("COMPONENT_UNKNOWN", "O2") in got
    assert ("OPENING_PRODUCT_KIND_MISMATCH", "O3") in got
    assert ("OPENING_PRODUCT_SIZE_MISMATCH", "O1") in got
    assert ("OPENING_PRODUCT_SIZE_MISMATCH", "O4") in got
    assert ("COMPONENT_DATA_MISSING", "TEST-WIN-RANGE") in got           # frame_depth_mm null
    unknown = [i for i in validate_spec(s, LIB) if i.code == "COMPONENT_UNKNOWN"]
    assert unknown[0].severity == Severity.blocks_production
    m = generate_model(s, LIB)
    det = {d.opening_id: d for d in m.opening_details}
    assert det["O4"].frame_depth_status.value == "simulated" and det["O4"].frame_depth_mm == 202
    assert det["O2"].frame is None and det["O2"].product_category is None
    assert len(m.logs) > 0                                     # aukot pysyvät mallissa


def test_trim_checks():
    s = sauna_spec(fixtures=[])
    f = s.floors[0]
    f.openings = [
        o.model_copy(update={"trim_exterior_ref": "TEST-WIN-1200"}) if o.id == "O2" else
        o.model_copy(update={"trim_interior_ref": "TEST-TRIM-NOWIDTH"}) if o.id == "O3" else
        o.model_copy(update={"trim_exterior_ref": "TEST-TRIM-INT", "offset_mm": 400}) if o.id == "O4" else
        o.model_copy(update={"trim_exterior_ref": "TEST-TRIM-EXT"}) if o.id == "D1" else o
        for o in f.openings]
    got = {(i.code, i.entity_id) for i in validate_spec(s, LIB)}
    assert ("TRIM_REF_INVALID", "O2") in got
    assert ("COMPONENT_DATA_MISSING", "TEST-TRIM-NOWIDTH") in got
    assert ("TRIM_USE_MISMATCH", "O4") in got
    # O1 (500…1700) ja D1 (2400…3400) eteläseinällä: ulkovuorilaudat eivät kohtaa; siirretään D1 lähelle
    f.openings = [o.model_copy(update={"offset_mm": 1850}) if o.id == "D1" else o for o in f.openings]
    got = {(i.code, i.entity_id) for i in validate_spec(s, LIB)}
    assert ("TRIM_OVERLAP", "O1") in got                  # D1 on speksissä ennen O1:tä
    # vuorilauta yli seinän pään
    f.openings = [o.model_copy(update={"offset_mm": 105}) if o.id == "O1" else o for o in f.openings]
    assert ("TRIM_OUTSIDE_WALL", "O1") in {(i.code, i.entity_id) for i in validate_spec(s, LIB)}


def test_invalid_opening_gets_no_details():
    s = sauna_spec(fixtures=[])
    s.floors[0].openings = [o.model_copy(update={"offset_mm": 99999}) if o.id == "O1" else o
                            for o in s.floors[0].openings]
    m = generate_model(s, LIB)
    assert "O1" not in [d.opening_id for d in m.opening_details]


# ------------------------------------------------------------------ kustannukset

def _costs(spec, model):
    plan = optimize_cutting(model.logs, LIB)
    return calculate_costs(model.logs, plan, load_pricing(), library=LIB, spec=spec, model=model)


def test_component_cost_lines():
    s = sauna_spec()
    m = generate_model(s, LIB)
    lines, issues, priced = component_cost_lines(m, LIB)
    got = [(l.category, l.unit, l.quantity, l.total_eur) for l in lines]
    assert got == [
        ("windows", "kpl", 1, 450.0),
        ("doors", "kpl", 1, 1200.0),
        ("trims", "jm", 5.28, 5.28 * 3.5),
        ("trims", "jm", 5.08, 0.0),                       # sisävuorilaudan hinnan yksikkö puuttuu
        ("chimney", "kpl", 1, 900.0),
        ("sauna", "kpl", 1, 800.0),
        ("sauna", "kpl", 1, 0.0),                         # laude: hinta puuttuu
    ]
    assert priced == {"window": 1, "door": 1}
    assert [l.is_example_price for l in lines] == [True, False, True, False, True, True, False]
    assert {i.entity_id for i in issues} == {"TEST-TRIM-INT", "TEST-BENCH-STRAIGHT"}
    assert all(i.code == "COMPONENT_PRICE_MISSING" and i.severity == Severity.warning for i in issues)
    assert "hinta puuttuu" in lines[-1].description


def test_trim_priced_per_piece():
    s = sauna_spec(fixtures=[])
    s.floors[0].openings = [o.model_copy(update={"trim_interior_ref": "TEST-TRIM-KPL"}) if o.id == "O1" else o
                            for o in s.floors[0].openings]
    m = generate_model(s, LIB)
    lines, issues, _ = component_cost_lines(m, LIB)
    t = [l for l in lines if "TEST-TRIM-KPL" in l.description]
    # 4 osaa (1284, 1284, 1200, 1200 mm), kukin yhdestä 2200 mm:n kappaleesta
    assert [(l.unit, l.quantity, l.total_eur, l.is_example_price) for l in t] == [("kpl", 4, 20.0, False)]
    assert not [i for i in issues if i.entity_id == "TEST-TRIM-KPL"]


def test_real_component_library_loads_if_present():
    real = Path(__file__).resolve().parents[2] / "manufacturers" / "components"
    if not real.is_dir():
        pytest.skip("manufacturers/components puuttuu")
    lib = load_library()
    c = lib.components
    for cat in ("windows", "doors", "trims", "chimneys", "sauna_heaters", "sauna_benches"):
        for it in getattr(c, cat):
            assert find_component(lib, it.id)[0] == cat
    wood = [h for h in c.sauna_heaters if (h.type or "") == "wood" and h.width_mm and h.depth_mm and h.height_mm]
    if not wood or not c.chimneys:
        pytest.skip("kirjastossa ei puukiuasta tai savupiippua")
    s = with_fixtures(heater(product_ref=wood[0].id, x_mm=1200, y_mm=1200),
                      chimney(product_ref=c.chimneys[0].id, x_mm=1200, y_mm=2200))
    m = generate_model(s, lib)
    assert [f.fixture_id for f in m.fixtures] == ["FX1", "FX2"]
    assert generate_model(s, lib).model_dump_json() == m.model_dump_json()


def test_calculate_costs_no_double_count_for_product_openings():
    s = sauna_spec()
    m = generate_model(s, LIB)
    c = _costs(s, m)
    wd = [l for l in c.internal_lines if l.category == "windows_doors"]
    assert sum(l.quantity for l in wd) == 3              # 5 aukkoa − 2 tuotteella hinnoiteltua
    assert any(l.category == "sauna" for l in c.internal_lines)
    assert [i.code for i in c.issues] == ["COMPONENT_PRICE_MISSING", "COMPONENT_PRICE_MISSING"]
    base = generate_model(fx.test_building(), LIB)
    cb = _costs(fx.test_building(), base)
    assert cb.issues == [] and not any(l.category in ("windows", "sauna") for l in cb.internal_lines)
    CostBreakdown.model_validate(c.model_dump())


# ------------------------------------------------------------------ haku

def test_list_components_filters():
    r = list_components(LIB, "sauna_heaters", type="wood")
    assert [x["id"] for x in r["items"]] == ["TEST-HEAT-WOOD", "TEST-HEAT-NULLS"]
    r = list_components(LIB, "sauna_heaters", room_volume_m3=7)
    assert [x["id"] for x in r["items"]] == ["TEST-HEAT-EL"]            # null-alue ei täsmää (NULLS, ROUND)
    r = list_components(LIB, "sauna_heaters", min_power_kw=10)
    assert [x["id"] for x in r["items"]] == ["TEST-HEAT-WOOD"]
    r = list_components(LIB, "windows", width_mm=1500, height_mm=1000)
    assert [x["id"] for x in r["items"]] == ["TEST-WIN-RANGE"]
    r = list_components(LIB, "windows", width_mm=1200, height_mm=1200)
    assert [x["id"] for x in r["items"]] == ["TEST-WIN-1200", "TEST-WIN-RANGE"]
    r = list_components(LIB, "trims", use="exterior", limit=1)
    assert r["total"] == 1 and r["catalog"]["catalog_version"] == "test-1"
    r = list_components(LIB, "doors", limit=1)
    assert r["truncated"] and r["total"] == 2
    with pytest.raises(ValueError):
        list_components(LIB, "kiukaat")


# ------------------------------------------------------------------ QA3: BUG-031, BUG-028

def test_verified_status_does_not_cover_missing_fields():
    """BUG-031: verified_from_source + null-kenttä → COMPONENT_DATA_MISSING (blocks_production) ja huomautus, ettei status kata puuttuvaa."""
    from logengine.fittings import _Issues, _missing
    from logengine.model import SaunaHeaterProduct
    it = SaunaHeaterProduct(id="X-1", status="verified_from_source")
    iss = _Issues()
    _missing(iss, it, ["clearance_front_mm"], "suojaetäisyyksiä ei voi tarkistaa")
    got = iss.items[0]
    assert got.code == "COMPONENT_DATA_MISSING" and got.severity == Severity.blocks_production
    assert "ei kata puuttuvia kenttiä" in got.message
    iss2 = _Issues()
    _missing(iss2, SaunaHeaterProduct(id="X-2", status="preliminary"), ["clearance_front_mm"], "x")
    got2 = iss2.items[0]
    assert "ei kata puuttuvia kenttiä" not in got2.message


def test_list_components_fields_missing():
    r = list_components(LIB, "sauna_heaters", limit=50)
    nulls = next(x for x in r["items"] if x["id"] == "TEST-HEAT-NULLS")
    assert "clearance_front_mm" in nulls["fields_missing"] and "room_min_m3" in nulls["fields_missing"]
    assert all("fields_missing" in x for x in r["items"])


def test_real_roofing_min_pitch_is_not_below_ratio():
    """BUG-028: min_pitch_deg ≥ atan(suhde) (ylöspäin pyöristettynä), jotta ROOF_PITCH_MATERIAL-varoitus ei jää väliin."""
    raw = json.loads((Path(__file__).resolve().parents[2] / "manufacturers" / "components" / "roofing.json")
                     .read_text(encoding="utf-8"))
    n = 0
    for r in raw["items"]:
        ratio = r.get("min_pitch_ratio")
        if not ratio:
            continue
        a, b = (int(x) for x in ratio.split(":"))
        assert r["min_pitch_deg"] >= math.degrees(math.atan(a / b)) - 1e-9, r["id"]
        n += 1
    assert n >= 20
    real = load_library()
    classic = next(r for r in real.components.roofing if r.id == "ruukki-classic")
    assert classic.min_pitch_deg == 6.35

"""Schema 1.3: pintakäsittely (kuullotteet) ja katemateriaali, statussanasto ja lauteen nousun vaihteluväli.

Testikirjasto: tests/fixtures/components/ (TESTIDATA, ei oikeita tuotteita eikä hintoja).
"""
from __future__ import annotations

import hashlib
import json
import math
import shutil
from pathlib import Path

import pytest

from logengine import fixtures as fx
from logengine.components import list_components, load_components
from logengine.costs import calculate_costs, load_pricing
from logengine.costs.calc import component_cost_lines
from logengine.generate import canonical_spec_json, generate_model, spec_hash
from logengine.library import load_library
from logengine.model import BuildingSpec, Finish, Fixture, GeneratedModel, Point2, Room, Severity
from logengine.ops import ToolError, apply_tool, run_list_components
from logengine.optimize import optimize_cutting
from logengine.validate import validate_spec

FIX = Path(__file__).parent / "fixtures" / "components"
LIB = load_library(components_dir=FIX)
GOLDEN = Path(__file__).parent / "golden" / "test_building_model.json"


def finished(ext="TEST-STAIN-EXT-RED", int_="TEST-STAIN-INT-WHITE", roof="TEST-ROOF-METAL", color="RR29",
             pitch: float | None = None) -> BuildingSpec:
    s = fx.test_building()
    if pitch is not None:
        s.roof = s.roof.model_copy(update={"pitch_deg": pitch})
    s.finish = Finish(exterior_stain_ref=ext, interior_stain_ref=int_, roof_material_ref=roof, roof_color_code=color)
    return BuildingSpec.model_validate(s.model_dump(mode="json"))


def codes(issues, sev=None):
    return [i.code for i in issues if sev is None or i.severity == sev]


# ------------------------------------------------------------------ kirjasto

def test_load_finishes_and_roofing():
    c = LIB.components
    assert [x.id for x in c.finishes] == ["TEST-STAIN-EXT-RED", "TEST-STAIN-EXT-NOHEX", "TEST-STAIN-INT-WHITE"]
    assert [x.id for x in c.roofing] == ["TEST-ROOF-METAL", "TEST-ROOF-FELT", "TEST-ROOF-TILE"]
    red = c.finishes[0]
    assert red.hex == "#8A2B1F" and red.pack_sizes_l == [0.9, 2.7, 9.0] and red.coverage_m2_per_l == 8.0
    assert c.finishes[1].hex is None and c.finishes[1].coverage_m2_per_l is None
    metal = c.roofing[0]
    assert [(x.code, x.hex) for x in metal.colors] == [("RR29", "#7A1F1A"), ("RR33", None)]
    assert c.roofing[2].colors == [] and c.roofing[2].min_pitch_deg is None
    assert c.load_issues == []


def test_load_lenient_bad_finish_data(tmp_path):
    d = tmp_path / "c"
    d.mkdir()
    (d / "finishes.json").write_text(json.dumps({"items": [
        {"id": "BAD", "category": "wall_stain", "hex": "punainen", "coverage_m2_per_l": "x",
         "pack_sizes_l": [1, "a", -2]},
        {"id": "BAD2", "category": "wall_stain", "pack_sizes_l": "3 l"}]}), encoding="utf-8")
    (d / "roofing.json").write_text(json.dumps({"items": [
        {"id": "R", "type": "metal", "min_pitch_deg": "14,5",
         "colors": [{"code": "A", "hex": "#abcdef"}, {"code": "A", "hex": "#000000"}, {"name": "ei koodia"},
                    "x", {"code": "B", "hex": "#12"}]},
        {"id": "R2", "colors": {"code": "A"}}]}), encoding="utf-8")
    c = load_components(d)
    bad = c.finishes[0]
    assert bad.hex is None and bad.coverage_m2_per_l is None and bad.pack_sizes_l == [1.0]
    assert c.finishes[1].pack_sizes_l is None
    r = c.roofing[0]
    assert r.min_pitch_deg == 14.5
    assert [(x.code, x.hex, x.code_from_name) for x in r.colors] == [("A", "#ABCDEF", False),
                                                                      ("ei koodia", None, True), ("B", None, False)]
    assert c.roofing[1].colors == []
    assert len(c.load_issues) >= 6


def test_coverage_range_and_max_pitch_unknown(tmp_path):
    """Riittoisuus välinä (lähdedata) → alaraja laskentaan + väli talteen; puuttuva max-kaltevuus = info."""
    d = tmp_path / "c"
    shutil.copytree(FIX, d)
    (d / "finishes.json").write_text(json.dumps({"items": [
        {"id": "RANGE-LOG", "category": "wall_stain", "coverage_m2_per_l": {"min": 4, "max": 12, "sawn": [4, 8],
                                                                            "planed_or_log": [8, 12]},
         "pack_sizes_l": [2.7, 9], "hex": "#E19846", "status": "verified_from_source", "price_eur": 10,
         "price_unit": "l"},
        {"id": "RANGE-MM", "category": "interior_stain", "coverage_m2_per_l": {"min": 8, "max": 12}},
        {"id": "RANGE-BAD", "category": "interior_stain", "coverage_m2_per_l": {"min": "x"}}]}), encoding="utf-8")
    (d / "roofing.json").write_text(json.dumps({"items": [
        {"id": "R-NOMAX", "type": "shingle", "min_pitch_deg": 12, "max_pitch_deg": None,
         "colors": [{"code": None, "name": "Punainen", "hex": None, "hex_status": "missing", "color_family": "red"}],
         "status": "verified_from_source", "price_eur": None, "price_unit": "m2"}]}), encoding="utf-8")
    lib = load_library(components_dir=d)
    f = {x.id: x for x in lib.components.finishes}
    assert (f["RANGE-LOG"].coverage_m2_per_l, f["RANGE-LOG"].coverage_range_m2_per_l,
            f["RANGE-LOG"].coverage_basis) == (8.0, [8.0, 12.0], "planed_or_log")
    assert (f["RANGE-MM"].coverage_m2_per_l, f["RANGE-MM"].coverage_basis) == (8.0, "min_max")
    assert f["RANGE-BAD"].coverage_m2_per_l is None and len(lib.components.load_issues) == 1
    s = finished(ext="RANGE-LOG", int_="RANGE-MM", roof="R-NOMAX", color="Punainen")
    m = generate_model(s, lib)
    ext = m.finish.surfaces[0]
    assert ext.liters == round(ext.area_m2 * 2 / 8.0, 2)
    assert ext.liters_range == [round(ext.area_m2 * 2 / 12.0, 2), ext.liters]
    assert any("8–12 m²/l" in n for n in ext.notes)
    assert m.finish.roofing.color_code == "Punainen" and m.finish.roofing.color_family == "red"
    c = codes(m.issues)
    assert "ROOF_MAX_PITCH_UNKNOWN" in c and "ROOF_PITCH_MATERIAL" not in c
    assert not any(i.code == "COMPONENT_DATA_MISSING" and "pitch" in i.message for i in m.issues)
    assert [x["id"] for x in list_components(lib, "roofing", pitch_deg=45)["items"]] == ["R-NOMAX"]
    assert list_components(lib, "roofing", pitch_deg=10)["items"] == []


def test_missing_v13_files_keep_library_digest(tmp_path):
    """1.3-tiedostojen puuttuminen ei muuta 1.2-kirjaston tiivistettä (komponenttispeksien spec_hash ennallaan)."""
    d = tmp_path / "c"
    shutil.copytree(FIX, d)
    (d / "finishes.json").unlink()
    (d / "roofing.json").unlink()
    c = load_components(d)
    assert "finishes" not in c.version and "roofing" not in c.version
    # tiiviste lasketaan kuten 1.2:ssa: vain 1.2-kategoriat (tyhjät 1.3-kategoriat eivät ole mukana)
    v12 = ("windows", "doors", "trims", "chimneys", "sauna_heaters", "sauna_benches")
    payload = json.dumps({k: [x.model_dump(mode="json") for x in getattr(c, k)] for k in v12},
                         sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    assert c.digest == hashlib.sha256(payload.encode("utf-8")).hexdigest()
    full = load_components(FIX)
    assert full.digest != c.digest and "finishes=test-1" in full.version


# ------------------------------------------------------------------ statussanasto ja laude

def test_status_vocabulary_verified_from_source_and_guideline():
    s = finished(ext="TEST-STAIN-EXT-NOHEX", int_="TEST-STAIN-INT-WHITE", roof="TEST-ROOF-FELT", color="BLK",
                 pitch=15)
    iss = validate_spec(s, LIB)
    unv = [i.entity_id for i in iss if i.code == "COMPONENT_DATA_UNVERIFIED"]
    gui = [i.entity_id for i in iss if i.code == "COMPONENT_DATA_GUIDELINE"]
    assert "TEST-STAIN-EXT-NOHEX" not in unv        # verified_from_source
    assert "TEST-ROOF-FELT" not in unv              # verified
    assert gui == ["TEST-STAIN-INT-WHITE"] and "TEST-STAIN-INT-WHITE" not in unv
    assert all(i.severity == Severity.info for i in iss if i.code == "COMPONENT_DATA_GUIDELINE")
    s2 = finished(roof="TEST-ROOF-METAL")
    assert "TEST-STAIN-EXT-RED" in [i.entity_id for i in validate_spec(s2, LIB) if i.code == "COMPONENT_DATA_UNVERIFIED"]


def _bench_lib(tmp_path, item: dict):
    d = tmp_path / "c"
    shutil.copytree(FIX, d)
    data = json.loads((d / "sauna_benches.json").read_text(encoding="utf-8"))
    data["items"].append(item)
    (d / "sauna_benches.json").write_text(json.dumps(data), encoding="utf-8")
    return load_library(components_dir=d)


def _sauna_with_bench(ref: str, params: dict | None = None) -> BuildingSpec:
    s = fx.test_building()
    f = s.floors[0]
    f.rooms = [Room(id="R1", name="Sauna", function="sauna",
                    polygon=[Point2(x=202, y=202), Point2(x=2702, y=202), Point2(x=2702, y=2702),
                             Point2(x=202, y=2702)])]
    f.fixtures = [Fixture(id="FX3", kind="sauna_bench", product_ref=ref, x_mm=1452, y_mm=2200,
                          params={"length_mm": 1500, **(params or {})})]
    return BuildingSpec.model_validate(s.model_dump(mode="json"))


@pytest.mark.parametrize("ranges,expected", [
    ({"tier_rise_range_mm": [400, 450], "step_rise_range_mm": [300, 350]}, 425.0),
    ({"step_rise_range_mm": [300, 350]}, 325.0),
    ({"tier_rise_range_mm": [400, "x"]}, 400.0),      # epäkelpo väli → luonnosoletus (DEFAULT_RULES 400)
])
def test_bench_rise_from_guideline_range(tmp_path, ranges, expected):
    lib = _bench_lib(tmp_path, {"id": "G-BENCH", "category": "sauna_bench", "type": "straight", "status": "guideline",
                                "tiers": 2, "depth_mm": 600, "step_mm": None, **ranges})
    m = generate_model(_sauna_with_bench("G-BENCH"), lib)
    b = m.fixtures[0]
    assert b.params_used["step_rise_mm"] == expected
    t1, t2 = sorted(b.parts, key=lambda p: p.tier)
    assert math.isclose(t1.box.max.z - t2.box.max.z, expected, abs_tol=0.11)
    if expected != 400.0:
        assert "keskiarvo" in str(b.params_used.get("step_rise_source"))
        assert "COMPONENT_DATA_GUIDELINE" in codes(m.issues)
    # step_mm ja käyttäjän parametri ovat etusijalla
    m2 = generate_model(_sauna_with_bench("G-BENCH", {"step_rise_mm": 380}), lib)
    assert m2.fixtures[0].params_used["step_rise_mm"] == 380 and "step_rise_source" not in m2.fixtures[0].params_used


def test_bench_step_mm_precedes_range(tmp_path):
    lib = _bench_lib(tmp_path, {"id": "G-BENCH", "category": "sauna_bench", "status": "guideline", "tiers": 2,
                                "step_mm": 350, "tier_rise_range_mm": [400, 450]})
    m = generate_model(_sauna_with_bench("G-BENCH"), lib)
    assert m.fixtures[0].params_used["step_rise_mm"] == 350


# ------------------------------------------------------------------ malli: määrät ja värit

def test_finish_quantities_test_building():
    m = generate_model(finished(), LIB)
    assert m.schema_version == "1.3"
    f = m.finish
    assert f.render_colors == {"exterior_walls": "#8A2B1F", "interior_walls": "#F2EFE6", "roof": "#7A1F1A"}
    ext, int_ = f.surfaces
    # ulkopinnat: piiri 28 m × seinän yläpinta 2,5 m = 70 m² + 2 päätykolmiota (6 m × 3 m·tan30° / 2) − aukot
    gables = 2 * 0.5 * 6.0 * 3.0 * math.tan(math.radians(30))
    openings = 1.0 * 2.1 + 4 * 1.2 * 1.2
    assert ext.side == "exterior" and math.isclose(ext.gross_area_m2, 70.0 + gables, abs_tol=0.02)
    assert math.isclose(ext.openings_area_m2, openings, abs_tol=0.01)
    assert math.isclose(ext.area_m2, 70.0 + gables - openings, abs_tol=0.02)
    assert ext.coats == 2 and ext.coats_status.value == "simulated"
    assert math.isclose(ext.liters, ext.area_m2 * 2 / 8.0, abs_tol=0.01)
    assert ext.packs == [{"size_l": 9.0, "count": 2.0}, {"size_l": 0.9, "count": 1.0}]
    # sisäpinnat: sisäpiiri × 2,5 m − väliseinän päät + väliseinän molemmat puolet (5 596 mm × 2,4 m) − aukot
    inner = 2 * (5.596 + 7.596) * 2.5 - 2 * 0.110 * 2.4 + 2 * 5.596 * 2.4
    assert math.isclose(int_.gross_area_m2, inner, abs_tol=0.02)
    assert math.isclose(int_.area_m2, inner - openings, abs_tol=0.02)
    assert int_.packs == [{"size_l": 2.7, "count": float(math.ceil(int_.liters / 2.7))}]
    r = f.roofing
    assert r.roof_area_m2 == round(m.roof.area_m2, 2)
    assert math.isclose(r.area_m2, m.roof.area_m2 * 1.10, abs_tol=0.01) and r.waste_status.value == "simulated"
    assert math.isclose(r.weight_kg, m.roof.area_m2 * 5, abs_tol=0.1)
    assert "FINISH_QUANTITY_SIMULATED" in codes(m.issues)
    assert "ROOF_PITCH_MATERIAL" not in codes(m.issues)     # 30° ∈ 14–60°


def test_finish_missing_data_and_hex():
    m = generate_model(finished(ext="TEST-STAIN-EXT-NOHEX", int_=None, roof="TEST-ROOF-METAL", color="RR33"), LIB)
    ext = m.finish.surfaces[0]
    assert ext.liters is None and ext.packs == []
    miss = [i for i in m.issues if i.code == "COMPONENT_DATA_MISSING"]
    assert miss and all(i.severity == Severity.blocks_production for i in miss)
    assert any("coverage_m2_per_l" in i.message for i in miss)
    assert m.finish.render_colors == {"exterior_walls": None, "interior_walls": None, "roof": None}
    assert codes(m.issues).count("FINISH_COLOR_HEX_MISSING") == 2


def test_roof_pitch_material_warning_and_missing_limits():
    m = generate_model(finished(roof="TEST-ROOF-FELT", color="BLK"), LIB)     # huopa 1–20°, katto 30°
    w = [i for i in m.issues if i.code == "ROOF_PITCH_MATERIAL"]
    assert len(w) == 1 and w[0].severity == Severity.warning and "1–20°" in w[0].message
    assert "ROOF_PITCH_MATERIAL" not in codes(generate_model(finished(roof="TEST-ROOF-FELT", color="BLK",
                                                                      pitch=15), LIB).issues)
    assert "ROOF_PITCH_MATERIAL" in codes(generate_model(finished(roof="TEST-ROOF-METAL", pitch=10), LIB).issues)
    t = generate_model(finished(roof="TEST-ROOF-TILE", color=None), LIB)
    assert any(i.code == "COMPONENT_DATA_MISSING" and "min_pitch_deg" in i.message for i in t.issues)
    assert t.finish.roofing.color_code is None and "ROOF_COLOR_NOT_SELECTED" not in codes(t.issues)
    assert "ROOF_COLOR_NOT_SELECTED" in codes(generate_model(finished(color=None), LIB).issues)


def test_invalid_refs_in_spec_are_issues_not_crashes():
    m = generate_model(finished(ext="NOPE", int_="TEST-WIN-1200", roof="TEST-STAIN-EXT-RED", color="X"), LIB)
    c = codes(m.issues)
    assert "COMPONENT_UNKNOWN" in c and c.count("FINISH_REF_INVALID") == 2
    assert m.finish is None and m.production_blocked
    m2 = generate_model(finished(color="NOPE"), LIB)
    assert "ROOF_COLOR_UNKNOWN" in codes(m2.issues, Severity.warning) and m2.finish.roofing.hex is None
    m3 = generate_model(finished(ext="TEST-STAIN-INT-WHITE", int_=None, roof=None, color="RR29"), LIB)
    assert "FINISH_USE_MISMATCH" in codes(m3.issues) and "ROOF_COLOR_WITHOUT_MATERIAL" in codes(m3.issues)


def test_roof_material_without_roof():
    d = finished().model_dump(mode="json")
    d["roof"]["type"] = "flat"
    m = generate_model(BuildingSpec.model_validate(d), LIB)
    assert m.roof is not None and m.finish.roofing.pitch_deg == 0.0
    assert "ROOF_PITCH_MATERIAL" in codes(m.issues)     # tasakatto 0°, pelti min 14°
    s2 = finished()
    s2.floors[0].walls = [w for w in s2.floors[0].walls if w.id != "W1"]
    s2.floors[0].openings = [o for o in s2.floors[0].openings if o.wall_id != "W1"]
    m2 = generate_model(BuildingSpec.model_validate(s2.model_dump(mode="json")), LIB)
    assert m2.roof is None and "ROOF_MATERIAL_NO_ROOF" in codes(m2.issues)
    assert m2.finish.roofing.area_m2 is None


# ------------------------------------------------------------------ yhteensopivuus, hash, determinismi

def test_golden_and_hash_unchanged_without_finish():
    base = fx.test_building()
    m = generate_model(base, LIB)
    cur = json.dumps(m.model_dump(mode="json"), ensure_ascii=False, indent=1, sort_keys=False) + "\n"
    assert cur == GOLDEN.read_text(encoding="utf-8")
    empty = base.model_copy(update={"finish": Finish()})
    assert spec_hash(empty, LIB) == spec_hash(base, LIB)
    assert canonical_spec_json(empty) == canonical_spec_json(base)
    assert "finish" not in generate_model(empty, LIB).model_dump(mode="json")
    old = base.model_dump(mode="json")
    old["schema_version"] = "1.2"
    old.pop("finish")
    assert spec_hash(BuildingSpec.model_validate(old), LIB) == spec_hash(base, LIB)


def test_finish_hash_and_determinism():
    a, b = finished(), finished()
    assert spec_hash(a, LIB) == spec_hash(b, LIB)
    assert generate_model(a, LIB).model_dump(mode="json") == generate_model(b, LIB).model_dump(mode="json")
    assert spec_hash(finished(color="RR33"), LIB) != spec_hash(a, LIB)
    assert spec_hash(a, LIB) != spec_hash(fx.test_building(), LIB)
    assert json.loads(canonical_spec_json(a))["schema_version"] == "1.3"
    d = generate_model(a, LIB).model_dump(mode="json")
    assert GeneratedModel.model_validate(d).finish is not None


def test_components_spec_keeps_v12_version():
    s = fx.test_building()
    s.floors[0].fixtures = [Fixture(id="FX3", kind="sauna_bench", x_mm=1452, y_mm=2200)]
    s = BuildingSpec.model_validate(s.model_dump(mode="json"))
    assert generate_model(s, LIB).schema_version == "1.2"
    assert json.loads(canonical_spec_json(s))["schema_version"] == "1.2"


# ------------------------------------------------------------------ työkalut

def test_set_wall_finish_tool():
    s = fx.test_building()
    out = apply_tool(s, "set_wall_finish", {"exterior_stain_ref": "TEST-STAIN-EXT-RED"}, library=LIB)
    assert out.spec.finish == Finish(exterior_stain_ref="TEST-STAIN-EXT-RED")
    assert "finish" in out.changed_paths[0]
    out2 = apply_tool(out.spec, "set_wall_finish", {"interior_stain_ref": "TEST-STAIN-INT-WHITE"}, library=LIB)
    assert out2.spec.finish.exterior_stain_ref == "TEST-STAIN-EXT-RED"
    mis = apply_tool(s, "set_wall_finish", {"exterior_stain_ref": "TEST-STAIN-INT-WHITE"}, library=LIB)
    assert codes(mis.issues) == ["FINISH_USE_MISMATCH"]
    for bad in ({"exterior_stain_ref": "NOPE"}, {"interior_stain_ref": "TEST-ROOF-METAL"}, {},
                {"exterior_stain_ref": ""}, {"exterior_stain_ref": "TEST-STAIN-EXT-RED", "x": 1}):
        with pytest.raises(ToolError) as e:
            apply_tool(s, "set_wall_finish", bad, library=LIB)
        assert e.value.code == "VALIDATION_ERROR"
    cleared = apply_tool(out.spec, "set_wall_finish", {"exterior_stain_ref": None}, library=LIB).spec
    assert cleared.finish is None and spec_hash(cleared, LIB) == spec_hash(s, LIB)


def test_set_roof_material_tool():
    s = fx.test_building()
    out = apply_tool(s, "set_roof_material", {"roof_material_ref": "TEST-ROOF-METAL", "color_code": "RR29"},
                     library=LIB)
    assert out.spec.finish == Finish(roof_material_ref="TEST-ROOF-METAL", roof_color_code="RR29")
    assert out.issues == []
    felt = apply_tool(out.spec, "set_roof_material", {"roof_material_ref": "TEST-ROOF-FELT"}, library=LIB)
    assert felt.spec.finish.roof_color_code is None and "väri poistettiin" in felt.summary
    assert codes(felt.issues) == ["ROOF_PITCH_MATERIAL"]
    keep = apply_tool(out.spec, "set_roof_material", {"roof_material_ref": "TEST-ROOF-METAL"}, library=LIB)
    assert keep.spec.finish.roof_color_code == "RR29"
    for bad in ({"roof_material_ref": "NOPE"}, {"roof_material_ref": "TEST-ROOF-METAL", "color_code": "XX"},
                {"roof_material_ref": "TEST-STAIN-EXT-RED"}, {"roof_material_ref": None, "color_code": "RR29"}, {}):
        with pytest.raises(ToolError) as e:
            apply_tool(s, "set_roof_material", bad, library=LIB)
        assert e.value.code == "VALIDATION_ERROR"
    cleared = apply_tool(out.spec, "set_roof_material", {"roof_material_ref": None}, library=LIB).spec
    assert cleared.finish is None


def test_finish_lock():
    s = apply_tool(fx.test_building(), "set_roof_material", {"roof_material_ref": "TEST-ROOF-METAL"},
                   library=LIB).spec
    s = apply_tool(s, "set_lock", {"target": "field", "path": "finish.roof_material_ref"}, library=LIB).spec
    with pytest.raises(ToolError) as e:
        apply_tool(s, "set_roof_material", {"roof_material_ref": "TEST-ROOF-FELT"}, library=LIB)
    assert e.value.code == "LOCKED_FIELD"
    ok = apply_tool(s, "set_roof_material", {"roof_material_ref": "TEST-ROOF-FELT"}, confirm_locked=True, library=LIB)
    assert ok.spec.finish.roof_material_ref == "TEST-ROOF-FELT"


def test_list_components_new_categories():
    r = list_components(LIB, "finishes")
    assert r["total"] == 3 and r["catalog"]["catalog_version"] == "test-1"
    assert [x["id"] for x in list_components(LIB, "wall_stain")["items"]] == ["TEST-STAIN-EXT-RED",
                                                                              "TEST-STAIN-EXT-NOHEX"]
    assert [x["id"] for x in list_components(LIB, "finishes", subcategory="interior_stain")["items"]] == \
        ["TEST-STAIN-INT-WHITE"]
    assert [x["id"] for x in list_components(LIB, "roofing", pitch_deg=30)["items"]] == ["TEST-ROOF-METAL"]
    assert [x["id"] for x in list_components(LIB, "roofing", color="musta")["items"]] == ["TEST-ROOF-METAL",
                                                                                         "TEST-ROOF-FELT"]
    assert [x["id"] for x in list_components(LIB, "roofing", type="felt")["items"]] == ["TEST-ROOF-FELT"]
    assert run_list_components({"category": "interior_stain"}, LIB)["total"] == 1
    assert run_list_components({"category": "roofing", "color": "RR29"}, LIB)["items"][0]["colors"][0]["hex"] \
        == "#7A1F1A"
    with pytest.raises(ToolError):
        run_list_components({"category": "paints"}, LIB)


# ------------------------------------------------------------------ kustannukset

def test_finish_cost_lines():
    s = finished()
    m = generate_model(s, LIB)
    lines, issues, _ = component_cost_lines(m, LIB)
    by = {l.category: l for l in lines}
    ext = m.finish.surfaces[0]
    assert by["finishes"].unit in ("l", "kpl")
    fin = [l for l in lines if l.category == "finishes"]
    assert len(fin) == 2
    l_ext = next(l for l in fin if "TEST-STAIN-EXT-RED" in l.description)
    assert l_ext.unit == "l" and math.isclose(l_ext.quantity, ext.liters) and math.isclose(l_ext.total_eur,
                                                                                         ext.liters * 20.0)
    l_int = next(l for l in fin if "TEST-STAIN-INT-WHITE" in l.description)
    assert l_int.unit == "kpl" and l_int.quantity == math.ceil(m.finish.surfaces[1].liters / 2.7)
    roof = by["roofing"]
    assert roof.unit == "m2" and math.isclose(roof.quantity, m.finish.roofing.area_m2)
    assert math.isclose(roof.total_eur, m.finish.roofing.area_m2 * 15.0, abs_tol=0.01) and roof.is_example_price
    assert issues == []
    # puuttuva hinta ja väärä hintayksikkö → "hinta puuttuu" -rivi + COMPONENT_PRICE_MISSING
    m2 = generate_model(finished(ext="TEST-STAIN-EXT-NOHEX", int_=None, roof="TEST-ROOF-TILE", color=None), LIB)
    lines2, issues2, _ = component_cost_lines(m2, LIB)
    assert [l.total_eur for l in lines2 if l.category == "roofing"] == [0.0]
    assert all("hinta puuttuu" in l.description for l in lines2)
    assert codes(issues2).count("COMPONENT_PRICE_MISSING") == 2
    plan = optimize_cutting(m.logs, LIB)
    cb = calculate_costs(m.logs, plan, load_pricing(), library=LIB, spec=s, model=m)
    assert {"finishes", "roofing"} <= {l.category for l in cb.internal_lines}

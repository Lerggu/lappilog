"""Schema 1.4: kantavat rakenteet (kattoristikot, kattoparret + harjapalkki, orret, vasat, pilarit, palkit).

Kirjasto: manufacturers/structural/structural.json (luonnos, ei jännevälitaulukoita) ja manufacturers/vaara/pricing.json
(ESIMERKKIHINNAT). Jännevälitaulukon hakua testataan tests/-hakemistossa luodulla TESTItaulukolla (ei oikea taulukko).
"""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

import pytest

from logengine import fixtures as fx
from logengine.costs import calculate_costs, load_pricing
from logengine.costs.calc import structure_cost_lines
from logengine.generate import canonical_spec_json, generate_model, spec_hash
from logengine.library import DEFAULT_DIR, load_library
from logengine.model import (BuildingSpec, DesignStatus, Floor, GeneratedModel, RoofStructure, Severity,
                             StructureResult)
from logengine.ops import TOOLS, ToolError, apply_tool, validate_args
from logengine.optimize import optimize_cutting
from logengine.structure import load_structural, positions
from logengine.validate import validate_spec

LIB = load_library()
GOLDEN = Path(__file__).parent / "golden" / "test_building_model.json"


def tool(spec: BuildingSpec, name: str, args: dict, **kw) -> BuildingSpec:
    return apply_tool(spec, name, args, library=kw.pop("library", LIB), **kw).spec


def with_system(system: str, spec: BuildingSpec | None = None, **args) -> BuildingSpec:
    return tool(spec or fx.test_building(), "set_roof_structure", {"system": system, **args})


def kinds(m: GeneratedModel) -> Counter:
    return Counter(x.kind for x in m.structure.members)


def codes(issues, sev=None) -> set[str]:
    return {i.code for i in issues if sev is None or i.severity == sev}


def template(tid: str, **params) -> BuildingSpec:
    return tool(BuildingSpec(id="t", floors=[Floor(id="F0")]), "create_from_template", {"template_id": tid, **params})


# ------------------------------------------------------------------ yhteensopivuus

def test_spec_without_structure_unchanged_hash_and_golden():
    s = fx.test_building()
    d = json.loads(canonical_spec_json(s))
    assert "structure" not in d["roof"] and "columns" not in d and "beams" not in d
    assert d["schema_version"] == "1.1"
    old = s.model_copy(update={"schema_version": "1.3"})
    assert spec_hash(old, LIB) == spec_hash(s, LIB)
    m = generate_model(s, LIB)
    assert m.structure is None and "structure" not in m.model_dump(mode="json")
    assert m.schema_version == "1.1"
    # §17-kultainen malli bitilleen ennallaan (sama kuin test_generate_golden.py)
    cur = json.dumps(m.model_dump(mode="json"), ensure_ascii=False, indent=1) + "\n"
    assert GOLDEN.read_text(encoding="utf-8") == cur


def test_structure_changes_hash_and_version():
    s = with_system("rafters")
    assert spec_hash(s, LIB) != spec_hash(fx.test_building(), LIB)
    m = generate_model(s, LIB)
    assert m.schema_version == "1.4"
    assert json.loads(canonical_spec_json(s))["roof"]["structure"]["system"] == "rafters"
    # rakennekirjaston sisältö kuuluu hashiin vain, kun rakenteita käytetään
    assert spec_hash(fx.test_building(), LIB) == spec_hash(fx.test_building(), load_library(structural_dir=Path("/nonexistent")))
    assert spec_hash(s, LIB) != spec_hash(s, load_library(structural_dir=Path("/nonexistent")))


def test_deterministic():
    for system in ("trusses", "rafters", "purlins"):
        s = with_system(system)
        a = generate_model(s, LIB).model_dump_json()
        b = generate_model(BuildingSpec.model_validate_json(s.model_dump_json()), LIB).model_dump_json()
        assert a == b


# ------------------------------------------------------------------ määrät ja geometria (§17-testirakennus)

def test_positions_spacing_never_exceeds_nominal():
    assert positions(0, 900, 900) == [0, 900]
    assert positions(0, 901, 900) == [0, 450.5, 901]
    assert positions(5, 5, 600) == [5]
    for a, b, s in ((226, 7774, 900), (0, 12345, 600), (10, 20, 1200)):
        p = positions(a, b, s)
        assert p[0] == a and math.isclose(p[-1], b)
        assert all(y - x <= s + 1e-9 for x, y in zip(p, p[1:]))


def test_rafters_gable_counts_and_spacing_change():
    m = generate_model(with_system("rafters"), LIB)
    st = m.structure
    # harja y-suuntaan, päädyt hirttä (202 mm): parret 226 … 7774 mm k900 → 10 kohtaa × 2 lapetta
    assert kinds(m) == Counter({"rafter": 20, "verge_rafter": 4, "ridge_beam": 1})
    ys = sorted({x.start.y for x in st.members if x.kind == "rafter"})
    assert ys[0] == 226.0 and ys[-1] == 7774.0 and len(ys) == 10
    r = next(x for x in st.members if x.id == "RS-A-R01-S1")
    assert r.section_id == "c24-48x198" and r.width_mm == 48 and r.height_mm == 198
    assert r.length_mm == pytest.approx(3500 / math.cos(math.radians(30)), abs=0.2)   # (3000 + 500) / cos 30°
    assert r.volume_m3 == pytest.approx(0.048 * 0.198 * r.length_mm / 1000, rel=1e-4)
    assert "RS-A-RB" in r.depends_on and any(d.startswith("RF-A") for d in r.depends_on)
    rb = next(x for x in st.members if x.kind == "ridge_beam")
    assert rb.length_mm == 8000 and rb.span_mm == 7596 and rb.section_id == "gl30c-90x270"
    # k600 → 14 kohtaa
    m6 = generate_model(with_system("rafters", spacing_mm=600), LIB)
    assert kinds(m6)["rafter"] == 28 and m6.structure.spacing_mm == 600
    conn = {x.ref: x.quantity for x in m.structure.materials if x.category == "connector"}
    assert conn == {"rafter_tie": 24, "ridge_hanger": 20, "beam_bracket": 2}


def test_rafter_top_face_on_roof_line():
    m = generate_model(with_system("rafters"), LIB)
    r = next(x for x in m.structure.members if x.id == "RS-A-R01-S1")
    # yläpinta = keskiöakseli + up · h/2 → räystään pää kattolinjalla (z = T − o·tan)
    top0 = (r.start.x + r.up.x * 99, r.start.z + r.up.z * 99)
    assert top0[0] == pytest.approx(-500, abs=0.2)
    assert top0[1] == pytest.approx(m.roof.eave_z_mm, abs=0.2)
    assert r.up.z == pytest.approx(math.cos(math.radians(30)), abs=1e-6)


def test_trusses_schedule_and_json_shape():
    m = generate_model(with_system("trusses"), LIB)
    st = m.structure
    assert kinds(m) == Counter({"truss": 10, "verge_rafter": 4})
    row = st.trusses[0]
    assert (row.truss_type, row.count, row.span_mm, row.pitch_deg, row.spacing_mm) == ("gable", 10, 6000, 30, 900)
    assert row.actual_spacing_mm <= 900 and row.overhang_mm == 500
    t = next(x for x in st.members if x.kind == "truss")
    assert t.section_id is None and t.width_mm is None and t.volume_m3 is None   # valmistaja mitoittaa
    assert len(t.outline) == 3 and len(t.bottom_chord) == 2
    assert t.outline[1].z == m.roof.ridge_z_mm and t.outline[0].z == m.roof.eave_z_mm
    assert t.bottom_chord[0].z == m.roof.base_z_mm and t.render_width_mm > 0
    assert codes(m.issues, Severity.blocks_production) >= {"STRUCTURE_TRUSS_DESIGN_BY_MANUFACTURER",
                                                          "STRUCTURE_SIZING_REQUIRED"}
    mat = next(x for x in st.materials if x.category == "truss")
    assert mat.quantity == 10 and mat.unit == "kpl" and mat.span_mm == 6000


def test_purlins_gable():
    m = generate_model(with_system("purlins"), LIB)
    assert kinds(m) == Counter({"purlin": 4, "ridge_purlin": 1})
    rp = next(x for x in m.structure.members if x.kind == "ridge_purlin")
    # harjaorsi kulkee räystäästä räystääseen (päätyräystäät), tukeutuu hirsipäätyihin
    assert rp.length_mm == 9000 and rp.span_mm == 7596
    assert rp.start.z + rp.height_mm / 2 == pytest.approx(m.roof.ridge_z_mm, abs=0.2)
    assert {x.ref for x in m.structure.materials if x.category == "glulam"} == {"gl30c-115x270"}
    # pienempi orsiväli → enemmän orsia
    assert kinds(generate_model(with_system("purlins", spacing_mm=600), LIB))["purlin"] > 4


def test_shed_and_flat_roofs():
    shed = tool(fx.test_building(), "set_roof_type", {"type": "shed", "ridge_axis": "y"})
    for system, want in (("rafters", {"rafter", "verge_rafter"}), ("trusses", {"truss"}), ("purlins", {"purlin"})):
        m = generate_model(with_system(system, shed), LIB)
        assert set(kinds(m)) == want, system
    mt = generate_model(with_system("trusses", shed), LIB)
    assert mt.structure.trusses[0].truss_type == "mono"
    assert len(next(x for x in mt.structure.members if x.kind == "truss").outline) == 2
    flat = tool(fx.test_building(), "set_roof_type", {"type": "flat"})
    mf = generate_model(with_system("rafters", flat), LIB)
    assert set(kinds(mf)) == {"joist"}
    j = mf.structure.members[0]
    assert j.section_id == "c24-48x223" and j.start.z + j.height_mm / 2 == pytest.approx(mf.roof.base_z_mm)
    assert generate_model(with_system("trusses", flat), LIB).structure.trusses[0].truss_type == "flat"
    with pytest.raises(ToolError) as e:
        with_system("purlins", flat)
    assert e.value.code == "VALIDATION_ERROR"
    # katto vaihdetaan tasakatoksi orsien jälkeen → varoitus, ei osia
    s = tool(with_system("purlins"), "set_roof_type", {"type": "flat"})
    m = generate_model(s, LIB)
    assert "STRUCTURE_SYSTEM_UNSUPPORTED" in codes(m.issues) and not m.structure.members


@pytest.mark.parametrize("shape,extra", [
    ("L", {"main_depth_mm": 4000, "wing_width_mm": 3000, "wing_position": "left"}),
    ("T", {"main_depth_mm": 4000, "wing_width_mm": 3000, "wing_offset_mm": 3000}),
    ("U", {"main_depth_mm": 4000, "wing_width_mm": 2500}),
])
@pytest.mark.parametrize("system", ["trusses", "rafters", "purlins"])
def test_shapes_with_wings(shape, extra, system):
    s = tool(BuildingSpec(id="s", floors=[Floor(id="F0")]), "create_building",
             {"width_mm": 9000, "depth_mm": 8000, "shape": shape, **extra})
    m = generate_model(with_system(system, s), LIB)
    wings = {w.id for w in s.roof.wings}
    got = {x.wing_id for x in m.structure.members}
    assert got == wings, (got, wings)
    assert "STRUCTURE_VALLEY_SIMPLIFIED" in codes(m.issues)
    ids = [x.id for x in m.structure.members]
    assert len(ids) == len(set(ids))
    if system == "trusses":
        assert {r.wing_id for r in m.structure.trusses} == wings
    if system == "rafters":
        assert kinds(m)["valley_rafter"] == 2 * (len(wings) - 1)


def test_system_none_and_removal():
    m = generate_model(with_system("none"), LIB)
    assert m.structure.members == [] and m.structure.materials == []
    assert "ROOF_STRUCTURE_NOT_DESIGNED" in codes(m.issues, Severity.warning)
    with pytest.raises(ToolError):
        with_system("none", spacing_mm=600)
    # järjestelmän vaihto palauttaa järjestelmäkohtaiset valinnat, säilyttää aluskatteen
    s = with_system("rafters", member_section="c24-48x223", underlay="none")
    s2 = with_system("trusses", s)
    assert s2.roof.structure.member_section is None and s2.roof.structure.underlay == "none"
    s3 = with_system("rafters", s, spacing_mm=1200)
    assert s3.roof.structure.member_section == "c24-48x223" and s3.roof.structure.spacing_mm == 1200


def test_sheathing_and_underlay_quantities():
    m = generate_model(with_system("rafters"), LIB)
    area = m.roof.area_m2
    q = {x.ref: (x.quantity, x.unit) for x in m.structure.materials if x.category in ("sheathing", "underlay")}
    assert q["boards-23x100"] == (round(area * 1.10, 3), "m2")
    assert q["underlay-membrane"] == (round(area * 1.10, 3), "m2")
    mb = generate_model(with_system("rafters", sheathing="battens"), LIB)
    qb = {x.ref: x for x in mb.structure.materials if x.category == "sheathing"}
    assert qb["battens-32x100"].quantity == pytest.approx(area / 0.35, abs=0.01)
    assert "counter-battens-22x50" in qb and "boards-23x100" not in qb
    mn = generate_model(with_system("rafters", sheathing="none", underlay="none"), LIB)
    assert not [x for x in mn.structure.materials if x.category in ("sheathing", "underlay")]


# ------------------------------------------------------------------ pilarit ja palkit

def canopy() -> BuildingSpec:
    s = tool(fx.test_building(), "add_terrace", {"x_mm": 0, "y_mm": -2000, "width_mm": 6000, "depth_mm": 2000})
    s = tool(s, "add_column", {"x_mm": 100, "y_mm": -1900, "section_id": "gl30c-140x140", "purpose": "terrace_canopy"})
    s = tool(s, "add_column", {"x_mm": 5900, "y_mm": -1900, "section_id": "gl30c-140x140", "purpose": "terrace_canopy"})
    return tool(s, "add_beam", {"start": {"x": 0, "y": -1900}, "end": {"x": 6000, "y": -1900},
                                "section_id": "gl30c-90x270", "support_ids": ["C1", "C2"], "top_z_mm": 2400})


def test_columns_and_beams():
    s = canopy()
    assert [c.id for c in s.columns] == ["C1", "C2"] and s.beams[0].id == "B1"
    m = generate_model(s, LIB)
    assert m.schema_version == "1.4" and m.structure.system is None
    by = {x.id: x for x in m.structure.members}
    assert by["C1"].kind == "column" and by["C1"].source == "user"
    assert by["C1"].length_mm == 2400 - 270          # automaattinen: palkin alapintaan
    assert by["C1"].depends_on == ["B1"] and by["B1"].depends_on == ["C1", "C2"]
    assert by["B1"].start.z == 2400 - 135 and by["B1"].span_mm == 6000
    mat = {x.key: x.quantity for x in m.structure.materials}
    assert mat["columns_beams:connector:column_base"] == 2 and mat["columns_beams:connector:beam_bracket"] == 2
    assert "columns_beams:connector:settlement_adjuster" not in mat      # terassin pilarit rungon ulkopuolella
    # pilari rungon sisällä → säätöjalka + huomautus
    s2 = tool(s, "add_column", {"x_mm": 3000, "y_mm": 4000, "section_id": "gl30c-140x140", "purpose": "ridge_support"})
    m2 = generate_model(s2, LIB)
    c3 = next(x for x in m2.structure.members if x.id == "C3")
    assert c3.length_mm == pytest.approx(m2.roof.ridge_z_mm, abs=0.5)    # kattolinjaan harjan kohdalla
    assert "STRUCTURE_SETTLEMENT_ALLOWANCE" in codes(m2.issues)
    assert any(x.key == "columns_beams:connector:settlement_adjuster" for x in m2.structure.materials)
    assert {c.target for c in m2.structure.sizing} >= {"C1", "C2", "C3", "B1"}


def test_update_and_remove_member():
    s = canopy()
    s2 = tool(s, "update_structural_member", {"member_id": "C1", "x_mm": 200, "height_mm": 2000})
    c1 = next(c for c in s2.columns if c.id == "C1")
    assert (c1.x_mm, c1.height_mm) == (200, 2000)
    s3 = tool(s2, "update_structural_member", {"member_id": "C1", "height_mm": None})
    assert next(c for c in s3.columns if c.id == "C1").height_mm is None
    with pytest.raises(ToolError):      # palkin kenttä pilarille
        tool(s, "update_structural_member", {"member_id": "C1", "start": {"x": 0, "y": 0}})
    with pytest.raises(ToolError) as e:
        tool(s, "update_structural_member", {"member_id": "RS-A-R01-S1", "x_mm": 0})
    assert e.value.code == "NOT_FOUND"
    out = apply_tool(s, "remove_structural_member", {"member_id": "C1"}, library=LIB)
    assert [c.id for c in out.spec.columns] == ["C2"] and out.spec.beams[0].support_ids == ["C2"]
    assert "B1" in out.summary
    s4 = tool(out.spec, "remove_structural_member", {"member_id": "B1"})
    s5 = tool(s4, "remove_structural_member", {"member_id": "C2"})
    assert not s5.columns and not s5.beams
    assert generate_model(s5, LIB).structure is None    # tyhjä → 1.4-tulos pois
    assert spec_hash(s5, LIB) == spec_hash(tool(fx.test_building(), "add_terrace",
                                                {"x_mm": 0, "y_mm": -2000, "width_mm": 6000, "depth_mm": 2000}), LIB)


def test_member_validation():
    s = fx.test_building()
    bad = [
        ("add_column", {"x_mm": 0, "y_mm": 0, "section_id": "c24-48x198"}),            # ei pilariprofiili
        ("add_column", {"x_mm": 0, "y_mm": 0, "section_id": "nope"}),
        ("add_beam", {"start": {"x": 0, "y": 0}, "end": {"x": 50, "y": 0}, "section_id": "gl30c-90x270"}),
        ("add_beam", {"start": {"x": 0, "y": 0}, "end": {"x": 3000, "y": 0}, "section_id": "gl30c-90x270",
                      "support_ids": ["C9"]}),
        ("set_roof_structure", {"system": "trusses", "member_section": "c24-48x198"}),
        ("set_roof_structure", {"system": "rafters", "purlin_section": "gl30c-115x270"}),
        ("set_roof_structure", {"system": "rafters", "member_section": "gl30c-140x140"}),
        ("set_roof_structure", {"system": "rafters", "snow_load_kn_m2": 2.5}),           # lähde puuttuu
        ("set_roof_structure", {"system": "rafters", "spacing_mm": 100}),
        ("set_roof_structure", {"system": "steel"}),
        ("set_roof_structure", {"system": "rafters", "unknown": 1}),
        ("add_column", {"x_mm": float("nan"), "y_mm": 0, "section_id": "gl30c-140x140"}),
    ]
    for name, args in bad:
        with pytest.raises(ToolError) as e:
            apply_tool(s, name, args, library=LIB)
        assert e.value.code == "VALIDATION_ERROR", (name, args)
    for name in ("set_roof_structure", "add_column", "add_beam", "update_structural_member", "remove_structural_member"):
        assert TOOLS[name].kind == "mutate" and TOOLS[name].input_schema["additionalProperties"] is False


def test_limits_and_create_building_clears_members():
    s = canopy()
    s2 = tool(s, "create_building", {"width_mm": 7000, "depth_mm": 9000})
    assert not s2.columns and not s2.beams and s2.roof.structure is None
    s3 = with_system("rafters", s)
    s4 = tool(s3, "create_building", {"width_mm": 7000, "depth_mm": 9000})
    assert s4.roof.structure.system.value == "rafters"   # järjestelmävalinta säilyy
    many = BuildingSpec.model_validate({**fx.test_building().model_dump(mode="json"), "columns": [
        {"id": f"C{i}", "x_mm": 100 * i, "y_mm": 0, "section_id": "gl30c-140x140"} for i in range(60)]})
    with pytest.raises(ToolError) as e:
        tool(many, "add_column", {"x_mm": 0, "y_mm": 0, "section_id": "gl30c-140x140"})
    assert "pilareita" in e.value.message


def test_locks_and_approval_invalidation():
    s = with_system("rafters").model_copy(update={"status": DesignStatus.structural_approved})
    out = apply_tool(s, "set_roof_structure", {"system": "trusses"}, library=LIB)
    assert out.spec.status == DesignStatus.draft and "Hyväksynnät mitätöity" in out.summary
    locked = tool(fx.test_building(), "set_lock", {"target": "roof"})
    with pytest.raises(ToolError) as e:
        apply_tool(locked, "set_roof_structure", {"system": "rafters"}, library=LIB)
    assert e.value.code == "LOCKED_FIELD"
    s = canopy()
    s = BuildingSpec.model_validate({**s.model_dump(mode="json"),
                                     "columns": [{**c.model_dump(mode="json"), "locked": c.id == "C1"} for c in s.columns]})
    with pytest.raises(ToolError) as e:
        apply_tool(s, "update_structural_member", {"member_id": "C1", "x_mm": 300}, library=LIB)
    assert e.value.code == "LOCKED_FIELD"
    assert apply_tool(s, "update_structural_member", {"member_id": "C1", "x_mm": 300}, library=LIB,
                      confirm_locked=True).spec.columns[0].x_mm == 300
    with pytest.raises(ToolError):
        apply_tool(s, "remove_structural_member", {"member_id": "C1"}, library=LIB)
    lk = tool(fx.test_building(), "set_lock", {"target": "field", "path": "roof.pitch_deg"})
    assert tool(lk, "set_roof_structure", {"system": "rafters"}).roof.structure is not None


# ------------------------------------------------------------------ mitoitus ja lumikuorma

def test_sizing_requires_engineer_without_table():
    m = generate_model(with_system("rafters"), LIB)
    assert all(c.result == "not_checked" and c.allowed_span_mm is None for c in m.structure.sizing)
    assert {c.target for c in m.structure.sizing} == {"A:rafter", "RS-A-RB"}
    i = next(i for i in m.issues if i.code == "STRUCTURE_SIZING_REQUIRED")
    assert i.severity == Severity.blocks_production and "rakennesuunnittelijan mitoituksen" in i.message
    assert "SNOW_LOAD_UNKNOWN" in codes(m.issues, Severity.warning)
    assert m.structure.snow_load_kn_m2 is None and m.structure.snow_load_status.value == "missing"
    assert m.production_blocked


def test_snow_load_from_designer():
    s = with_system("rafters", snow_load_kn_m2=2.5, snow_load_source="Rakennesuunnittelija (testi)",
                    snow_load_country="FI")
    m = generate_model(s, LIB)
    assert "SNOW_LOAD_UNKNOWN" not in codes(m.issues)
    # OQ-ST-002: s_k on käyttäjän/suunnittelijan syöttämä (user_entered), lähde tallennettu
    assert m.structure.snow_load_kn_m2 == 2.5 and m.structure.snow_load_status.value == "user_entered"
    assert m.structure.snow_load_source == "Rakennesuunnittelija (testi)"
    assert all(c.snow_load_kn_m2 == 2.5 for c in m.structure.sizing if c.member_kind == "rafter")


def test_span_table_lookup_with_test_table(tmp_path):
    """TESTItaulukko (keksityt luvut, vain hakulogiikan testiin; ei käytetä missään muualla)."""
    data = json.loads((DEFAULT_DIR / "structural" / "structural.json").read_text(encoding="utf-8"))
    data["span_tables"] = [
        {"id": "TEST-TABLE", "name": "TESTI", "source": "pytest (keksitty)", "status": "preliminary",
         "member_kind": "rafter",
         "rows": [{"section_id": "c24-48x198", "spacing_mm": 900, "snow_load_kn_m2": 3.0, "max_span_mm": 3500},
                  {"section_id": "c24-48x198", "spacing_mm": 600, "snow_load_kn_m2": 3.0, "max_span_mm": 2500}]},
        {"id": "TEST-SIMULATED", "source": "x", "status": "simulated", "member_kind": "rafter",
         "rows": [{"section_id": "c24-48x198", "spacing_mm": 900, "snow_load_kn_m2": 3.0, "max_span_mm": 99999}]},
    ]
    d = tmp_path / "structural"
    d.mkdir()
    (d / "structural.json").write_text(json.dumps(data), encoding="utf-8")
    lib = load_library(structural_dir=d)
    snow = {"snow_load_kn_m2": 2.0, "snow_load_source": "testi", "snow_load_country": "FI"}
    m = generate_model(tool(fx.test_building(), "set_roof_structure", {"system": "rafters", **snow}, library=lib), lib)
    chk = next(c for c in m.structure.sizing if c.target == "A:rafter")
    assert (chk.result, chk.allowed_span_mm, chk.table_id) == ("within_table", 3500, "TEST-TABLE")
    # harjapalkille ei taulukkoa → vaatii mitoituksen
    assert next(c for c in m.structure.sizing if c.target == "RS-A-RB").result == "not_checked"
    # k600 → pienempi taulukon jänneväli ylittyy (2899 > 2500)
    m6 = generate_model(tool(fx.test_building(), "set_roof_structure", {"system": "rafters", "spacing_mm": 600, **snow},
                             library=lib), lib)
    c6 = next(c for c in m6.structure.sizing if c.target == "A:rafter")
    assert c6.result == "exceeds_table" and "STRUCTURE_SPAN_EXCEEDS_TABLE" in codes(m6.issues)
    # ilman lumikuormaa taulukkoa ei käytetä
    m0 = generate_model(tool(fx.test_building(), "set_roof_structure", {"system": "rafters"}, library=lib), lib)
    assert next(c for c in m0.structure.sizing if c.target == "A:rafter").result == "not_checked"


def test_missing_structural_library(tmp_path):
    lib = load_library(structural_dir=tmp_path / "none")
    assert lib.structural.sections == []
    s = fx.test_building()
    s.roof = s.roof.model_copy(update={"structure": RoofStructure(system="rafters")})
    s = BuildingSpec.model_validate(s.model_dump(mode="json"))
    m = generate_model(s, lib)
    assert "STRUCTURE_DEFAULTS_MISSING" in codes(m.issues) and m.structure.members == []
    assert load_structural(tmp_path / "none").version == "none"


# ------------------------------------------------------------------ kustannukset

def _costs(spec: BuildingSpec, pricing: dict | None = None):
    m = generate_model(spec, LIB)
    plan = optimize_cutting(m.logs, LIB, time_limit_s=1)
    return calculate_costs(m.logs, plan, pricing or load_pricing(), library=LIB, spec=spec, model=m), m


def test_costs_structure_lines_and_roof_without_double_counting():
    base, m0 = _costs(fx.test_building())
    c, m = _costs(with_system("rafters"))
    roof0 = next(l for l in base.internal_lines if l.category == "roof")
    roof = next(l for l in c.internal_lines if l.category == "roof")
    assert roof0.unit_price_eur == 95.0 and roof.unit_price_eur == 57.0 and roof.quantity == roof0.quantity
    st = [l for l in c.internal_lines if l.category == "roof_structure"]
    # Puumestan vähittäishinnat (D-019) eivät ole esimerkkejä; liimapuu, ristikot ja kiinnikkeet ovat
    assert st and any(l.is_example_price for l in st)
    sawn = next(l for l in st if "48 × 198" in l.description)
    assert sawn.unit == "jm" and sawn.unit_price_eur == 4.66 and not sawn.is_example_price   # Puumesta 5,85 € sis. alv
    glulam = next(l for l in st if "GL30c" in l.description)
    assert glulam.unit == "m3" and glulam.unit_price_eur == 950.0
    assert any(l.unit == "kpl" and "kiinnike" in l.description.lower() for l in st)
    assert not c.issues
    # system none → kattorivi koko €/m²-hinnalla, ei rakennerivejä
    cn, _ = _costs(with_system("none"))
    assert next(l for l in cn.internal_lines if l.category == "roof").unit_price_eur == 95.0
    assert not [l for l in cn.internal_lines if l.category == "roof_structure"]


def test_truss_price_bands_and_missing_prices():
    c, m = _costs(with_system("trusses"))
    t = next(l for l in c.internal_lines if l.category == "roof_structure" and "ristikko" in l.description.lower())
    assert (t.quantity, t.unit, t.unit_price_eur) == (10, "kpl", 95.0)       # jänneväli 6 000 → ≤ 6 000 -kaista
    # yli 10 m jänneväli → hinnastossa null → tarjouksella (summa 0 + STRUCTURE_PRICE_MISSING)
    big = tool(fx.test_building(), "update_building_dimensions", {"width_mm": 11000})
    cb, _ = _costs(with_system("trusses", big))
    tb = next(l for l in cb.internal_lines if l.category == "roof_structure" and "ristikko" in l.description.lower())
    assert tb.total_eur == 0 and not tb.is_example_price
    miss = [i for i in cb.issues if i.code == "STRUCTURE_PRICE_MISSING"]
    assert miss and miss[0].entity_id == "roof:truss:gable:A"
    # hinnasto ilman structure-osiota → tiedoston esimerkkihinnat, merkitty
    p = load_pricing()
    p.pop("structure")
    cf, _ = _costs(with_system("rafters"), p)
    assert all("ESIMERKKI-oletushinta" in l.description for l in cf.internal_lines if l.category == "roof_structure")
    # hinnasto ilman roof_excl_structure-riviä → esimerkkioletus 57 €/m², merkitty
    p2 = load_pricing()
    p2["items"].pop("roof_excl_structure")
    c2, _ = _costs(with_system("rafters"), p2)
    r2 = next(l for l in c2.internal_lines if l.category == "roof")
    assert r2.unit_price_eur == 57.0 and "ESIMERKKI" in r2.description and r2.is_example_price


def test_columns_cost_category():
    c, m = _costs(canopy())
    cats = {l.category for l in c.internal_lines}
    assert "structural_members" in cats and "roof_structure" not in cats
    lines, issues = structure_cost_lines(m, load_pricing(), LIB)
    assert sum(l.total_eur for l in lines) > 0 and not issues
    # katto ei muutu (ei kattorakennetta)
    assert next(l for l in c.internal_lines if l.category == "roof").unit_price_eur == 95.0


# ------------------------------------------------------------------ pohjamallit

def test_templates_have_default_structure():
    from logengine.templates import TEMPLATES
    want = {"rantasauna": "purlins", "aitta": "purlins", "autotalli": "trusses", "katos": "trusses",
            "konehalli": "trusses", "vapaa-ajan-asunto-3mh": "trusses"}
    for tid in TEMPLATES:
        s = template(tid)
        assert s.roof.structure is not None, tid
        assert s.roof.structure.system.value == want.get(tid, "rafters"), tid
        m = generate_model(s, LIB)
        assert m.structure.members, tid
        assert "STRUCTURE_SIZING_REQUIRED" in codes(m.issues, Severity.blocks_production)
    # orsioletus tasakatolla → parret (vasat)
    s = template("rantasauna", roof_type="flat")
    assert s.roof.structure.system.value == "rafters"
    assert set(kinds(generate_model(s, LIB))) == {"joist"}


def test_validate_spec_matches_generate():
    s = with_system("trusses", canopy())
    assert codes(validate_spec(s, LIB)) == codes(generate_model(s, LIB).issues)


def test_tool_schema_roundtrip():
    a = validate_args("set_roof_structure", {"system": "purlins", "spacing_mm": 1200, "purlin_section": "gl30c-115x270"})
    assert a.system.value == "purlins"
    assert set(TOOLS["set_roof_structure"].input_schema["properties"]) >= {"system", "spacing_mm", "member_section",
                                                                          "ridge_section", "purlin_section"}
    assert isinstance(StructureResult().members, list)

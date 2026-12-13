"""Lumikuorma (OQ-ST-002), NR-ristikoiden sääntötarkistus ja moduulimitoitetut pohjamallit (katos, varasto,
konehalli).

Lähteet (rakennekirjasto manufacturers/structural/structural.json ja maaprofiili FI):
- s_k-arvojoukko 2,0 / 2,5 / 2,75 / 3,0 / 3,5 kN/m²: YM:n asetus lumikuormista 6/16 (SFS-EN 1991-1-3 kansallinen liite),
- μ1: SFS-EN 1991-1-3 §5.3.2 taulukko 5.2,
- NR-vähimmäismitat: Rakennustieto, Naulalevyrakenteiden suunnitteluohje v1.0 (25.3.2024).
Testit eivät keksi arvoja: odotusarvot johdetaan samoista kirjaston säännöistä tai ovat lähteen taulukkoarvoja.
"""
from __future__ import annotations

import json
import math

import pytest

from logengine import fixtures as fx
from logengine.countries import ground_snow_load_source, ground_snow_load_values, load_country_profiles
from logengine.generate import canonical_spec_json, generate_model, spec_hash
from logengine.library import DEFAULT_DIR, load_library
from logengine.model import BuildingSpec, Severity
from logengine.ops import ToolError, apply_tool, run_list_templates
from logengine.structure import _by_span, roof_snow_load, snow_shape_mu1
from logengine.templates import TEMPLATES

LIB = load_library()
RULES = LIB.structural.snow_rules
FI_SK = [2.0, 2.5, 2.75, 3.0, 3.5]


def tool(spec, name, args, **kw):
    return apply_tool(spec, name, args, library=kw.pop("library", LIB), **kw).spec


def codes(issues, sev=None):
    return {i.code for i in issues if sev is None or i.severity == sev}


def snow_spec(sk=2.75, system="trusses", spec=None, country="FI", **kw):
    args = {"system": system, "snow_load_kn_m2": sk, "snow_load_source": "YM 6/16 kartta (testi)", **kw}
    return tool(spec or fx.test_building(), "set_roof_structure", args, country=country)


def lib_with(tmp_path, mutate):
    data = json.loads((DEFAULT_DIR / "structural" / "structural.json").read_text(encoding="utf-8"))
    mutate(data)
    d = tmp_path / "structural"
    d.mkdir()
    (d / "structural.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return load_library(structural_dir=d)


# ------------------------------------------------------------------ μ1 (SFS-EN 1991-1-3 taulukko 5.2)

@pytest.mark.parametrize("alpha,mu", [(0, 0.8), (15, 0.8), (30, 0.8), (45, 0.4), (60, 0.0), (70, 0.0)])
def test_mu1_table_boundaries(alpha, mu):
    assert snow_shape_mu1(alpha, RULES) == pytest.approx(mu, abs=1e-12)


def test_mu1_continuous_and_monotonic():
    assert snow_shape_mu1(30.0001, RULES) == pytest.approx(0.8, abs=1e-5)
    assert snow_shape_mu1(59.9999, RULES) == pytest.approx(0.0, abs=1e-5)
    vals = [snow_shape_mu1(a / 2, RULES) for a in range(0, 141)]
    assert all(a >= b for a, b in zip(vals, vals[1:]))
    # lineaarinen väli: 0,8 · (60 − α) / 30
    for a in (31, 40, 50, 59):
        assert snow_shape_mu1(a, RULES) == pytest.approx(0.8 * (60 - a) / 30)


def test_mu1_rules_from_library_not_invented():
    src = RULES["source"]
    assert RULES["status"] == "source_published" and "SFS-EN 1991-1-3" in src["standard"]
    assert src["recorded_on"] and src["agent_verified"] is False and src["verification_note"]
    assert snow_shape_mu1(10, {}) is None and snow_shape_mu1(10, {"mu1": {"flat_value": 0.8}}) is None
    assert roof_snow_load(2.0, 30, {}) is None and roof_snow_load(None, 30, RULES) is None
    r = roof_snow_load(2.75, 45, RULES, source_sk="x", country="FI")
    assert (r.mu1, r.ce, r.ct, r.roof_kn_m2) == (0.4, 1.0, 1.0, 1.1)
    assert r.status.value == "preliminary" and r.ground_status.value == "user_entered"


# ------------------------------------------------------------------ s_k-validointi

def test_country_profile_snow_values_fi_only():
    assert ground_snow_load_values("FI") == FI_SK
    src = ground_snow_load_source("FI")
    assert "6/16" in src["title"] and "SFS-EN 1991-1-3" in src["standard"] and src["agent_verified"] is False
    for code, p in load_country_profiles().items():
        sl = p["snow_load"]
        assert sl["value"] is None and sl["status"] == "missing"      # paikkakuntakohtainen arvo ei ole profiilissa
        if code == "FI":
            assert sl["characteristic_ground_values_status"] == "source_published"
            assert sl["entry"]["status"] == "user_entered" and sl["entry"]["source_required"] is True
        else:
            assert sl["characteristic_ground_values_kn_m2"] is None and ground_snow_load_values(code) is None
            assert sl["characteristic_ground_values_status"] == "missing"
    assert ground_snow_load_values("ZZ") is None and ground_snow_load_values(None) is None


@pytest.mark.parametrize("sk", FI_SK)
def test_fi_allowed_values_accepted(sk):
    s = snow_spec(sk)
    st = s.roof.structure
    assert (st.snow_load_kn_m2, st.snow_load_country, st.snow_load_source) == (sk, "FI", "YM 6/16 kartta (testi)")
    m = generate_model(s, LIB)
    assert m.structure.snow_load_status.value == "user_entered" and m.structure.snow_load_kn_m2 == sk
    assert "SNOW_LOAD_UNKNOWN" not in codes(m.issues) and "SNOW_LOAD_NOT_IN_NATIONAL_SET" not in codes(m.issues)
    rsl = m.structure.roof_snow_load
    assert rsl.roof_kn_m2 == pytest.approx(round(0.8 * sk, 3)) and rsl.pitch_deg == 30 and rsl.country == "FI"


@pytest.mark.parametrize("sk", [1.5, 2.25, 2.6, 4.0, 10.0])
def test_fi_other_values_rejected(sk):
    with pytest.raises(ToolError) as e:
        snow_spec(sk)
    assert e.value.code == "VALIDATION_ERROR" and "2,75" in e.value.message
    assert e.value.details[0]["allowed"] == FI_SK and e.value.details[0]["loc"] == ["snow_load_kn_m2"]


def test_snow_load_country_rules():
    s = fx.test_building()
    # maa puuttuu (ei argumenttia eikä projektin maata) → virhe; ohjelma ei oleta maata
    with pytest.raises(ToolError) as e:
        snow_spec(2.5, country=None)
    assert e.value.details[0]["loc"] == ["snow_load_country"]
    # argumentti voittaa projektin maan; tuntematon maa ja pienet kirjaimet → virhe
    assert snow_spec(2.5, country=None, snow_load_country="FI").roof.structure.snow_load_country == "FI"
    for bad in ("ZZ", "fi", "FIN"):
        with pytest.raises(ToolError):
            snow_spec(2.5, country=None, snow_load_country=bad)
    # maa ilman lähteellistä arvojoukkoa: arvo hyväksytään tarkistamattomana (info)
    se = snow_spec(2.6, country="SE")
    m = generate_model(se, LIB)
    assert "SNOW_LOAD_NATIONAL_VALUES_MISSING" in codes(m.issues, Severity.info)
    # lähde pakollinen, arvo poistetaan yhdessä lähteen kanssa → maa poistuu
    with pytest.raises(ToolError):
        tool(s, "set_roof_structure", {"system": "trusses", "snow_load_kn_m2": 2.5}, country="FI")
    cleared = tool(snow_spec(2.5), "set_roof_structure",
                   {"system": "trusses", "snow_load_kn_m2": None, "snow_load_source": None})
    assert cleared.roof.structure.snow_load_kn_m2 is None and cleared.roof.structure.snow_load_country is None
    m0 = generate_model(cleared, LIB)
    assert "SNOW_LOAD_UNKNOWN" in codes(m0.issues, Severity.warning) and m0.structure.roof_snow_load is None
    # muu muutos säilyttää arvon ja maan (ei vaadi maata uudelleen)
    kept = tool(snow_spec(3.5), "set_roof_structure", {"system": "trusses", "spacing_mm": 600})
    assert (kept.roof.structure.snow_load_kn_m2, kept.roof.structure.snow_load_country) == (3.5, "FI")
    # järjestelmän vaihto säilyttää lumikuorman
    sw = tool(snow_spec(3.0), "set_roof_structure", {"system": "rafters"})
    assert (sw.roof.structure.snow_load_kn_m2, sw.roof.structure.snow_load_country) == (3.0, "FI")


def test_hand_edited_spec_outside_national_set_warns():
    s = snow_spec(2.5)
    d = s.model_dump(mode="json")
    d["roof"]["structure"]["snow_load_kn_m2"] = 2.6
    m = generate_model(BuildingSpec.model_validate(d), LIB)
    assert "SNOW_LOAD_NOT_IN_NATIONAL_SET" in codes(m.issues, Severity.warning)
    d["roof"]["structure"]["snow_load_country"] = None
    m2 = generate_model(BuildingSpec.model_validate(d), LIB)
    assert "SNOW_LOAD_COUNTRY_UNKNOWN" in codes(m2.issues, Severity.info)


def test_roof_snow_load_in_model_and_warnings():
    m = generate_model(snow_spec(2.75), LIB)
    rsl = m.structure.roof_snow_load
    assert (rsl.ground_kn_m2, rsl.mu1, rsl.ce, rsl.ct, rsl.roof_kn_m2) == (2.75, 0.8, 1.0, 1.0, 2.2)
    i = next(i for i in m.issues if i.code == "ROOF_SNOW_LOAD_PRELIMINARY")
    assert i.severity == Severity.warning and "2,20 kN/m²" in i.message and "ei mitoitus" in i.message
    # ristikkorivit kantavat lumikuorman tilausluonnokseen
    assert all(t.ground_snow_load_kn_m2 == 2.75 and t.roof_snow_load_kn_m2 == 2.2 for t in m.structure.trusses)
    # jyrkkä katto: μ1 pienenee (45° → 0,4); tasakatto: 0,8
    steep = tool(fx.test_building(), "set_roof_pitch", {"pitch_deg": 45})
    ms = generate_model(snow_spec(2.75, spec=steep), LIB)
    assert ms.structure.roof_snow_load.mu1 == 0.4 and ms.structure.roof_snow_load.roof_kn_m2 == 1.1
    flat = tool(fx.test_building(), "set_roof_type", {"type": "flat"})
    mf = generate_model(snow_spec(2.0, spec=flat), LIB)
    assert mf.structure.roof_snow_load.mu1 == 0.8 and mf.structure.roof_snow_load.pitch_deg == 0
    # AI ei voi asettaa lumikuormaa: arvo vaikuttaa vain käyttäjän kutsulla; malli ei koskaan päättele sitä
    assert generate_model(fx.test_building(), LIB).structure is None


def test_snow_rules_missing_in_library(tmp_path):
    lib = lib_with(tmp_path, lambda d: d.pop("snow_rules"))
    m = generate_model(tool(fx.test_building(), "set_roof_structure",
                            {"system": "trusses", "snow_load_kn_m2": 2.5, "snow_load_source": "x"},
                            library=lib, country="FI"), lib)
    assert m.structure.roof_snow_load is None and "ROOF_SNOW_RULES_MISSING" in codes(m.issues)
    assert m.structure.snow_load_kn_m2 == 2.5


def test_snow_country_hash_compatibility():
    """snow_load_country = None jätetään kanonisesta JSONista pois (aiempien 1.4-speksien hash ennallaan)."""
    s = tool(fx.test_building(), "set_roof_structure", {"system": "rafters"})
    assert "snow_load_country" not in canonical_spec_json(s)
    legacy = BuildingSpec.model_validate({**s.model_dump(mode="json")})
    d = legacy.model_dump(mode="json")
    d["roof"]["structure"].pop("snow_load_country")
    assert spec_hash(BuildingSpec.model_validate(d), LIB) == spec_hash(s, LIB)
    s2 = snow_spec(2.5)
    assert '"snow_load_country":"FI"' in canonical_spec_json(s2) and spec_hash(s2, LIB) != spec_hash(s, LIB)


# ------------------------------------------------------------------ NR-ristikot

def test_nr_rules_source_and_status():
    tr = LIB.structural.truss_rules
    src = tr["source"]
    assert tr["status"] == "source_published"
    assert src["publisher"] == "Rakennustieto Oy" and src["version"] == "1.0" and src["date"] == "2024-03-25"
    assert src["url"].startswith("https://tiedostot.rakennustieto.fi/") and src["agent_verified"] is False
    names = {t["id"]: t["name_fi"] for t in tr["truss_types"]}
    assert names["gable"] == "harjaristikko" and names["piggyback"] == "pukkiristikko"
    assert names["mono"] == "pulpettiristikko"
    # saksi-, käyttöullakko- ja kehäristikko: tyyppinimet KPR:n sivulta (omistajan valitsema toimittaja), ei geometriaa
    kpr = {t["id"]: t for t in tr["truss_types"] if t["id"] in ("scissor", "attic", "frame")}
    assert set(kpr) == {"scissor", "attic", "frame"} and all("kpr.fi" in t["source"] for t in kpr.values())


@pytest.mark.parametrize("key,span,want", [
    ("min_thickness_mm", 6000, 42), ("min_thickness_mm", 18000, 42), ("min_thickness_mm", 18001, 45),
    ("min_chord_height_mm", 5000, 68), ("min_chord_height_mm", 5001, 90),
    ("min_web_height_mm", 5000, 58), ("min_web_height_mm", 5001, 68)])
def test_nr_min_dimensions_by_span(key, span, want):
    assert _by_span(LIB.structural.truss_rules[key], span) == want


def test_nr_annotation_test_building():
    s = snow_spec(2.75)
    m = generate_model(s, LIB)
    t = m.structure.trusses[0]
    assert (t.truss_type, t.type_name_fi, t.span_mm) == ("gable", "harjaristikko", 6000)
    assert (t.min_thickness_mm, t.min_chord_height_mm, t.min_web_height_mm) == (42, 90, 68)
    assert t.height_mm == pytest.approx(3000 * math.tan(math.radians(30)), abs=0.1) and t.two_part is False
    nr = [i for i in m.issues if i.code.startswith("NR_")]
    assert {i.code for i in nr} == {"NR_TRUSS_MIN_DIMENSIONS"}
    assert all(i.severity not in (Severity.error, Severity.blocks_production) for i in nr)
    assert "Naulalevyrakenteiden suunnitteluohje" in nr[0].message


def test_nr_two_part_and_height_band():
    big = tool(fx.test_building(), "create_building", {"width_mm": 12000, "depth_mm": 8000, "ridge_axis": "y",
                                                       "roof_pitch_deg": 35})
    m = generate_model(tool(big, "set_roof_structure", {"system": "trusses"}), LIB)
    t = m.structure.trusses[0]
    assert t.height_mm == pytest.approx(6000 * math.tan(math.radians(35)), abs=0.1) and t.two_part is True
    assert "NR_TRUSS_TWO_PART" in codes(m.issues, Severity.warning)
    assert "STRUCTURE_SIZING_REQUIRED" in codes(m.issues, Severity.blocks_production)   # ennallaan
    band = tool(big, "set_roof_pitch", {"pitch_deg": 30})              # 6000 · tan 30° ≈ 3464 mm
    m2 = generate_model(tool(band, "set_roof_structure", {"system": "trusses"}), LIB)
    assert m2.structure.trusses[0].two_part is None and "NR_TRUSS_HEIGHT_LIMIT" in codes(m2.issues, Severity.info)
    # yläpaarre > 6 000 mm → jatkos/sormijatko (info)
    assert m2.structure.trusses[0].top_chord_length_mm > 6000 and "NR_TRUSS_CHORD_JOINT" in codes(m2.issues)


def test_nr_mono_truss():
    s = tool(fx.test_building(), "set_roof_type", {"type": "shed", "ridge_axis": "y"})
    s = tool(s, "set_roof_pitch", {"pitch_deg": 10})
    m = generate_model(tool(s, "set_roof_structure", {"system": "trusses"}), LIB)
    t = m.structure.trusses[0]
    assert t.truss_type == "mono" and t.type_name_fi == "pulpettiristikko"
    assert t.height_mm == pytest.approx(t.span_mm * math.tan(math.radians(10)), abs=0.1)


def test_nr_rule_overrides(tmp_path):
    def mut(d):
        d["truss_rules"]["typical_lumber"]["max_length_finger_jointed_mm"] = 3000
        d["system_defaults"]["truss_render"] = {"width_mm": 40, "height_mm": 60}
    lib = lib_with(tmp_path, mut)
    m = generate_model(tool(fx.test_building(), "set_roof_structure", {"system": "trusses"}, library=lib), lib)
    assert {"NR_TRUSS_CHORD_LENGTH", "NR_TRUSS_RENDER_BELOW_MIN"} <= codes(m.issues, Severity.warning)
    assert not m.issues or all(i.severity != Severity.error for i in m.issues)


def test_nr_rules_missing_no_invention(tmp_path):
    lib = lib_with(tmp_path, lambda d: d.pop("truss_rules"))
    m = generate_model(tool(fx.test_building(), "set_roof_structure", {"system": "trusses"}, library=lib), lib)
    t = m.structure.trusses[0]
    assert (t.type_name_fi, t.min_thickness_mm, t.min_chord_height_mm, t.two_part) == (None, None, None, None)
    assert t.height_mm is not None                                     # geometria ei riipu säännöistä
    assert not any(i.code.startswith("NR_") for i in m.issues)


# ------------------------------------------------------------------ moduulimitoitetut pohjamallit

NEW = ("katos", "varasto", "konehalli")


def make(tid, **params):
    return apply_tool(BuildingSpec(id="tpl", floors=[]), "create_from_template", {"template_id": tid, **params},
                      library=LIB)


def test_new_templates_listed_with_module_step():
    items = {t["id"]: t for t in run_list_templates()["items"]}
    for tid in NEW:
        ps = {p["name"]: p for p in items[tid]["params"]}
        for k in ("width_mm", "depth_mm"):
            p = ps[k]
            assert p["step"] == 2400 and p["min"] % 2400 == 0 and p["max"] % 2400 == 0 and p["default"] % 2400 == 0
    assert items["katos"]["category"] == "outbuilding" and items["varasto"]["category"] == "storage"
    assert items["konehalli"]["category"] == "garage"
    assert "step" not in {k for p in items["rantasauna"]["params"] for k in p}   # vanhat mallit ennallaan


@pytest.mark.parametrize("tid,params", [("katos", {"width_mm": 7300}), ("varasto", {"depth_mm": 3000}),
                                        ("konehalli", {"depth_mm": 8000})])
def test_module_step_enforced(tid, params):
    with pytest.raises(ToolError) as e:
        make(tid, **params)
    assert e.value.code == "VALIDATION_ERROR" and "moduulijaon" in e.value.message
    assert e.value.details[0]["loc"] == [next(iter(params))]


@pytest.mark.parametrize("tid", NEW)
def test_new_templates_deterministic(tid):
    a, b = make(tid), make(tid)
    assert a.spec.model_dump(mode="json") == b.spec.model_dump(mode="json")
    assert spec_hash(a.spec, LIB) == spec_hash(b.spec, LIB)
    ma, mb = generate_model(a.spec, LIB), generate_model(b.spec, LIB)
    assert ma.model_dump(mode="json") == mb.model_dump(mode="json")
    assert not codes(ma.issues, Severity.error) and ma.roof is not None and ma.logs
    assert all(lg.profile_id.startswith("vaara-stabil-") for lg in ma.logs)


def test_katos_open_front():
    out = make("katos", width_mm=9600, depth_mm=4800)
    s, m = out.spec, generate_model(make("katos", width_mm=9600, depth_mm=4800).spec, LIB)
    ext = [w for w in s.floors[0].walls if w.kind.value == "exterior"]
    assert len(ext) == 1 and {w.start.x for w in ext} | {w.end.x for w in ext} == {0.0, 9600.0}   # takaseinä
    assert len(s.roof.wings) == 1 and (s.roof.wings[0].x1, s.roof.wings[0].y1) == (9600, 4800)
    assert s.roof.gable_logs is False
    assert [c.id for c in s.columns] == ["C1", "C2", "C3", "C4", "C5"]                        # 9600 / 2400 + 1
    assert [round(c.x_mm) for c in s.columns] == [70, 2400, 4800, 7200, 9530]
    b = s.beams[0]
    assert b.purpose == "open_space" and b.support_ids == ["C1", "C2", "C3", "C4", "C5"]
    assert "OPEN_SIDES_BY_DESIGN" in codes(m.issues, Severity.info)
    assert not {"EXTERIOR_PERIMETER_OPEN", "ROOF_GABLE_WALL_MISSING", "ROOF_WINGS_MISMATCH", "ROOF_NOT_GENERATED",
                "STRUCTURE_NO_ROOF"} & codes(m.issues)
    t = m.structure.trusses[0]
    assert t.span_mm == 4800 and t.count >= 9600 / 900
    cols = [x for x in m.structure.members if x.kind == "column"]
    beam = next(x for x in m.structure.members if x.kind == "beam")
    assert all(abs(c.end.z - (beam.start.z - beam.height_mm / 2)) < 0.2 for c in cols)       # palkin alapintaan
    assert "STRUCTURE_SIZING_REQUIRED" in codes(m.issues, Severity.blocks_production)


def test_katos_flat_requires_depth_le_width():
    with pytest.raises(ToolError) as e:
        make("katos", roof_type="flat", width_mm=4800, depth_mm=7200)
    assert e.value.details[0]["loc"] == ["depth_mm"]
    m = generate_model(make("katos", roof_type="flat").spec, LIB)
    assert m.structure.trusses[0].truss_type == "flat" and m.structure.trusses[0].span_mm == 4800


def test_konehalli_and_varasto():
    m = generate_model(make("konehalli").spec, LIB)
    doors = {o.id: o for o in make("konehalli").spec.floors[0].openings}
    assert (doors["D1"].width_mm, doors["D1"].height_mm) == (3000, 3000)
    assert m.structure.trusses[0].span_mm == 7200 and m.structure.trusses[0].type_name_fi == "harjaristikko"
    with pytest.raises(ToolError) as e:
        make("konehalli", door_height_mm=3000, target_wall_height_mm=3400 - 200)
    assert e.value.code == "VALIDATION_ERROR"
    v = make("varasto", width_mm=2400)
    assert generate_model(v.spec, LIB).roof is not None and v.spec.roof.structure.system.value == "rafters"


def test_remove_wall_keep_roof_outline():
    s = fx.test_building()
    w1 = s.floors[0].walls[0]
    with pytest.raises(ToolError):                                      # vaatii allow_exterior
        tool(s, "remove_wall", {"wall_id": w1.id, "keep_roof_outline": True})
    out = tool(s, "remove_wall", {"wall_id": w1.id, "allow_exterior": True, "keep_roof_outline": True})
    w = out.roof.wings[0]
    assert (w.id, w.x0, w.y0, w.x1, w.y1, w.role) == ("A", 0, 0, 6000, 8000, "main")
    assert generate_model(out, LIB).roof is not None
    # ilman lippua käytös ennallaan: katto puuttuu ja kehä on avoin
    plain = tool(s, "remove_wall", {"wall_id": w1.id, "allow_exterior": True})
    mp = generate_model(plain, LIB)
    assert not plain.roof.wings and mp.roof is None and "EXTERIOR_PERIMETER_OPEN" in codes(mp.issues)
    # ei-suorakulmainen (jo avattu) rakennus ilman siipiä → virhe
    with pytest.raises(ToolError):
        tool(plain, "remove_wall", {"wall_id": plain.floors[0].walls[0].id, "allow_exterior": True,
                                    "keep_roof_outline": True})


def test_set_roof_type_gable_logs():
    s = tool(fx.test_building(), "set_roof_type", {"type": "gable", "gable_logs": False})
    assert s.roof.gable_logs is False
    assert tool(s, "set_roof_type", {"type": "gable"}).roof.gable_logs is False       # None = ennallaan


def test_test_building_17_unchanged_without_structure():
    """§17-rakennus ilman rakenteita: ei rakennetuloksia eikä uusia issueita (golden-testi: test_generate_golden)."""
    m = generate_model(fx.test_building(), LIB)
    assert m.structure is None
    assert not {c for c in codes(m.issues) if c.startswith(("NR_", "SNOW", "ROOF_SNOW", "OPEN_SIDES"))}

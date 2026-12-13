"""Pohjamallit (logengine/templates.py): list_templates ja create_from_template.

Mallit generoidaan OIKEALLA kirjastolla (manufacturers/vaara + manufacturers/components); kalusteiden tuotteet
valitaan vain kirjastosta. Testikirjastolla (tests/fixtures/components) varmistetaan, että malli toimii myös, kun
sopivaa kiuasta tai laudemallia ei ole.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from logengine.components import find_component
from logengine.geometry.footprint import polygon_area
from logengine.generate import generate_model, spec_hash
from logengine.library import load_library
from logengine.model import BuildingSpec, FixtureKind, Severity
from logengine.ops import TOOLS, ToolError, apply_tool, run_list_templates
from logengine.templates import TEMPLATES, UNSUPPORTED_TEMPLATES

LIB = load_library()
FIX_LIB = load_library(components_dir=Path(__file__).parent / "fixtures" / "components")
BASE = BuildingSpec(id="tpl", floors=[])
# Varoitukset, joita hyvin sijoitetussa mallissa ei saa olla (aukot, kalusteet, huoneet, katto, terassi).
LAYOUT_PREFIXES = ("OPENING_", "HEATER_", "BENCH_", "FIXTURE_", "CHIMNEY_", "ROOF_", "TERRACE", "ROOM",
                   "EXTERIOR", "COMPONENT_UNKNOWN", "DUPLICATE")
SAUNAS = [t.id for t in TEMPLATES.values() if "kiuas" in t.features]
OPEN_SIDED = {"katos": True}       # avoin sivu (remove_wall keep_roof_outline + pilarit ja palkki)


def make(tid: str, lib=LIB, **params):
    return apply_tool(BASE, "create_from_template", {"template_id": tid, **params}, library=lib)


# Terassikatoksen (schema 1.6) suunnitteluvaroitukset (vapaa korkeus, kattojen liittymä) eivät ole pohjamallin
# sijoitteluvirheitä: ne kuvaavat valitun katosratkaisun geometrisia seurauksia ja testataan test_geometry_loft.py:ssä.
DESIGN_WARNINGS = ("TERRACE_ROOF_LOW_CLEARANCE", "TERRACE_ROOF_JUNCTION")


def layout_problems(model) -> list[str]:
    return [f"{i.code}: {i.message}" for i in model.issues
            if i.severity == Severity.error or (i.severity == Severity.warning and i.code.startswith(LAYOUT_PREFIXES)
                                                and i.code not in DESIGN_WARNINGS)]


def test_list_templates():
    r = run_list_templates()
    ids = [t["id"] for t in r["items"]]
    assert r["total"] == len(ids) >= 9 and len(set(ids)) == len(ids)
    assert {"rantasauna", "saunamokki", "saunarakennus-l", "aitta", "vierasmaja", "puuvaja", "autotalli",
            "pihasauna-pulpetti", "tyohuonemaja"} <= set(ids)
    for t in r["items"]:
        assert t["category"] in ("sauna", "outbuilding", "cottage", "garage", "storage", "office")
        assert t["name"] and t["description"] and t["preview"]["area_m2"] > 0 and t["preview"]["rooms"]
        names = [p["name"] for p in t["params"]]
        assert {"width_mm", "depth_mm", "profile_id"} <= set(names)
        for p in t["params"]:
            if p["kind"] == "number":
                assert p["min"] <= p["default"] <= p["max"]
            elif p["kind"] == "choice":
                assert p["default"] in p["choices"]
    assert [t["id"] for t in run_list_templates({"category": "sauna"})["items"]] == \
        ["rantasauna", "saunarakennus-l", "pihasauna-pulpetti", "saunamokki-kylpytupa", "saunamokki-oma-sisaankaynti",
         "saunamokki-monitoimi", "pihasauna-kuisti", "pihasauna-pukuhuone", "pihasauna-panoraama", "pihasauna-tupa",
         "minisauna"]
    assert any(u["id"] == "grillikota" for u in r["unsupported"]) and UNSUPPORTED_TEMPLATES
    assert TOOLS["list_templates"].kind == "compute" and TOOLS["create_from_template"].kind == "mutate"
    with pytest.raises(ToolError):
        run_list_templates({"category": "kota"})


@pytest.mark.parametrize("tid", list(TEMPLATES))
def test_template_generates_without_errors(tid):
    out = make(tid)
    m = generate_model(out.spec, LIB)
    assert layout_problems(m) == []
    t = TEMPLATES[tid]
    s = out.spec
    assert s.name == t.name and s.id == "tpl" and s.status.value == "draft"
    assert [r.name for r in s.floors[0].rooms] == list(t.rooms)
    # esikatselun ala = ulkoääriviivan ala
    from logengine.ops import _outlines   # sisäinen apu: ulkoääriviiva
    if OPEN_SIDED.get(tid):
        # avoin katos: ulkokehä ei ole suljettu → esikatselun ala = katon siiven (ulkomittojen) ala
        assert _outlines(s, LIB) is None and len(s.roof.wings) == 1
        w = s.roof.wings[0]
        assert abs((w.x1 - w.x0) * (w.y1 - w.y0) / 1e6 - t.preview()["area_m2"]) < 0.05
    else:
        outer = _outlines(s, LIB)[0]
        assert abs(abs(polygon_area(outer)) / 1e6 - t.preview()["area_m2"]) < 0.05
    if "terassi" in t.features and t.defaults().get("terrace_depth_mm", 1):
        assert s.terraces and m.terraces
    assert m.roof is not None


@pytest.mark.parametrize("tid", SAUNAS)
def test_sauna_templates_use_real_library_products(tid):
    out = make(tid)
    fx = {f.kind: f for f in out.spec.floors[0].fixtures}
    assert set(fx) == {FixtureKind.sauna_heater, FixtureKind.chimney, FixtureKind.sauna_bench}
    for f in fx.values():
        if f.product_ref is not None:
            cat, item = find_component(LIB, f.product_ref)
            assert item is not None and cat in ("sauna_heaters", "chimneys", "sauna_benches")
    h = find_component(LIB, fx[FixtureKind.sauna_heater].product_ref)[1]
    assert h.type == "wood"
    assert (fx[FixtureKind.chimney].x_mm, fx[FixtureKind.chimney].y_mm) == (fx[FixtureKind.sauna_heater].x_mm,
                                                                            fx[FixtureKind.sauna_heater].y_mm)
    m = generate_model(out.spec, LIB)
    heater = next(r for r in m.fixtures if r.kind == FixtureKind.sauna_heater)
    chim = next(r for r in m.fixtures if r.kind == FixtureKind.chimney)
    assert heater.connects_to == chim.fixture_id
    assert chim.bbox.min.z == heater.height_mm and chim.params_used["on_heater"] == heater.fixture_id
    sauna = next(r for r in out.spec.floors[0].rooms if r.function == "sauna")
    assert heater.room_id == sauna.id
    assert h.room_min_m3 <= heater.effective_room_volume_m3 <= h.room_max_m3
    assert "kiuas" in out.summary


@pytest.mark.parametrize("tid", list(TEMPLATES))
def test_template_deterministic(tid):
    a, b = make(tid), make(tid)
    assert a.spec.model_dump(mode="json") == b.spec.model_dump(mode="json") and a.summary == b.summary
    assert spec_hash(a.spec, LIB) == spec_hash(b.spec, LIB)
    ma, mb = generate_model(a.spec, LIB), generate_model(b.spec, LIB)
    assert ma.model_dump(mode="json") == mb.model_dump(mode="json")


def _bound_cases():
    for t in TEMPLATES.values():
        for p in t.params:
            if p.kind == "number":
                yield t.id, {p.name: p.min}
                yield t.id, {p.name: p.max}
            elif p.kind == "choice":
                for c in p.choices:
                    if c != p.default:
                        yield t.id, {p.name: c}
        yield t.id, {"profile_id": "vaara-stabil-270x260"}


@pytest.mark.parametrize("tid,params", list(_bound_cases()))
def test_template_param_bounds_generate(tid, params):
    if params.get("heater_type") == "electric":
        # BUG-029: nimenomainen sähkökiuas joko löytyy kirjastosta tai tulee selkeä VALIDATION_ERROR (ei hiljaista vaihtoa)
        try:
            out = make(tid, **params)
        except ToolError as e:
            assert e.code == "VALIDATION_ERROR" and e.details[0]["loc"] == ["heater_type"] and "sähkökiuas" in e.message
            return
    else:
        out = make(tid, **params)
    m = generate_model(out.spec, LIB)
    assert layout_problems(m) == [], params
    if "width_mm" in params and OPEN_SIDED.get(tid):
        w = out.spec.roof.wings[0]
        assert abs(w.x1 - w.x0 - params["width_mm"]) < 0.2
    elif "width_mm" in params and TEMPLATES[tid].shape == "rectangle":
        xs = [p.x for w in out.spec.floors[0].walls if w.kind.value == "exterior" for p in (w.start, w.end)]
        t = next(p.width_mm for p in LIB.profiles if p.id == out.spec.floors[0].walls[0].profile_id)
        assert abs(max(xs) - min(xs) + t - params["width_mm"]) < 0.2


@pytest.mark.parametrize("tid,params,loc", [
    ("rantasauna", {"width_mm": 4100}, "width_mm"),                  # alle minimin
    ("rantasauna", {"sauna_width_mm": 2500}, "sauna_width_mm"),      # yli maksimin
    ("aitta", {"door_width_mm": 1200}, "door_width_mm"),             # ei koske mallia
    ("aitta", {"heater_type": "wood"}, "heater_type"),
    ("rantasauna", {"profile_id": "vaara-stabil-999x999"}, "profile_id"),
    ("saunarakennus-l", {"roof_type": "shed"}, "roof_type"),
    ("rantasauna", {"width_mm": 4200, "sauna_width_mm": 2400}, "sauna_width_mm"),   # ristiehto: pukuhuone < 1 400
    ("saunarakennus-l", {"depth_mm": 5600, "main_depth_mm": 4000}, "main_depth_mm"),
])
def test_template_invalid_params(tid, params, loc):
    with pytest.raises(ToolError) as e:
        make(tid, **params)
    assert e.value.code == "VALIDATION_ERROR"
    assert e.value.details[0]["loc"] == [loc]


def test_template_invalid_args():
    for args in ({"template_id": "grillikota"}, {}, {"template_id": "aitta", "width_mm": "leveä"},
                 {"template_id": "aitta", "extra": 1}):
        with pytest.raises(ToolError) as e:
            apply_tool(BASE, "create_from_template", args, library=LIB)
        assert e.value.code == "VALIDATION_ERROR"


def test_template_replaces_existing_and_respects_locks():
    s = make("aitta").spec
    s = apply_tool(s, "set_lock", {"target": "roof"}, library=LIB).spec
    with pytest.raises(ToolError) as e:
        apply_tool(s, "create_from_template", {"template_id": "vierasmaja"}, library=LIB)
    assert e.value.code == "LOCKED_FIELD"
    out = apply_tool(s, "create_from_template", {"template_id": "vierasmaja", "name": "Oma maja"},
                     confirm_locked=True, library=LIB)
    assert out.spec.name == "Oma maja" and [r.name for r in out.spec.floors[0].rooms] == ["Oleskelu", "Makuuhuone"]
    assert out.spec.id == s.id


def test_template_keeps_finish_and_is_editable():
    s = apply_tool(BASE, "create_from_template", {"template_id": "tyohuonemaja"}, library=LIB).spec
    s2 = apply_tool(s, "update_building_dimensions", {"width_mm": 5000}, library=LIB).spec
    assert generate_model(s2, LIB).walls
    s3 = apply_tool(s2, "add_window", {"wall_id": "W3", "offset_mm": 1500, "width_mm": 900, "height_mm": 900},
                    library=LIB).spec
    assert len(s3.floors[0].openings) == len(s2.floors[0].openings) + 1


def test_shed_and_l_templates_geometry():
    p = make("pihasauna-pulpetti").spec
    assert p.roof.type.value == "shed" and p.roof.shed_high_side == "min"
    l = make("saunarakennus-l").spec
    assert l.footprint is not None and l.footprint.shape.value == "L" and len(l.roof.wings) == 2
    m = generate_model(l, LIB)
    assert m.terraces and m.terraces[0].area_m2 == pytest.approx((8500 - 3000) * (6500 - 3600) / 1e6, abs=0.01)


def test_templates_with_fixture_library_degrade_gracefully():
    """Testikirjastossa ei ole laudemallia generic-straight eikä teräspiippuja täysin tiedoin → laude parametrinen,
    kiuas vain, jos sopiva löytyy; ei error-issueita."""
    for tid in SAUNAS:
        out = make(tid, lib=FIX_LIB)
        bench = next(f for f in out.spec.floors[0].fixtures if f.kind == FixtureKind.sauna_bench)
        assert bench.product_ref is None and "laude parametrinen" in out.summary
        m = generate_model(out.spec, FIX_LIB)
        assert [i for i in m.issues if i.severity == Severity.error] == []
        for f in out.spec.floors[0].fixtures:
            if f.product_ref:
                assert find_component(FIX_LIB, f.product_ref)[1] is not None


def test_electric_heater_explicit_without_fit_is_validation_error():
    """BUG-029: heater_type=electric ilman sopivaa sähkökiuasta → VALIDATION_ERROR (loc heater_type), ei hiljaista puukiuasta."""
    with pytest.raises(ToolError) as e:
        make("rantasauna", heater_type="electric")
    assert e.value.code == "VALIDATION_ERROR" and e.value.details[0]["loc"] == ["heater_type"]
    assert "sähkökiuas" in e.value.message and "heater_type=wood" in e.value.message
    # heater_type puuttuu → oletus (wood) kuten ennen
    out = make("rantasauna")
    h = next(f for f in out.spec.floors[0].fixtures if f.kind == FixtureKind.sauna_heater)
    assert find_component(LIB, h.product_ref)[1].type == "wood"


def test_electric_heater_explicit_fit_is_kept():
    for tid in SAUNAS:
        try:
            out = make(tid, heater_type="electric")
        except ToolError as e:
            assert e.details[0]["loc"] == ["heater_type"]
            continue
        h = next(f for f in out.spec.floors[0].fixtures if f.kind == FixtureKind.sauna_heater)
        assert find_component(LIB, h.product_ref)[1].type == "electric"
        assert not any(f.kind == FixtureKind.chimney for f in out.spec.floors[0].fixtures)


def test_template_with_real_finish_and_roofing():
    """Oikea kirjasto: pohjamalli + kuullote + kate → litrat, kate-m², värit ja kustannusrivit (ei error-issueita)."""
    comps = LIB.components
    ext = next((f for f in comps.finishes if f.category == "wall_stain" and f.hex), None)
    int_ = next((f for f in comps.finishes if f.category == "interior_stain"), None)
    roof = next((r for r in comps.roofing if r.colors and r.min_pitch_deg is not None), None)
    if ext is None or int_ is None or roof is None:
        pytest.skip("komponenttikirjastossa ei ole pintakäsittely- tai katetietoja")
    s = make("rantasauna", roof_pitch_deg=max(30.0, roof.min_pitch_deg)).spec
    s = apply_tool(s, "set_wall_finish", {"exterior_stain_ref": ext.id, "interior_stain_ref": int_.id},
                   library=LIB).spec
    s = apply_tool(s, "set_roof_material", {"roof_material_ref": roof.id, "color_code": roof.colors[0].code},
                   library=LIB).spec
    m = generate_model(s, LIB)
    assert m.schema_version == "1.4" and layout_problems(m) == []
    assert m.finish.render_colors["exterior_walls"] == ext.hex
    assert m.finish.render_colors["roof"] == roof.colors[0].hex
    e = m.finish.surfaces[0]
    assert e.area_m2 > 0 and (e.liters is None) == (ext.coverage_m2_per_l is None)
    assert m.finish.roofing.area_m2 > m.finish.roofing.roof_area_m2 > 0
    from logengine.costs.calc import component_cost_lines
    lines, _, _ = component_cost_lines(m, LIB)
    assert {"finishes", "roofing"} <= {l.category for l in lines}


def test_template_tool_schema_mentions_model_limits():
    """BUG-032: työkaluskeeman kuvaus kertoo mallikohtaiset rajat; virheviesti mainitsee mallin ja rajat."""
    from logengine.ops import CreateFromTemplateArgs
    sch = CreateFromTemplateArgs.model_json_schema()
    d = sch["properties"]["width_mm"]["description"]
    assert "Mallikohtaiset rajat" in d and "rantasauna 4200–6500" in d
    assert any(x.get("minimum") == 1000 for x in sch["properties"]["width_mm"]["anyOf"])   # skeema pysyy yleisenä
    with pytest.raises(ToolError) as e:
        make("rantasauna", width_mm=4100)
    assert "pohjamalli rantasauna" in e.value.message and "4200" in e.value.message and "6500" in e.value.message

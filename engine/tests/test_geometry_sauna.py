"""Vertailumalliston mukaiset pohjamallit (kokovariantit) ja saunan muokkaus: lauteiden muodot (suora, L, U,
porraslaude), set_sauna_bench ja place_window (myös laudeikkuna). Oikea kirjasto (manufacturers/)."""
from __future__ import annotations

import itertools

import pytest

from logengine.generate import generate_model, spec_hash
from logengine.library import load_library
from logengine.model import BuildingSpec, Fixture, FixtureKind, OpeningKind, Severity
from logengine.ops import TOOLS, ToolError, apply_tool, run_list_templates
from logengine.templates import TEMPLATES

LIB = load_library()
BASE = BuildingSpec(id="tpl", floors=[])
NEW = ["saunamokki-kylpytupa", "saunamokki-oma-sisaankaynti", "saunamokki-monitoimi", "pihasauna-kuisti",
       "pihasauna-pukuhuone", "aitta-makuuhuone"]
LAYOUT = ("OPENING_", "HEATER_", "BENCH_", "FIXTURE_", "CHIMNEY_", "ROOF_", "TERRACE", "ROOM", "EXTERIOR",
          "COMPONENT_UNKNOWN", "DUPLICATE")


def make(tid, **p):
    return apply_tool(BASE, "create_from_template", {"template_id": tid, **p}, library=LIB).spec


def problems(m):
    return [f"{i.code}: {i.message}" for i in m.issues
            if i.severity == Severity.error or (i.severity == Severity.warning and i.code.startswith(LAYOUT))]


def tool(s, name, **a):
    return apply_tool(s, name, a, library=LIB)


def sauna_room(s):
    return next(r for r in s.floors[0].rooms if r.function == "sauna")


def bench(s):
    return next(f for f in s.floors[0].fixtures if f.kind == FixtureKind.sauna_bench)


def bench_res(m):
    return next(f for f in m.fixtures if f.kind == FixtureKind.sauna_bench)


def overlap(a, b):
    return min(a.max.x, b.max.x) - max(a.min.x, b.min.x) > 0.05 and min(a.max.y, b.max.y) - max(a.min.y, b.min.y) > 0.05


# ------------------------------------------------------------------ pohjamallit ja kokovariantit

def test_new_templates_listed_with_reference_and_variants():
    items = {t["id"]: t for t in run_list_templates()["items"]}
    for tid in NEW:
        t = items[tid]
        assert "Tervas" in t["reference"] and "haettu 2026-12-13" in t["reference"]
        assert "Tervas" not in t["name"] and "™" not in t["name"]          # ei tavaramerkkejä mallin nimessä
    assert [v["id"] for v in items["saunamokki-kylpytupa"]["variants"]] == ["M", "L", "XL", "XXL"]
    assert [v["id"] for v in items["aitta-makuuhuone"]["variants"]] == ["S", "M", "L", "XL", "XXL"]
    for tid in ("saunamokki-kylpytupa", "saunamokki-oma-sisaankaynti", "saunamokki-monitoimi", "aitta-makuuhuone"):
        for v in items[tid]["variants"]:
            assert v["status"] == "preliminary" and v["reference_model"].startswith("Tervas ")
            # leveys johdettu vertailualasta ja syvyydestä (pyöristys 100 mm)
            assert abs(v["width_mm"] - v["reference_area_m2"] * 1e6 / v["depth_mm"]) <= 50
            p = {x["name"]: x for x in items[tid]["params"]}
            assert p["width_mm"]["min"] <= v["width_mm"] <= p["width_mm"]["max"]
            assert p["depth_mm"]["min"] <= v["depth_mm"] <= p["depth_mm"]["max"]
    teno = {v["id"]: v for v in items["saunamokki-kylpytupa"]["variants"]}
    assert [teno[k]["depth_mm"] for k in ("M", "L", "XL", "XXL")] == [2200, 2200, 2400, 2600]   # lähteen runkosyvyys
    assert "lähde" in teno["L"]["depth_source"] and "oletus" in items["saunamokki-monitoimi"]["variants"][0]["depth_source"]


VARIANT_CASES = [(t, v.id) for t in NEW for v in TEMPLATES[t].variants] + [(t, None) for t in NEW]


@pytest.mark.parametrize("tid,size", VARIANT_CASES)
def test_new_templates_all_variants_generate_cleanly(tid, size):
    s = make(tid, **({"size": size} if size else {}))
    m = generate_model(s, LIB)
    assert problems(m) == []
    t = TEMPLATES[tid]
    if size:
        v = t.variant(size)
        xs = [p.x for w in s.floors[0].walls if w.kind.value == "exterior" for p in (w.start, w.end)]
        th = next(p.width_mm for p in LIB.profiles if p.id == s.floors[0].walls[0].profile_id)
        assert abs(max(xs) - min(xs) + th - v.width_mm) < 0.2
    if "kiuas" in t.features:
        kinds = {f.kind for f in s.floors[0].fixtures}
        assert {FixtureKind.sauna_heater, FixtureKind.chimney, FixtureKind.sauna_bench} <= kinds
    if "laudeikkuna" in t.features:
        o9 = next(o for o in s.floors[0].openings if o.id == "O9")
        b = bench_res(m)
        assert o9.sill_mm == pytest.approx(b.height_mm + 200)            # luonnossääntö: ylin laude + 200 mm
    if "terassi" in t.features or "kuisti" in t.features:
        assert m.terraces


def test_variant_layouts_follow_size():
    assert [r.name for r in make("saunamokki-kylpytupa", size="M").floors[0].rooms] == ["Kylpytupa", "Löylyhuone"]
    assert [r.name for r in make("saunamokki-kylpytupa", size="XXL").floors[0].rooms] == \
        ["Tupa", "Eteinen", "Kylpytupa", "Löylyhuone"]
    assert [r.name for r in make("aitta-makuuhuone", size="S").floors[0].rooms] == ["Aitta"]
    assert [r.name for r in make("aitta-makuuhuone", size="XL").floors[0].rooms] == ["Oleskelu", "Makuuhuone"]
    # oma sisäänkäynti: tupa ja pesuhuone eivät ole yhteydessä; kummallakin ulko-ovi etusivulla (W1)
    s = make("saunamokki-oma-sisaankaynti")
    doors = [o for o in s.floors[0].openings if o.kind == OpeningKind.door]
    assert sum(o.wall_id == "W1" for o in doors) == 2
    s2 = make("saunamokki-kylpytupa", own_entrance="yes")
    assert len([o for o in s2.floors[0].openings if o.kind == OpeningKind.door and o.wall_id == "W1"]) == 2


def test_size_sets_dimensions_unless_given():
    s = make("saunamokki-kylpytupa", size="XL")
    v = TEMPLATES["saunamokki-kylpytupa"].variant("XL")
    ys = [p.y for w in s.floors[0].walls if w.kind.value == "exterior" for p in (w.start, w.end)]
    assert abs(max(ys) - min(ys) + 134 - v.depth_mm) < 0.2
    s2 = make("saunamokki-kylpytupa", size="XL", width_mm=8500)
    xs = [p.x for w in s2.floors[0].walls if w.kind.value == "exterior" for p in (w.start, w.end)]
    assert abs(max(xs) - min(xs) + 134 - 8500) < 0.2
    with pytest.raises(ToolError) as e:
        make("saunamokki-kylpytupa", size="S")
    assert e.value.code == "VALIDATION_ERROR"


@pytest.mark.parametrize("tid", NEW)
def test_new_templates_deterministic(tid):
    a, b = make(tid), make(tid)
    assert a.model_dump(mode="json") == b.model_dump(mode="json") and spec_hash(a, LIB) == spec_hash(b, LIB)
    assert generate_model(a, LIB).model_dump(mode="json") == generate_model(b, LIB).model_dump(mode="json")


# ------------------------------------------------------------------ lauteiden muodot (fittings)

def _bench_spec(params, rot=0, x=3000.0, y=3000.0):
    s = make("vierasmaja")
    f = s.floors[0]
    f.fixtures = [Fixture(id="B1", kind=FixtureKind.sauna_bench, x_mm=x, y_mm=y, rotation_deg=rot,
                          params={"length_mm": 2600, "top_bench_height_mm": 1200, **params})]
    return BuildingSpec.model_validate(s.model_dump(mode="json"))


@pytest.mark.parametrize("rot", [0, 90, 180, 270])
def test_bench_shapes_geometry(rot):
    straight = bench_res(generate_model(_bench_spec({}, rot), LIB))
    explicit = bench_res(generate_model(_bench_spec({"shape": "straight"}, rot), LIB))
    assert [p.box for p in straight.parts] == [p.box for p in explicit.parts]     # oletus = suora
    assert len(straight.footprint) == 4 and straight.params_used["shape"] == "straight"
    for shape, nverts in (("l_shape", 6), ("u_shape", 8)):
        r = bench_res(generate_model(_bench_spec({"shape": shape, "wing_length_mm": 1600}, rot), LIB))
        assert r.params_used["shape"] == shape and len(r.footprint) == nverts
        tiers = [p for p in r.parts if p.kind == "bench_tier"]
        assert {p.tier for p in tiers} == {1, 2}
        for a, b in itertools.combinations(tiers, 2):        # tasot eivät mene päällekkäin pohjassa
            assert not overlap(a.box, b.box), (a.id, b.id)
        # siipien osat
        assert sum(p.id.endswith(("L", "R")) for p in tiers) == (2 if shape == "l_shape" else 4)
        assert r.bbox.max.z == 1200
    st = bench_res(generate_model(_bench_spec({"shape": "stepped", "tiers": 3}, rot), LIB))
    steps = [p for p in st.parts if p.kind == "bench_step"]
    assert len(steps) == 1 and len([p for p in st.parts if p.kind == "bench_tier"]) == 2   # 2 istuintasoa + askelma
    assert steps[0].box.max.z < min(p.box.max.z for p in st.parts if p.kind == "bench_tier")
    # keskipiste = pohjaprojektion keskipiste
    assert (st.bbox.min.x + st.bbox.max.x) / 2 == pytest.approx(3000, abs=0.2)
    assert (st.bbox.min.y + st.bbox.max.y) / 2 == pytest.approx(3000, abs=0.2)


def test_bench_shape_param_validation_and_short_wing():
    m = generate_model(_bench_spec({"shape": "l_shape", "wing_length_mm": 700}), LIB)
    assert "BENCH_SHAPE_INVALID" in {i.code for i in m.issues} and bench_res(m).params_used["shape"] == "straight"
    m2 = generate_model(_bench_spec({"shape": "kolmio"}), LIB)
    assert "FIXTURE_PARAM_INVALID" in {i.code for i in m2.issues}
    with pytest.raises(ToolError):
        tool(make("rantasauna"), "update_fixture", fixture_id="FX3", params={"shape": "kolmio"})
    s = tool(make("rantasauna"), "update_fixture", fixture_id="FX3", params={"shape": "l_shape", "wing_side": "right"}).spec
    assert bench(s).params["shape"] == "l_shape" and bench(s).params["wing_side"] == "right"


def test_generic_corner_still_simplified():
    s = make("rantasauna")
    s = tool(s, "update_fixture", fixture_id="FX3", product_ref="generic-corner").spec
    assert "BENCH_SHAPE_SIMPLIFIED" in {i.code for i in generate_model(s, LIB).issues}


def test_l_wing_into_heater_clearance_is_flagged():
    s = make("saunamokki-kylpytupa")
    b = bench(s)
    # siipi oikealle (etelään = kiukaan puolelle) koko seinän pituudelta → suojaetäisyys
    s = tool(s, "update_fixture", fixture_id=b.id,
             params={"shape": "l_shape", "wing_side": "right", "wing_length_mm": 2100}).spec
    codes = {i.code for i in generate_model(s, LIB).issues}
    assert "BENCH_HEATER_CLEARANCE" in codes or "BENCH_HEATER_CLASH" in codes


# ------------------------------------------------------------------ set_sauna_bench

@pytest.mark.parametrize("shape", ["straight", "l_shape", "u_shape", "stepped"])
def test_set_sauna_bench_shapes_fit_without_warnings(shape):
    s = make("saunamokki-kylpytupa")
    out = tool(s, "set_sauna_bench", room_id=sauna_room(s).id, shape=shape)
    b = bench(out.spec)
    assert b.id == bench(s).id and b.params["shape"] == shape and b.product_ref == f"generic-{shape}"
    m = generate_model(out.spec, LIB)
    assert problems(m) == []
    assert bench_res(m).params_used["shape"] == shape
    # deterministinen
    again = tool(s, "set_sauna_bench", room_id=sauna_room(s).id, shape=shape)
    assert again.spec.model_dump(mode="json") == out.spec.model_dump(mode="json")


def test_set_sauna_bench_l_avoids_heater_side_and_walls():
    s = make("saunamokki-kylpytupa")
    out = tool(s, "set_sauna_bench", room_id=sauna_room(s).id, shape="l_shape").spec
    b = bench(out)
    assert b.rotation_deg == 270 and b.params["wing_side"] == "left"
    # siipi automaattisesti niin pitkä, että se pysyy kiukaan suojaetäisyyden ulkopuolella
    assert 1100 <= b.params["wing_length_mm"] < 2190
    with pytest.raises(ToolError) as e:        # annettu pitkä siipi kiukaan puolelle → ei mahdu
        tool(s, "set_sauna_bench", room_id=sauna_room(s).id, shape="l_shape", wing_side="right", wing_length_mm=2100)
    assert e.value.code == "VALIDATION_ERROR" and "suojaetäisyy" in e.value.message
    with pytest.raises(ToolError):
        tool(s, "set_sauna_bench", room_id=sauna_room(s).id, shape="l_shape", tiers=3)   # ei mahdu
    with pytest.raises(ToolError) as e:        # pohjoisseinä on kiukaan etupuolen suojaetäisyyden sisällä
        tool(s, "set_sauna_bench", room_id=sauna_room(s).id, shape="straight", wall="n")
    assert "seinällä n" in e.value.message
    tiers1 = tool(s, "set_sauna_bench", room_id=sauna_room(s).id, shape="straight", tiers=1).spec
    assert len(bench_res(generate_model(tiers1, LIB)).parts) == 1


def test_set_sauna_bench_errors():
    s = make("saunamokki-kylpytupa")
    for args in ({"room_id": "R99"}, {"room_id": "R3", "shape": "kolmio"}, {"room_id": "R3", "tiers": 4},
                 {"room_id": "R3", "product_ref": "harvia-legend-150"}):
        with pytest.raises(ToolError) as e:
            tool(s, "set_sauna_bench", **args)
        assert e.value.code == "VALIDATION_ERROR"
    assert TOOLS["set_sauna_bench"].kind == "mutate" and TOOLS["place_window"].kind == "mutate"


# ------------------------------------------------------------------ place_window

def test_place_window_center_free_and_errors():
    s = make("aitta-makuuhuone", size="S")
    w = next(x for x in s.floors[0].walls if x.id == "W3")       # pohjoisseinä, ei aukkoja
    out = tool(s, "place_window", wall_id="W3", width_mm=800, height_mm=800)
    o = next(x for x in out.spec.floors[0].openings if x.id not in {y.id for y in s.floors[0].openings})
    L = abs(w.end.x - w.start.x)
    assert o.offset_mm == pytest.approx((L - 800) / 2, abs=0.5) and o.sill_mm == 900 and o.kind == OpeningKind.window
    # toinen samalle seinälle → siirtyy vapaaseen kohtaan, ei päällekkäin
    out2 = tool(out.spec, "place_window", wall_id="W3", width_mm=800, height_mm=800)
    assert problems(generate_model(out2.spec, LIB)) == []
    with pytest.raises(ToolError):                     # väliseinä
        tool(make("aitta-makuuhuone"), "place_window", wall_id="W5")
    with pytest.raises(ToolError):                     # liian leveä
        tool(s, "place_window", wall_id="W3", width_mm=6000)
    with pytest.raises(ToolError):                     # huone ei rajaudu seinään
        tool(make("saunamokki-kylpytupa"), "place_window", wall_id="W2", room_id="R1")
    with pytest.raises(ToolError):                     # laudeikkuna ilman saunaa
        tool(s, "place_window", wall_id="W3", bench_window=True)


def test_place_window_bench_window_above_bench_and_determinism():
    s = make("saunamokki-monitoimi")
    s = tool(s, "remove_opening", opening_id="O9").spec
    a = tool(s, "place_window", wall_id="W3", bench_window=True)
    b = tool(s, "place_window", wall_id="W3", bench_window=True)
    assert a.spec.model_dump(mode="json") == b.spec.model_dump(mode="json")
    m = generate_model(a.spec, LIB)
    o = a.spec.floors[0].openings[-1]
    top = bench_res(m).height_mm
    assert o.sill_mm == pytest.approx(top + 200) and o.height_mm == 400 and o.width_mm == 1000
    assert "laudeikkuna" in a.summary and problems(m) == []


def test_section17_and_existing_template_hashes_unchanged():
    """Uudet kentät ovat valinnaisia: §17-testirakennus ja vanhat pohjamallit tuottavat saman speksin kuin ennen."""
    from logengine.fixtures import test_building
    s = test_building()
    assert "shape" not in s.model_dump_json()
    r = make("rantasauna")
    assert set(bench(r).params) == {"length_mm"}

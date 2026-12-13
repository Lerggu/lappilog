"""Vertailumallisto 2 (2026-12-13): Smartia- ja Salvos-kokoluokkia vastaavat omat pohjamallit (templates.py).
Jokainen malli ja kokovariantti generoituu ilman virheitä ja sijoitusvaroituksia, tulos on deterministinen,
valmistajien nimet vain reference-kentissä, mitat johdettuja luonnosmittoja. Oikea kirjasto (manufacturers/)."""
from __future__ import annotations

import pytest

from logengine.generate import generate_model, spec_hash
from logengine.library import load_library
from logengine.model import BuildingSpec, FixtureKind, OpeningKind, RoofType, Severity
from logengine.ops import ToolError, apply_tool, run_list_templates
from logengine.templates import TEMPLATES

LIB = load_library()
BASE = BuildingSpec(id="tpl", floors=[])
NEW = ["pihasauna-panoraama", "pihasauna-tupa", "hirsihuvila-parvi", "minisauna", "saunamokki-tupakeittio",
       "vapaa-ajan-asunto-3mh"]
SOURCE = {"pihasauna-panoraama": "Smartia", "pihasauna-tupa": "Smartia", "hirsihuvila-parvi": "Smartia",
          "minisauna": "Salvos", "saunamokki-tupakeittio": "Salvos", "vapaa-ajan-asunto-3mh": "Salvos"}
# valmistajien nimet ja mallinimet: eivät saa esiintyä mallin nimessä eikä kuvauksessa (vain reference)
BRANDS = ("Smartia", "Salvos", "Aava", "Saaga", "Suvanto", "Saana", "Venla", "Veisto", "Haka", "Luppo", "Vuolu",
          "Vaarna", "Tervas", "™", "®")
LAYOUT = ("OPENING_", "HEATER_", "BENCH_", "FIXTURE_", "CHIMNEY_", "ROOF_", "TERRACE", "ROOM", "EXTERIOR",
          "COMPONENT_UNKNOWN", "DUPLICATE")
CASES = [(t, v.id) for t in NEW for v in TEMPLATES[t].variants] + [(t, None) for t in NEW]


def make(tid, **p):
    return apply_tool(BASE, "create_from_template", {"template_id": tid, **p}, library=LIB).spec


def problems(m):
    return [f"{i.code}: {i.message}" for i in m.issues
            if i.severity == Severity.error or (i.severity == Severity.warning and i.code.startswith(LAYOUT))]


def rooms(s):
    return [r.name for r in s.floors[0].rooms]


def outer(s, axis):
    th = next(p.width_mm for p in LIB.profiles if p.id == s.floors[0].walls[0].profile_id)
    vals = [getattr(p, axis) for w in s.floors[0].walls if w.kind.value == "exterior" for p in (w.start, w.end)]
    return max(vals) - min(vals) + th


def test_listed_with_reference_variants_and_no_brands_in_names():
    items = {t["id"]: t for t in run_list_templates()["items"]}
    for tid in NEW:
        t = items[tid]
        src = SOURCE[tid]
        assert t["reference"].startswith("Vastaa kokoluokaltaan") and src in t["reference"]
        assert f"{src.lower()}.fi, haettu 2026-12-13" in t["reference"]
        for b in BRANDS:
            assert b not in t["name"] and b not in t["description"], (tid, b)
        assert "luonnos" in t["description"]
        p = {x["name"]: x for x in t["params"]}
        assert p["size"]["kind"] == "choice" and p["size"]["choices"] == [v["id"] for v in t["variants"]]
        for v in t["variants"]:
            assert v["status"] == "preliminary" and v["reference_model"].startswith(src + " ")
            assert "oletus" in v["depth_source"]
            assert abs(v["width_mm"] - v["reference_area_m2"] * 1e6 / v["depth_mm"]) <= 50      # johdettu leveys
            assert p["width_mm"]["min"] <= v["width_mm"] <= p["width_mm"]["max"]
            assert p["depth_mm"]["min"] <= v["depth_mm"] <= p["depth_mm"]["max"]
    assert [v["id"] for v in items["pihasauna-tupa"]["variants"]] == ["S", "M", "L", "XL", "XXL"]
    assert [v["reference_area_m2"] for v in items["pihasauna-panoraama"]["variants"]] == [8.0, 10.0, 13.0]
    assert [v["reference_area_m2"] for v in items["minisauna"]["variants"]] == [6.0, 9.0, 11.0]
    assert [v["reference_area_m2"] for v in items["hirsihuvila-parvi"]["variants"]] == [32.0, 42.6, 55.5, 62.5]
    assert [v["reference_area_m2"] for v in items["saunamokki-tupakeittio"]["variants"]] == [29.0, 32.0, 43.0]


@pytest.mark.parametrize("tid,size", CASES)
def test_every_variant_generates_cleanly(tid, size):
    s = make(tid, **({"size": size} if size else {}))
    m = generate_model(s, LIB)
    assert problems(m) == []
    assert s.status.value == "draft" and m.logs
    t = TEMPLATES[tid]
    if size:
        v = t.variant(size)
        assert abs(outer(s, "x") - v.width_mm) < 0.2 and abs(outer(s, "y") - v.depth_mm) < 0.2
    if "kiuas" in t.features:
        kinds = {f.kind for f in s.floors[0].fixtures}
        assert {FixtureKind.sauna_heater, FixtureKind.chimney, FixtureKind.sauna_bench} <= kinds
        assert sum(r.function == "sauna" for r in s.floors[0].rooms) == 1
    else:
        assert not s.floors[0].fixtures
    if "laudeikkuna" in t.features or "panoraamaikkuna" in t.features:
        o9 = next(o for o in s.floors[0].openings if o.id == "O9")
        b = next(f for f in m.fixtures if f.kind == FixtureKind.sauna_bench)
        assert o9.sill_mm == pytest.approx(b.height_mm + 200)            # luonnossääntö: ylin laude + 200 mm
    assert any(o.kind == OpeningKind.door and o.wall_id == "W1" for o in s.floors[0].openings)   # ulko-ovi edessä


@pytest.mark.parametrize("tid,size", CASES)
def test_deterministic(tid, size):
    kw = {"size": size} if size else {}
    a, b = make(tid, **kw), make(tid, **kw)
    assert a.model_dump(mode="json") == b.model_dump(mode="json") and spec_hash(a, LIB) == spec_hash(b, LIB)
    assert generate_model(a, LIB).model_dump(mode="json") == generate_model(b, LIB).model_dump(mode="json")


def test_layouts_follow_size():
    assert rooms(make("pihasauna-panoraama", size="S")) == ["Löylyhuone"]
    assert rooms(make("pihasauna-panoraama", size="M")) == ["Pikkutupa", "Löylyhuone"]
    assert rooms(make("minisauna", size="S")) == ["Löylyhuone"]
    assert rooms(make("minisauna", size="L")) == ["Pukuhuone", "Löylyhuone"]
    assert rooms(make("hirsihuvila-parvi", size="S")) == ["Olohuone ja keittiö", "Kylpyhuone", "Makuuhuone"]
    assert rooms(make("hirsihuvila-parvi", size="L")) == ["Olohuone ja keittiö", "Kylpyhuone", "Makuuhuone",
                                                          "Makuuhuone 2"]
    assert rooms(make("saunamokki-tupakeittio", size="S")) == ["Tupakeittiö", "Kylpyhuone ja WC", "Löylyhuone"]
    assert rooms(make("saunamokki-tupakeittio", size="L")) == ["Makuuhuone", "Tupakeittiö", "Kylpyhuone ja WC",
                                                               "Löylyhuone"]
    s = make("vapaa-ajan-asunto-3mh", size="L")
    assert sum(r.function == "makuuhuone" for r in s.floors[0].rooms) == 3
    assert any(r.function == "pesuhuone" for r in s.floors[0].rooms) and s.terraces


def test_panorama_sauna_shed_roof_and_wide_front_window():
    s = make("pihasauna-panoraama")
    assert s.roof.type == RoofType.shed
    sauna = next(r for r in s.floors[0].rooms if r.function == "sauna")
    o9 = next(o for o in s.floors[0].openings if o.id == "O9")
    assert o9.wall_id == "W1" and o9.width_mm == 1400
    w1 = next(w for w in s.floors[0].walls if w.id == "W1")
    left = w1.start.x + o9.offset_mm if w1.end.x > w1.start.x else w1.start.x - o9.offset_mm - o9.width_mm
    xs = [p.x for p in sauna.polygon]
    assert min(xs) + 300 - 0.5 <= left and left + o9.width_mm <= max(xs) - 300 + 0.5     # löylyhuoneen kohdalla
    # leveys rajataan löylyhuoneen mukaan (300 mm nurkista)
    s2 = make("pihasauna-panoraama", sauna_width_mm=1700, panorama_width_mm=1800)
    assert next(o for o in s2.floors[0].openings if o.id == "O9").width_mm == 1100


def test_dimensions_and_options_are_editable():
    s = make("pihasauna-tupa", size="XL", width_mm=8000, own_entrance="yes", terrace_depth_mm=0, roof_type="shed")
    assert abs(outer(s, "x") - 8000) < 0.2 and not s.terraces and s.roof.type == RoofType.shed
    assert len([o for o in s.floors[0].openings if o.kind == OpeningKind.door and o.wall_id == "W1"]) == 2
    s = make("hirsihuvila-parvi", bath_depth_mm=2400, profile_id="vaara-stabil-240x260", roof_pitch_deg=42)
    assert problems(generate_model(s, LIB)) == []
    # muokkaus tavallisilla työkaluilla mallin luonnin jälkeen
    out = apply_tool(make("minisauna"), "set_sauna_bench", {"room_id": "R2", "shape": "l_shape"}, library=LIB)
    assert next(f for f in out.spec.floors[0].fixtures if f.kind == FixtureKind.sauna_bench).params["shape"] == "l_shape"


@pytest.mark.parametrize("tid,params,loc", [
    ("pihasauna-panoraama", {"size": "XXL"}, "size"),                    # kokovarianttia ei ole
    ("hirsihuvila-parvi", {"roof_type": "shed"}, "roof_type"),           # parvivaraus vaatii harjakaton
    ("minisauna", {"panorama_width_mm": 1200}, "panorama_width_mm"),     # ei koske mallia
    ("vapaa-ajan-asunto-3mh", {"heater_type": "wood"}, "heater_type"),   # ei saunaa
    ("vapaa-ajan-asunto-3mh", {"width_mm": 9500}, "width_mm"),           # alle minimin
    ("hirsihuvila-parvi", {"depth_mm": 4800, "bath_depth_mm": 2800}, "bath_depth_mm"),   # ristiehto
])
def test_invalid_params(tid, params, loc):
    with pytest.raises(ToolError) as e:
        make(tid, **params)
    assert e.value.code == "VALIDATION_ERROR" and e.value.details[0]["loc"] == [loc]

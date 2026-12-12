"""Vaiheen 2 AI-simulaattori ja konteksti (ei verkkoa, ei API-avainta, FakeExecutor).

Pohjamuodot L/T/U, väliseinät, poistot, katto (tyyppi, räystäs, pulpetti), terassit, huonejako (CLAUDE.md §3
esimerkkikäsky), tarjoukset (D-010) sekä virhe- ja lukitusvastaukset.
"""
from __future__ import annotations

import copy

import pytest

from app.ai import build_context, policy, run_chat
from app.ai.layout import plan_rooms
from app.ai.prompts import SYSTEM_PROMPT
from app.ai.testing import FakeExecutor, sample_spec_dict

EXAMPLE = "suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260 mm"


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("AI_MODE", raising=False)


def spec_with_terrace():
    s = sample_spec_dict()
    s["terraces"] = [{"id": "T1", "polygon": [{"x": 0, "y": -3000}, {"x": 6000, "y": -3000}, {"x": 6000, "y": 0},
                                              {"x": 0, "y": 0}], "level_mm": 0}]
    return s


@pytest.fixture
def ctx():
    return build_context(spec_with_terrace())


def chat(msg, ex, ctx=None, **settings):
    return run_chat(msg, [], ctx or {}, ex, settings=settings or None)


def names(ex):
    return [c[0] for c in ex.calls]


# ---------------------------------------------------------------- §3 esimerkkikäsky

def test_example_command_creates_building_walls_rooms_terrace_and_summary():
    ex = FakeExecutor()
    out = chat(EXAMPLE, ex)
    assert names(ex) == ["create_building"] + ["add_interior_wall"] * 3 + ["create_room"] * 4 + ["add_terrace"]
    assert ex.calls[0][1] == {"width_mm": 6700.0, "depth_mm": 9000.0, "exterior_profile_id": "vaara-stabil-202x260"}
    walls = [a for n, a in ex.calls if n == "add_interior_wall"]
    # huonekaista itäsivulla: kaistan väliseinä x = 3600, poikittaiset seinät tasavälein (keskilinjat)
    assert walls[0] == {"start": {"x": 3600.0, "y": 101.0}, "end": {"x": 3600.0, "y": 8899.0},
                        "profile_id": "vaara-stabil-110x210"}
    assert [w["start"]["y"] for w in walls[1:]] == [3030.0, 5970.0]
    assert all(w["end"]["x"] == 6599.0 for w in walls[1:])
    rooms = [a for n, a in ex.calls if n == "create_room"]
    assert [(r["name"], r["function"]) for r in rooms] == [
        ("makuuhuone 1", "makuuhuone"), ("makuuhuone 2", "makuuhuone"), ("sauna", "sauna"), ("oleskelutila", "olohuone")]
    assert rooms[0]["polygon"] == [{"x": 3655.0, "y": 202.0}, {"x": 6498.0, "y": 202.0}, {"x": 6498.0, "y": 2975.0},
                                   {"x": 3655.0, "y": 2975.0}]
    assert ex.calls[-1] == ("add_terrace", {"x_mm": 0.0, "y_mm": -3700.0, "width_mm": 6700.0, "depth_mm": 3700.0})
    r = out["reply"]
    assert "Yhteenveto" in r and "60,3 m² ulkomitoin" in r
    assert "makuuhuone 1 7,9 m²" in r and "sauna 7,9 m²" in r and "oleskelutila 28,7 m²" in r and "yhteensä 52,5 m²" in r
    assert "Terassi eteläsivulla 24,8 m²" in r
    assert "luonnosoletus" in r
    assert all(c["ok"] for c in out["tool_calls"]) and "confirm_locked" not in str(ex.calls)


def test_example_command_is_deterministic():
    a, b = FakeExecutor(), FakeExecutor()
    assert chat(EXAMPLE, a)["reply"] == chat(EXAMPLE, b)["reply"] and a.calls == b.calls


def test_example_stops_when_interior_wall_fails():
    ex = FakeExecutor(fail={"add_interior_wall": ("VALIDATION_ERROR", "Väliseinää ei voi lisätä: päällekkäin.")})
    out = chat(EXAMPLE, ex)
    assert names(ex) == ["create_building", "add_interior_wall"]
    r = out["reply"]
    assert "päällekkäin" in r and "Suunnitelmaa ei muutettu tältä osin" in r
    assert "Aiemmat vaiheet tehtiin" in r and "jätettiin tekemättä" in r
    assert "Yhteenveto" not in r


@pytest.mark.parametrize("w,d,n", [(6700, 9000, 3), (9000, 6700, 3), (12000, 10000, 7), (6000, 5000, 2)])
def test_room_layout_inside_building_and_disjoint(w, d, n):
    rooms = [(f"makuuhuone {i}", "makuuhuone") for i in range(n)]
    lay = plan_rooms(w, d, 202, 110, rooms)
    assert not isinstance(lay, str)
    boxes = []
    for r in lay.rooms:
        xs = [p[0] for p in r.polygon]
        ys = [p[1] for p in r.polygon]
        assert min(xs) >= 202 and max(xs) <= w - 202 and min(ys) >= 202 and max(ys) <= d - 202
        assert r.area_m2 > 3
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
        # vastapäivään (positiivinen ala)
        p = r.polygon
        assert sum(p[i][0] * p[(i + 1) % 4][1] - p[(i + 1) % 4][0] * p[i][1] for i in range(4)) > 0
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
    for (a, b) in lay.walls:
        assert a[0] == b[0] or a[1] == b[1]           # akselinsuuntainen
    assert len(lay.rooms) == n + 1


def test_room_layout_rejects_too_many_rooms():
    out = plan_rooms(4000, 5000, 202, 110, [(f"h{i}", "makuuhuone") for i in range(6)])
    assert isinstance(out, str)
    ex = FakeExecutor()
    r = chat("suunnittele 4 x 5 m mökki, kuusi makuuhuonetta", ex)["reply"]
    assert names(ex) == ["create_building"] and "ei sijoiteltu" in r


def test_rooms_not_placed_for_l_shape():
    ex = FakeExecutor()
    r = chat("tee L-mallinen 10 x 8 m talo, siipi 4 m, kaksi makuuhuonetta", ex)["reply"]
    assert names(ex) == ["create_building"] and "vain suorakulmaista" in r


# ---------------------------------------------------------------- pohjamuodot

def test_l_shape():
    ex = FakeExecutor()
    out = chat("tee L-mallinen 10 × 8 m talo, siipi 4 m", ex)
    assert ex.calls == [("create_building", {"width_mm": 10000.0, "depth_mm": 8000.0, "shape": "L",
                                             "main_depth_mm": 4000.0, "wing_width_mm": 4000.0})]
    assert "oletettiin 4000 mm" in out["reply"] and "pohjoiseen (oletus)" in out["reply"]


def test_l_shape_wide_wing_deepens_main_and_position():
    ex = FakeExecutor()
    chat("tee L-mallinen 10 x 8 m talo, siipi 6 m oikealla, siipi pohjoiseen", ex)
    assert ex.calls[0][1] == {"width_mm": 10000.0, "depth_mm": 8000.0, "shape": "L", "main_depth_mm": 6000.0,
                              "wing_width_mm": 6000.0, "wing_direction": "north", "wing_position": "right"}


def test_t_shape_defaults_and_main_depth():
    ex = FakeExecutor()
    chat("Tee T-mallinen 12 x 9 m talo", ex)
    assert ex.calls[0][1] == {"width_mm": 12000.0, "depth_mm": 9000.0, "shape": "T", "main_depth_mm": 4500.0,
                              "wing_width_mm": 4000.0}
    chat("tee T-mallinen 12 x 9 m talo, päärungon syvyys 5 m, siiven leveys 3500 mm, siiven etäisyys 2 m", ex)
    assert ex.calls[1][1] == {"width_mm": 12000.0, "depth_mm": 9000.0, "shape": "T", "main_depth_mm": 5000.0,
                              "wing_width_mm": 3500.0, "wing_offset_mm": 2000.0}


def test_u_shape_wings_south():
    ex = FakeExecutor()
    chat("tee U-muotoinen 14 x 10 m talo, siivet etelään", ex)
    assert ex.calls[0][1] == {"width_mm": 14000.0, "depth_mm": 10000.0, "shape": "U", "main_depth_mm": 5000.0,
                              "wing_width_mm": 3500.0, "wing_direction": "south"}


def test_shape_without_dimensions(ctx):
    ex = FakeExecutor()
    r = chat("tee U-muoto talosta", ex)["reply"]
    assert ex.calls == [] and "kokonaismitat" in r
    chat("muuta talo L-malliseksi", ex, ctx)    # nykyiset ulkomitat 6000 × 8000
    assert ex.calls[0][1]["width_mm"] == 6000.0 and ex.calls[0][1]["depth_mm"] == 8000.0
    assert ex.calls[0][1]["shape"] == "L"


def test_shape_unavailable_in_registry():
    ex = FakeExecutor()
    del ex.schemas["create_building"]["properties"]["shape"]
    r = chat("tee L-mallinen 10 x 8 m talo", ex)["reply"]
    assert ex.calls == [] and "eivät ole käytettävissä" in r


def test_shape_validation_error_reply():
    ex = FakeExecutor(fail={"create_building": ("VALIDATION_ERROR", "Siiven leveys 6 000 mm on suurempi kuin "
                                                                     "päärungon syvyys 4 000 mm.")})
    r = chat("tee L-mallinen 10 x 8 m talo, siipi 6 m, päärunko 4 m", ex)["reply"]
    assert "epäonnistui" in r and "Suunnitelmaa ei muutettu" in r and "siiven leveys saa harjakatolla" in r
    assert "oletettiin" not in r       # onnistumiseen liittyvät huomiot jätetään pois


def test_recreate_warns_about_replacing(ctx):
    ex = FakeExecutor()
    r = chat("suunnittele 6 x 8 m mökki", ex, ctx)["reply"]
    assert "korvasi aiemman pohjan" in r and "kumoa" in r


# ---------------------------------------------------------------- väliseinät ja poistot

def test_interior_wall_x_north_south(ctx):
    ex = FakeExecutor()
    out = chat("lisää väliseinä x=4000 kohdalle pohjois–eteläsuunnassa", ex, ctx)
    assert ex.calls == [("add_interior_wall", {"start": {"x": 4000.0, "y": 101.0}, "end": {"x": 4000.0, "y": 7899.0}})]
    assert "Pohjois–eteläsuuntainen" in out["reply"]


def test_interior_wall_y_and_profile(ctx):
    ex = FakeExecutor()
    chat("lisää väliseinä y = 2500 mm itä-länsisuunnassa, profiili 134 x 210", ex, ctx)
    assert ex.calls == [("add_interior_wall", {"start": {"x": 101.0, "y": 2500.0}, "end": {"x": 5899.0, "y": 2500.0},
                                               "profile_id": "vaara-stabil-134x210"})]


def test_interior_wall_distance_from_wall(ctx):
    ex = FakeExecutor()
    chat("lisää väliseinä 2 m päähän länsiseinästä", ex, ctx)
    assert ex.calls[0][1]["start"] == {"x": 2000.0, "y": 101.0}
    chat("tee väliseinä 3000 mm etäisyydelle pohjoisseinästä", ex, ctx)
    assert ex.calls[1][1] == {"start": {"x": 101.0, "y": 5000.0}, "end": {"x": 5899.0, "y": 5000.0}}


@pytest.mark.parametrize("msg,expect", [
    ("lisää väliseinä x=9000", "ei ole rakennuksen sisällä"),
    ("lisää väliseinä x=3000 itä–länsisuunnassa", "ristiriidassa"),
    ("lisää väliseinä", "Kerro väliseinän paikka"),
    ("lisää väliseinä x=3000, profiili 300 x 300", "VAARA-kirjastossa"),
])
def test_interior_wall_bad_input(msg, expect, ctx):
    ex = FakeExecutor()
    r = chat(msg, ex, ctx)["reply"]
    assert ex.calls == [] and expect in r


def test_interior_wall_needs_building():
    ex = FakeExecutor()
    assert "Luo ensin rakennus" in chat("lisää väliseinä x=3000", ex)["reply"] and ex.calls == []


def test_remove_wall_and_unknown(ctx):
    ex = FakeExecutor()
    chat("poista seinä W5", ex, ctx)
    assert ex.calls == [("remove_wall", {"wall_id": "W5"})]
    r = chat("poista seinä W7", ex, ctx)["reply"]
    assert len(ex.calls) == 1 and "W7 ei löydy" in r
    chat("poista väliseinä", ex, ctx)      # ainoa väliseinä W5
    assert ex.calls[-1] == ("remove_wall", {"wall_id": "W5"})


def test_remove_exterior_wall_is_refused_in_chat(ctx):
    ex = FakeExecutor()
    r = chat("poista seinä W2", ex, ctx)["reply"]
    assert ex.calls == []   # ulkoseinän poisto vain käyttöliittymän vahvistuksella (QA BUG-017)
    assert "ulkoseinä" in r


def test_remove_terrace_and_opening(ctx):
    ex = FakeExecutor()
    chat("poista terassi T1", ex, ctx)
    chat("poista ikkuna O2", ex, ctx)
    assert ex.calls == [("remove_terrace", {"terrace_id": "T1"}), ("remove_opening", {"opening_id": "O2"})]
    r = chat("poista terassi T5", FakeExecutor(), ctx)["reply"]
    assert "T5 ei löydy" in r


# ---------------------------------------------------------------- katto

def test_roof_overhang_units(ctx):
    ex = FakeExecutor()
    chat("räystäs 600 mm", ex, ctx)
    chat("räystään ulottuma 0,8 m", ex, ctx)
    chat("räystäät 45 cm", ex, ctx)
    assert [a["overhang_mm"] for _, a in ex.calls] == [600.0, 800.0, 450.0]


def test_roof_overhang_out_of_range_is_validation_error(ctx):
    ex = FakeExecutor()
    out = chat("räystäs 3000 mm", ex, ctx)
    assert ex.calls == [] and out["tool_calls"][0]["ok"] is False
    assert "VALIDATION_ERROR" in out["reply"] and "0–2 000 mm" in out["reply"]


def test_shed_roof_and_high_side(ctx):
    ex = FakeExecutor()
    chat("pulpettikatto", ex, ctx)
    assert ex.calls[-1] == ("set_roof_type", {"type": "shed"})
    r = chat("vaihda pulpettikatto, korkea reuna pohjoisessa", ex, ctx)["reply"]
    # harja y-suunnassa → korkea reuna pohjoisessa vaatii harjan x-suuntaan, korkea puoli = max
    assert ex.calls[-1] == ("set_roof_type", {"type": "shed", "shed_high_side": "max", "ridge_axis": "x"})
    assert "pohjoissivulla" in r
    chat("pulpettikatto korkea puoli länteen", ex, ctx)
    assert ex.calls[-1] == ("set_roof_type", {"type": "shed", "shed_high_side": "min"})


def test_roof_combined_and_hip_refused(ctx):
    ex = FakeExecutor()
    chat("harjakatto 25 astetta ja räystäs 0,6 m", ex, ctx)
    assert ex.calls == [("set_roof_type", {"type": "gable"}), ("set_roof_pitch", {"pitch_deg": 25.0}),
                        ("set_roof_overhang", {"overhang_mm": 600.0})]
    r = chat("tee aumakatto", FakeExecutor(), ctx)["reply"]
    assert "Aumakattoa ei ole" in r


def test_shed_on_l_shape_reports_engine_error(ctx):
    msg = "Pulpettikattoa ei tueta L/T/U-muotoiselle rakennukselle; valitse harja- (gable) tai tasakatto (flat)."
    ex = FakeExecutor(fail={"set_roof_type": ("VALIDATION_ERROR", msg)})
    out = chat("pulpettikatto", ex, ctx)
    assert msg in out["reply"] and "Suunnitelmaa ei muutettu" in out["reply"]
    assert out["pending_approvals"] == []


def test_locked_roof_overhang_asks_approval(ctx):
    ex = FakeExecutor(locked={"set_roof_overhang"})
    out = chat("räystäs 700 mm", ex, ctx)
    assert ex.calls == [("set_roof_overhang", {"overhang_mm": 700.0})]
    assert "hyväksy" in out["reply"].lower()
    assert out["pending_approvals"][0]["name"] == "set_roof_overhang"


# ---------------------------------------------------------------- terassit

def test_add_terrace_south_centered(ctx):
    ex = FakeExecutor()
    out = chat("terassi 4 × 6 m etelään", ex, ctx)
    assert ex.calls == [("add_terrace", {"x_mm": 1000.0, "y_mm": -6000.0, "width_mm": 4000.0, "depth_mm": 6000.0})]
    assert "24,0 m²" in out["reply"] and "eteläsivulle" in out["reply"]


@pytest.mark.parametrize("msg,args", [
    ("lisää terassi 3 x 2 m itään", {"x_mm": 6000.0, "y_mm": 2500.0, "width_mm": 2000.0, "depth_mm": 3000.0}),
    ("tee terassi 3 x 2 m länteen", {"x_mm": -2000.0, "y_mm": 2500.0, "width_mm": 2000.0, "depth_mm": 3000.0}),
    ("terassi 3 x 2 m pohjoiseen", {"x_mm": 1500.0, "y_mm": 8000.0, "width_mm": 3000.0, "depth_mm": 2000.0}),
    ("lisää 24 m² terassi itäpuolelle", {"x_mm": 6000.0, "y_mm": 0.0, "width_mm": 3000.0, "depth_mm": 8000.0}),
])
def test_add_terrace_sides(msg, args, ctx):
    ex = FakeExecutor()
    chat(msg, ex, ctx)
    assert ex.calls == [("add_terrace", args)]


def test_add_terrace_without_building_or_size(ctx):
    ex = FakeExecutor()
    assert "Luo ensin rakennus" in chat("terassi 4 x 6 m etelään", ex)["reply"]
    assert "Kerro terassin koko" in chat("lisää terassi", ex, ctx)["reply"]
    assert ex.calls == []


def test_tee_terrace_with_building_word_is_not_create(ctx):
    ex = FakeExecutor()
    chat("tee 4 x 3 m terassi talon etelään", ex, ctx)
    assert names(ex) == ["add_terrace"]


def test_extend_terrace(ctx):
    ex = FakeExecutor()
    out = chat("laajenna terassia 2 m", ex, ctx)
    assert ex.calls == [("update_terrace", {"terrace_id": "T1", "x_mm": 0.0, "y_mm": -5000.0, "width_mm": 6000.0,
                                            "depth_mm": 5000.0})]
    assert "18,0 → 30,0 m²" in out["reply"]
    chat("levennä terassia T1 1 m", ex, ctx)
    assert ex.calls[-1][1] == {"terrace_id": "T1", "x_mm": -500.0, "y_mm": -3000.0, "width_mm": 7000.0,
                               "depth_mm": 3000.0}
    chat("pienennä terassia 50 cm", ex, ctx)
    assert ex.calls[-1][1]["y_mm"] == -2500.0 and ex.calls[-1][1]["depth_mm"] == 2500.0
    r = chat("pienennä terassia 4 m", ex, ctx)["reply"]
    assert "ei jäisi pinta-alaa" in r and len(ex.calls) == 3


def test_extend_terrace_no_terrace():
    ex = FakeExecutor()
    r = chat("laajenna terassia 2 m", ex, build_context(sample_spec_dict()))["reply"]
    assert ex.calls == [] and "ei ole terassia" in r


# ---------------------------------------------------------------- tarjoukset

def test_quote_margin_refused_in_customer_channel(ctx):
    ex = FakeExecutor(quotation_pricing=True)
    r = chat("tee tarjous katteella 20 %", ex, ctx)["reply"]
    assert ex.calls == [] and "myyjä" in r


def test_quote_margin_unsupported_tool_is_honest(ctx):
    ex = FakeExecutor()
    r = chat("tee tarjous katteella 20 %", ex, ctx, channel="internal")["reply"]
    assert ex.calls == [] and "ei vielä ota vastaan katetta" in r


def test_quote_margin_internal_channel(ctx):
    ex = FakeExecutor(quotation_pricing=True)
    out = chat("tee tarjous katteella 20 %", ex, ctx, channel="internal")
    assert ex.calls == [("generate_quotation", {"margin_pct": 20.0})]
    assert "kate 20 %" in out["reply"] and "luonnos" in out["reply"]
    chat("tee tarjous, 15 % kate ja alv 25,5 %", ex, ctx, channel="internal")
    assert ex.calls[-1] == ("generate_quotation", {"margin_pct": 15.0, "vat_pct": 25.5})
    r = chat("tee tarjous katteella 150 %", ex, ctx, channel="internal")["reply"]
    assert "ei kelpaa" in r and len(ex.calls) == 2


def test_quote_customer_name_and_validity(ctx):
    ex = FakeExecutor()
    chat("tee tarjous asiakkaalle Matti Virtanen, voimassa 60 päivää", ex, ctx)
    assert ex.calls == [("generate_quotation", {"customer_name": "Matti Virtanen", "valid_days": 60})]


@pytest.mark.parametrize("msg", ["lähetä tarjous asiakkaalle", "hyväksy tarjous", "hylkää tarjous TAR-2026-0001",
                                 "tarkasta tarjous"])
def test_quote_state_transitions_not_by_ai(msg, ctx):
    ex = FakeExecutor()
    r = chat(msg, ex, ctx)["reply"]
    assert ex.calls == [] and "draft" in r and "En voi" in r


def test_policy_quote_args():
    tools = FakeExecutor(quotation_pricing=True).list_tools()
    cust = {t["name"]: t for t in policy.filter_tools(tools, "customer")}["generate_quotation"]
    intr = {t["name"]: t for t in policy.filter_tools(tools, "internal")}["generate_quotation"]
    cp, ip = cust["input_schema"]["properties"], intr["input_schema"]["properties"]
    assert "margin_pct" not in cp and "vat_pct" not in cp and "internal_notes" not in cp
    assert "margin_pct" in ip and "vat_pct" in ip
    assert "manual_lines" not in cp and "manual_lines" not in ip
    assert policy.check_call("generate_quotation", {"margin_pct": 10}, "customer")["code"] == "ARG_NOT_ALLOWED"
    assert policy.check_call("generate_quotation", {"margin_pct": 10}, "internal") is None
    assert policy.check_call("generate_quotation", {"manual_lines": []}, "internal")["code"] == "ARG_NOT_ALLOWED"
    assert policy.check_call("generate_quotation", {"confirm_locked": True}, "internal")["code"] == "APPROVAL_REQUIRED"


# ---------------------------------------------------------------- yhteenveto ja konteksti

def test_area_summary_from_context():
    spec = spec_with_terrace()
    spec["floors"][0]["rooms"] = [{"id": "R1", "name": "tupa", "function": "olohuone",
                                   "polygon": [{"x": 202, "y": 202}, {"x": 5798, "y": 202}, {"x": 5798, "y": 3945},
                                               {"x": 202, "y": 3945}]}]
    model = {"issues": [], "logs": [], "production_blocked": True,
             "rooms": [{"room_id": "R1", "floor_id": "F0", "name": "tupa", "area_m2": 20.94, "perimeter_mm": 1}],
             "terraces": [{"terrace_id": "T1", "area_m2": 18.0, "perimeter_mm": 1, "level_mm": 0, "bbox": []}],
             "roof": {"area_m2": 72.746, "plan_area_m2": 63.0, "eave_z_mm": 2211.3, "ridge_z_mm": 4232.1,
                      "status": "simulated"}}
    ex = FakeExecutor()
    r = chat("mitkä ovat pinta-alat?", ex, build_context(spec, model))["reply"]
    assert ex.calls == []
    assert "48,0 m² ulkomitoin" in r and "tupa 20,9 m²" in r and "Terassi T1: 18,0 m², eteläsivulla" in r
    assert "harjakatto 30°" in r and "72,7 m²" in r and "simuloitu" in r


def test_context_phase2_fields():
    spec = spec_with_terrace()
    spec["roof"]["wings"] = [{"id": "A"}, {"id": "B"}]
    spec["footprint"] = {"shape": "L", "width_mm": 6000, "depth_mm": 8000, "main_depth_mm": 4000,
                         "wing_width_mm": 3000, "wing_direction": "north", "wing_position": "left",
                         "outline": [{"x": 0, "y": 0}, {"x": 6000, "y": 0}, {"x": 6000, "y": 4000}, {"x": 3000, "y": 4000},
                                     {"x": 3000, "y": 8000}, {"x": 0, "y": 8000}], "wall_ids": []}
    c = build_context(spec, {"issues": [], "logs": [], "roof": None, "rooms": [], "terraces": []},
                      quotations=[{"number": "TAR-2026-0001", "status": "draft", "total_incl_vat_eur": 1.0,
                                   "data": {"lines": ["x"]}, "internal_notes": "salainen"}])
    assert c["footprint"]["shape"] == "L" and c["footprint"]["main_depth_mm"] == 4000
    assert c["dimensions"]["area_m2_exterior"] == 36.0          # monikulmion ala, ei ympäröivä suorakaide
    assert c["dimensions"]["outer_max"] == {"x": 6000, "y": 8000}
    assert c["roof"]["wings"] == 2 and c["roof"]["geometry"] is None
    assert c["terraces"][0] == {"id": "T1", "area_m2": 18.0, "level_mm": 0, "bbox": [0.0, -3000.0, 6000.0, 0.0],
                                "rect": True, "side": "south"}
    assert c["quotations"] == [{"number": "TAR-2026-0001", "status": "draft", "total_incl_vat_eur": 1.0}]


def test_context_truncates_long_lists():
    spec = sample_spec_dict()
    ops = spec["floors"][0]["openings"]
    spec["floors"][0]["openings"] = [dict(ops[0], id=f"O{i}") for i in range(60)]
    c = build_context(spec, max_items=40)
    assert len(c["openings"]) == 40 and c["openings_truncated"] == 20


def test_orientation_l_shape_parity():
    """L-muodossa keskipistesääntö antaisi väärän suunnan siiven sisäseinälle; säteenheitto antaa ulkonormaalin."""
    h = 101.0
    pts = [(h, h), (10000 - h, h), (10000 - h, 4000 - h), (4000 - h, 4000 - h), (4000 - h, 8000 - h), (h, 8000 - h)]
    walls = []
    for i in range(6):
        a, b = pts[i], pts[(i + 1) % 6]
        walls.append({"id": f"W{i + 1}", "kind": "exterior", "profile_id": "vaara-stabil-202x260",
                      "start": {"x": a[0], "y": a[1]}, "end": {"x": b[0], "y": b[1]}, "locked": False})
    spec = sample_spec_dict()
    spec["floors"][0]["walls"] = walls
    spec["floors"][0]["openings"] = []
    c = build_context(spec)
    got = {w["id"]: w["orientation"] for w in c["walls"]}
    assert got == {"W1": "south", "W2": "east", "W3": "north", "W4": "east", "W5": "north", "W6": "west"}
    assert all(w["offset_right_sign"] == 1 for w in c["walls"])    # vastapäivään kiertävät seinät


def test_context_unchanged_by_new_commands(ctx):
    before = copy.deepcopy(ctx)
    for msg in ("laajenna terassia 2 m", "lisää väliseinä x=3000", "pulpettikatto korkea reuna pohjoisessa",
                "poista seinä W5", "pinta-alat"):
        chat(msg, FakeExecutor(), ctx)
    assert ctx == before


def test_system_prompt_mentions_phase2_rules():
    for needle in ("shape = rectangle | L | T | U", "add_interior_wall", "set_roof_overhang", "update_terrace",
                   "draft → reviewed", "Et koskaan keksi hintoja", "LOCKED_FIELD", "estävät tuotannon"):
        assert needle in SYSTEM_PROMPT, needle


def test_help_lists_new_commands():
    r = chat("mitä osaat?", FakeExecutor())["reply"]
    assert "L-mallinen" in r and "väliseinä" in r and "räystäs" in r and "poista terassi" in r


def test_orientation_words_do_not_match_inside_words(ctx):
    # "mitä" sisältää "itä" – ei saa tulkita itäseinäksi
    ex = FakeExecutor()
    r = chat("lisää ikkuna mitä suosittelet", ex, ctx)["reply"]
    assert ex.calls == [] and "Mihin seinään" in r


def test_ai_cannot_remove_exterior_wall():
    from app.ai.policy import denied_args
    assert "allow_exterior" in denied_args("remove_wall", "internal")
    assert "allow_exterior" in denied_args("remove_wall", "customer")

"""AI-simulaattorin testit (ei verkkoa, ei API-avainta)."""
from __future__ import annotations

import copy

import pytest

from app.ai import build_context, run_chat
from app.ai.testing import FakeExecutor, sample_spec_dict


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("AI_MODE", raising=False)


@pytest.fixture
def ctx():
    return build_context(sample_spec_dict())


def chat(msg, ex, ctx=None, history=None, **settings):
    return run_chat(msg, history or [], ctx or {}, ex, settings=settings or None)


def test_create_from_dimensions():
    ex = FakeExecutor()
    out = chat("Suunnittele 6 x 8 m mökki", ex)
    assert out["mode"] == "simulator"
    assert "Simulaattoritila" in out["reply"]
    assert ex.calls == [("create_building", {"width_mm": 6000.0, "depth_mm": 8000.0})]
    assert out["tool_calls"][0]["ok"] is True
    assert out["messages"][-2] == {"role": "user", "content": "Suunnittele 6 x 8 m mökki"}
    assert out["messages"][-1]["role"] == "assistant"


def test_create_from_area_rooms_terrace_profile_legacy_rooms():
    """Rekisteri ilman add_interior_walliä ja create_room ilman pakollista monikulmiota (vanha polku)."""
    ex = FakeExecutor(room_requires_polygon=False, drop_tools={"add_interior_wall"})
    out = chat("suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260", ex)
    names = [c[0] for c in ex.calls]
    assert names == ["create_building", "create_room", "create_room", "create_room", "add_terrace"]
    cb = ex.calls[0][1]
    assert cb == {"width_mm": 6700.0, "depth_mm": 9000.0, "exterior_profile_id": "vaara-stabil-202x260"}
    rooms = [c[1] for c in ex.calls if c[0] == "create_room"]
    assert rooms == [{"name": "makuuhuone 1", "function": "makuuhuone"},
                     {"name": "makuuhuone 2", "function": "makuuhuone"},
                     {"name": "sauna", "function": "sauna"}]
    assert ex.calls[-1][1] == {"x_mm": 0.0, "y_mm": -3700.0, "width_mm": 6700.0, "depth_mm": 3700.0}
    assert "6700 × 9000" in out["reply"]


def test_create_rooms_skipped_when_polygon_required_and_terrace_polygon():
    ex = FakeExecutor(room_requires_polygon=True, terrace_mode="polygon", drop_tools={"add_interior_wall"})
    out = chat("suunnittele 60 m2 mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 x 260", ex)
    names = [c[0] for c in ex.calls]
    assert names == ["create_building", "add_terrace"]
    poly = ex.calls[1][1]["polygon"]
    assert poly[0] == {"x": 0.0, "y": -3700.0} and poly[2] == {"x": 6700.0, "y": 0.0}
    assert "Huoneiden sijoittelu" in out["reply"]


def test_terrace_side_variant_schema():
    ex = FakeExecutor(terrace_mode="side")
    chat("suunnittele 6 x 8 m mökki ja 24 m² terassi", ex)
    assert ex.calls[-1] == ("add_terrace", {"width_mm": 6000.0, "depth_mm": 4000.0, "side": "south"})


def test_roof_pitch():
    ex = FakeExecutor()
    chat("muuta katon kaltevuudeksi 25 astetta", ex)
    assert ex.calls == [("set_roof_pitch", {"pitch_deg": 25.0})]


def test_add_window_east_wall_avoids_existing_opening(ctx):
    ex = FakeExecutor()
    out = chat("lisää ikkuna 1200 x 1200 itäseinään", ex, ctx)
    # W2 (itä) on 7 798 mm; O2 on välillä 2000–3200 → keskikohta 3300 ei käy (väli 300) → 3500
    assert ex.calls == [("add_window", {"wall_id": "W2", "offset_mm": 3500.0, "width_mm": 1200.0,
                                        "height_mm": 1200.0, "sill_mm": 900.0})]
    assert "W2" in out["reply"] and "itä" in out["reply"]


def test_add_door_default_size(ctx):
    ex = FakeExecutor()
    chat("lisää ovi pohjoisseinään", ex, ctx)
    name, args = ex.calls[0]
    assert name == "add_door" and args["wall_id"] == "W3"
    assert (args["width_mm"], args["height_mm"]) == (1000.0, 2100.0)
    assert "sill_mm" not in args


def test_add_window_without_building_asks():
    ex = FakeExecutor()
    out = chat("lisää ikkuna 1200 x 1200 itäseinään", ex, {})
    assert ex.calls == []
    assert "seinää" in out["reply"].lower()


def test_move_opening_right_and_left(ctx):
    ex = FakeExecutor()
    chat("siirrä ikkunaa O1 300 mm oikealle", ex, ctx)
    assert ex.calls[-1] == ("move_opening", {"opening_id": "O1", "offset_mm": 800.0})
    chat("siirrä ikkunaa O2 30 cm vasemmalle", ex, ctx)
    assert ex.calls[-1] == ("move_opening", {"opening_id": "O2", "offset_mm": 1700.0})


def test_move_unknown_opening(ctx):
    ex = FakeExecutor()
    out = chat("siirrä ikkunaa O9 300 mm oikealle", ex, ctx)
    assert ex.calls == [] and "O9" in out["reply"]


def test_set_profile_all_exterior():
    ex = FakeExecutor()
    chat("vaihda ulkoseinien profiiliksi 240 × 260", ex)
    assert ex.calls == [("set_log_profile", {"wall_id": "all_exterior", "profile_id": "vaara-stabil-240x260"})]


def test_unknown_profile_rejected():
    ex = FakeExecutor()
    out = chat("vaihda ulkoseinien profiiliksi 300 × 300", ex)
    assert ex.calls == [] and "ei ole VAARA-kirjastossa" in out["reply"]


def test_materials_and_costs():
    ex = FakeExecutor()
    chat("laske materiaalit", ex)
    chat("paljonko maksaa?", ex)
    assert [c[0] for c in ex.calls] == ["calculate_materials", "calculate_costs"]


def test_unknown_command_gives_help():
    ex = FakeExecutor()
    out = chat("mitä kuuluu?", ex)
    assert ex.calls == []
    assert "suunnittele 6 x 8 m mökki" in out["reply"] and "Simulaattoritila" in out["reply"]


def test_missing_tool_answers_honestly():
    ex = FakeExecutor(drop_tools={"set_roof_pitch"})
    out = chat("muuta katon kaltevuudeksi 25 astetta", ex)
    assert ex.calls == []
    assert "en osaa vielä" in out["reply"].lower()
    assert out["tool_calls"][0]["ok"] is False


def test_schema_mismatch_not_called():
    ex = FakeExecutor()
    ex.schemas["create_building"] = {"type": "object", "properties": {"width": {"type": "number"}},
                                     "required": ["width"], "additionalProperties": False}
    out = chat("suunnittele 6 x 8 m mökki", ex)
    assert ex.calls == []
    assert "en osaa vielä" in out["reply"].lower()


def test_optional_unknown_args_are_dropped():
    ex = FakeExecutor()
    del ex.schemas["create_building"]["properties"]["exterior_profile_id"]
    chat("suunnittele 6 x 8 m mökki, VAARA 202 x 260", ex)
    assert ex.calls == [("create_building", {"width_mm": 6000.0, "depth_mm": 8000.0})]


def test_locked_field_asks_approval_and_does_not_retry():
    ex = FakeExecutor(locked={"set_roof_pitch"})
    out = chat("muuta katon kaltevuudeksi 25 astetta", ex)
    assert ex.calls == [("set_roof_pitch", {"pitch_deg": 25.0})]
    assert all("confirm_locked" not in a for _, a in ex.calls)
    assert "hyväksy" in out["reply"].lower()
    assert out["pending_approvals"] == [{"name": "set_roof_pitch", "args": {"pitch_deg": 25.0},
                                         "reason": "Katto on lukittu."}]


def test_structural_question_disclaimer():
    ex = FakeExecutor()
    out = chat("Kestääkö katto lumikuorman?", ex)
    assert ex.calls == [] and "ei korvaa pätevää" in out["reply"]


def test_order_refused():
    ex = FakeExecutor()
    out = chat("lähetä tilaus Vaaralle", ex)
    assert ex.calls == [] and "En lähetä tilauksia" in out["reply"]


def test_tool_error_reported():
    ex = FakeExecutor(fail={"set_roof_pitch": ("VALIDATION", "Kaltevuus liian suuri.")})
    out = chat("muuta katon kaltevuudeksi 25 astetta", ex)
    assert "epäonnistui" in out["reply"] and "Kaltevuus liian suuri" in out["reply"]


def test_history_roundtrip_and_message_cap():
    ex = FakeExecutor()
    out1 = chat("laske materiaalit", ex)
    long_msg = "laske materiaalit " + "x" * 10000
    out2 = chat(long_msg, ex, history=out1["messages"])
    assert len(out2["messages"]) == 4
    assert len(out2["messages"][2]["content"]) <= 4000
    assert out2["messages"][1]["tool_calls"] == [{"name": "calculate_materials", "ok": True}]


def test_forced_simulator_even_with_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-used")
    ex = FakeExecutor()
    out = chat("laske materiaalit", ex, mode="simulator")
    assert out["mode"] == "simulator"


def test_context_unchanged_by_simulator(ctx):
    before = copy.deepcopy(ctx)
    chat("lisää ikkuna itäseinään", FakeExecutor(), ctx)
    assert ctx == before


# ---------------------------------------------------------------- nurkkatyypit (D-007)

@pytest.mark.parametrize("msg,ct", [
    ("vaihda nurkat citynurkiksi", "city"),
    ("Haluan citynurkat", "city"),
    ("tee nurkista lohenpyrstönurkat", "dovetail"),
    ("lohenpyrstönurkka", "dovetail"),
    ("vaihda ristinurkka", "cross"),
    ("haluan pitkät nurkat", "cross"),
    ("vaihda nurkat jiirinurkiksi", "miter"),
    ("jiirinurkka", "miter"),
    ("lyhytnurkka", "short"),
    ("tee lyhyet nurkat", "short"),
])
def test_corner_type_phrases(msg, ct, ctx):
    ex = FakeExecutor()
    out = chat(msg, ex, ctx)
    assert ex.calls == [("set_corner_type", {"corner_type": ct})]
    assert out["tool_calls"][0]["ok"] is True
    if ct != "cross":
        assert "simuloitu" in out["reply"]


def test_corner_overhang(ctx):
    ex = FakeExecutor()
    chat("vaihda ristinurkka, ulkonema 300 mm", ex, ctx)
    assert ex.calls == [("set_corner_type", {"corner_type": "cross", "corner_overhang_mm": 300.0})]


def test_create_with_city_corner():
    ex = FakeExecutor()
    chat("Suunnittele 6 x 8 m mökki citynurkilla", ex)
    assert ex.calls == [("create_building", {"width_mm": 6000.0, "depth_mm": 8000.0, "corner_type": "city"})]


def test_corner_tool_missing(ctx):
    ex = FakeExecutor(drop_tools={"set_corner_type"})
    out = chat("vaihda nurkat citynurkiksi", ex, ctx)
    assert ex.calls == [] and "ei ole käytettävissä" in out["reply"]

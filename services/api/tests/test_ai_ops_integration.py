"""Simulaattori oikeaa työkalurekisteriä (engine/logengine/ops.py) vasten.

Kevyt executor soveltaa muokkaavat työkalut `ops.apply_tool`-funktiolla muistissa olevaan speksiin.
Backendin oikea executor (tapahtumaloki, tietokanta) testataan backendin omissa testeissä.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT / "engine") not in sys.path:
    sys.path.insert(0, str(ROOT / "engine"))

ops = pytest.importorskip("logengine.ops")
fixtures = pytest.importorskip("logengine.fixtures")

from app.ai import build_context, run_chat  # noqa: E402


class OpsExecutor:
    def __init__(self, spec):
        self.spec = spec
        self.calls = []

    def list_tools(self):
        return [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in ops.TOOLS.values()]

    def call(self, name, args):
        self.calls.append((name, args))
        td = ops.TOOLS[name]
        try:
            if td.kind == "mutate":
                out = ops.apply_tool(self.spec, name, args)
                self.spec = out.spec
                return {"ok": True, "summary": out.summary, "issues": [], "error": None,
                        "data": {"changed_paths": out.changed_paths}}
            ops.validate_args(name, args)
            if td.kind == "blocked":
                raise ops.blocked_error(name, True)
            return {"ok": True, "summary": f"{name} laskettu.", "issues": [], "error": None, "data": None}
        except ops.ToolError as e:
            return {"ok": False, "summary": "", "issues": [], "error": {"code": e.code, "message": e.message},
                    "data": None}

    def ctx(self):
        return build_context(self.spec.model_dump(mode="json"))


@pytest.fixture(autouse=True)
def _sim(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)


def say(ex, msg):
    return run_chat(msg, [], ex.ctx(), ex, settings={"mode": "simulator"})


def test_full_conversation_against_real_registry():
    ex = OpsExecutor(fixtures.test_building())
    out = say(ex, "suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260")
    assert [c["name"] for c in out["tool_calls"]] == (["create_building"] + ["add_interior_wall"] * 3
                                                      + ["create_room"] * 4 + ["add_terrace"]), out["reply"]
    assert all(c["ok"] for c in out["tool_calls"]), out["reply"]
    assert ex.spec.terraces and len(ex.spec.floors[0].walls) == 7
    assert len(ex.spec.floors[0].rooms) == 4

    out = say(ex, "lisää ikkuna 1200 x 1200 itäseinään")
    assert out["tool_calls"][0]["ok"], out["reply"]
    win = ex.spec.floors[0].openings[-1]
    assert win.wall_id == "W2"

    before = win.offset_mm
    out = say(ex, f"siirrä ikkunaa {win.id} 300 mm oikealle")
    assert out["tool_calls"][0]["ok"], out["reply"]
    assert ex.spec.floors[0].openings[-1].offset_mm == before + 300

    out = say(ex, "vaihda ulkoseinien profiiliksi 240 × 260")
    assert out["tool_calls"][0]["ok"], out["reply"]
    assert {w.profile_id for w in ex.spec.floors[0].walls if w.kind.value == "exterior"} == {"vaara-stabil-240x260"}
    assert {w.profile_id for w in ex.spec.floors[0].walls if w.kind.value == "interior"} == {"vaara-stabil-110x210"}

    out = say(ex, "muuta katon kaltevuudeksi 25 astetta")
    assert out["tool_calls"][0]["ok"] and ex.spec.roof.pitch_deg == 25

    for msg, tool in (("laske materiaalit", "calculate_materials"), ("paljonko maksaa", "calculate_costs")):
        out = say(ex, msg)
        assert out["tool_calls"][0]["name"] == tool and out["tool_calls"][0]["ok"], out["reply"]


def test_simple_create_and_locked_roof():
    ex = OpsExecutor(fixtures.test_building())
    out = say(ex, "suunnittele 6 x 8 m mökki")
    assert out["tool_calls"][0]["ok"], out["reply"]
    ex.spec = ex.spec.model_copy(update={"roof": ex.spec.roof.model_copy(update={"locked": True})})
    out = say(ex, "muuta katon kaltevuudeksi 25 astetta")
    assert out["tool_calls"][0]["ok"] is False
    assert "hyväksy" in out["reply"].lower()
    assert ex.spec.roof.pitch_deg == 30
    assert all("confirm_locked" not in a for _, a in ex.calls)
    assert out["pending_approvals"][0]["name"] == "set_roof_pitch"


def test_ai_tool_list_excludes_lock_and_production_tools():
    from app.ai import policy

    names = {t["name"] for t in policy.filter_tools(OpsExecutor(fixtures.test_building()).list_tools(), "customer")}
    assert "set_lock" not in names and "export_manufacturing_data" not in names
    assert {"create_building", "add_window", "move_opening", "set_log_profile", "calculate_costs"} <= names
    unknown = (set(ops.TOOLS) - policy.allowed_tool_names("internal") - policy.PRODUCTION_TOOLS - {"set_lock"}
               - policy.SITE_USER_TOOLS)   # tontin lähtötiedot vain käyttäjältä (schema 1.5)
    assert not unknown, f"rekisterissä työkaluja, joita policy ei luokittele: {unknown}"


@pytest.mark.parametrize("msg,ct", [("vaihda nurkat citynurkiksi", "city"), ("lohenpyrstönurkka", "dovetail"),
                                    ("ristinurkka", "cross"), ("jiirinurkka", "miter"), ("lyhytnurkka", "short")])
def test_corner_types_against_real_registry(msg, ct):
    ex = OpsExecutor(fixtures.test_building())
    out = run_chat(msg, [], build_context(ex.spec.model_dump(mode="json")), ex)
    assert ex.calls and ex.calls[0][0] == "set_corner_type"
    assert ex.spec.corner_type.value == ct
    assert out["tool_calls"][0]["ok"] is True

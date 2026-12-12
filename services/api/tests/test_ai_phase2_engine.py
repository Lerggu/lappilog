"""Vaiheen 2 simulaattori oikeaa moottoria vasten (engine/logengine) sekä chat-API:n kautta (tapahtumaloki).

Ei verkkoa eikä API-avainta: simulaattori, oikea työkalurekisteri, oikea GeneratedModel.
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
from logengine.generate import generate_model  # noqa: E402
from logengine.library import load_library  # noqa: E402

from app.ai import build_context, run_chat  # noqa: E402

from test_ai_ops_integration import OpsExecutor  # noqa: E402

EXAMPLE = "suunnittele 60 m² mökki, kaksi makuuhuonetta, sauna ja 25 m² terassi, VAARA 202 × 260 mm"


@pytest.fixture(autouse=True)
def _sim(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("AI_MODE", raising=False)


def model_of(spec):
    return generate_model(spec, load_library(spec.manufacturer))


def say(ex, msg, **settings):
    spec = ex.spec
    ctx = build_context(spec.model_dump(mode="json"), model_of(spec).model_dump(mode="json"))
    return run_chat(msg, [], ctx, ex, settings={"mode": "simulator", **settings})


def test_example_command_against_engine():
    ex = OpsExecutor(fixtures.test_building())
    out = say(ex, EXAMPLE)
    assert all(c["ok"] for c in out["tool_calls"]), out["reply"]
    m = model_of(ex.spec)
    assert not [i for i in m.issues if i.severity.value == "error"], [i.message for i in m.issues]
    assert m.production_blocked is True                       # simuloidut säännöt estävät tuotannon
    rooms = {r.name: r.area_m2 for r in m.rooms}
    assert set(rooms) == {"makuuhuone 1", "makuuhuone 2", "sauna", "oleskelutila"}
    # simulaattorin yhteenveto vastaa moottorin laskemia aloja (0,1 m² tarkkuus)
    for name, area in rooms.items():
        assert f"{name} {area:.1f}".replace(".", ",") in out["reply"], (name, area)
    assert abs(sum(rooms.values()) - 52.5) < 0.1
    assert [round(t.area_m2, 1) for t in m.terraces] == [24.8]
    # väliseinät liittyvät T-liitoksin (3 seinää × 2 päätä)
    interior = {w.id for w in ex.spec.floors[0].walls if w.kind.value == "interior"}
    t_joints = [j for j in m.joints if set(j.wall_ids) & interior]
    assert len(interior) == 3 and len(t_joints) == 6
    assert m.roof is not None and m.roof.area_m2 > 0


@pytest.mark.parametrize("msg,shape,walls", [
    ("tee L-mallinen 10 × 8 m talo, siipi 4 m", "L", 6),
    ("tee T-mallinen 12 x 9 m talo", "T", 8),
    ("tee U-muotoinen 14 x 10 m talo, siivet etelään", "U", 8),
    ("tee L-mallinen 10 x 8 m talo, siipi 6 m oikealla, siipi itään", "L", 6),
])
def test_shapes_against_engine_and_orientation(msg, shape, walls):
    ex = OpsExecutor(fixtures.test_building())
    out = say(ex, msg)
    assert out["tool_calls"][0]["ok"], out["reply"]
    assert ex.spec.footprint.shape.value == shape and len(ex.spec.floors[0].walls) == walls
    m = model_of(ex.spec)
    assert not [i for i in m.issues if i.severity.value == "error"]
    # kontekstin ilmansuunnat = pohjamonikulmion (vastapäivään) sivujen ulkonormaalit
    ctx = build_context(ex.spec.model_dump(mode="json"), m.model_dump(mode="json"))
    fp = ex.spec.footprint
    by_id = {w["id"]: w for w in ctx["walls"]}
    for i, wid in enumerate(fp.wall_ids):
        a, b = fp.outline[i], fp.outline[(i + 1) % len(fp.outline)]
        dx, dy = b.x - a.x, b.y - a.y
        nx, ny = dy, -dx
        expect = ("east" if nx > 0 else "west") if abs(nx) > abs(ny) else ("north" if ny > 0 else "south")
        assert by_id[wid]["orientation"] == expect, (wid, by_id[wid])
    assert ctx["footprint"]["shape"] == shape
    assert ctx["roof"]["area_m2"] and ctx["roof"]["wings"] >= 2


def test_l_shape_conversation_against_engine():
    ex = OpsExecutor(fixtures.test_building())
    assert say(ex, "tee L-mallinen 10 × 8 m talo, siipi 4 m")["tool_calls"][0]["ok"]

    out = say(ex, "lisää väliseinä x=7000 kohdalle pohjois–eteläsuunnassa")
    assert out["tool_calls"][0]["ok"], out["reply"]
    new = ex.spec.floors[0].walls[-1]
    assert new.kind.value == "interior" and new.start.x == new.end.x == 7000

    out = say(ex, "räystäs 600 mm")
    assert out["tool_calls"][0]["ok"] and ex.spec.roof.overhang_mm == 600

    out = say(ex, "pulpettikatto")
    assert out["tool_calls"][0]["ok"] is False and ex.spec.roof.type.value == "gable"
    assert "VALIDATION_ERROR" in out["reply"] and "Suunnitelmaa ei muutettu" in out["reply"]

    out = say(ex, "terassi 4 × 6 m etelään")
    assert out["tool_calls"][0]["ok"], out["reply"]
    assert say(ex, "laajenna terassia 2 m")["tool_calls"][0]["ok"]
    assert abs(model_of(ex.spec).terraces[0].area_m2 - 32.0) < 1e-6

    out = say(ex, "pinta-alat")
    assert out["tool_calls"] == [] and "L-muotoinen" in out["reply"] and "32,0 m²" in out["reply"]

    assert say(ex, "poista terassi T1")["tool_calls"][0]["ok"] and ex.spec.terraces == []
    out = say(ex, f"poista seinä {new.id}")
    assert out["tool_calls"][0]["ok"] and new.id not in {w.id for w in ex.spec.floors[0].walls}


def test_shed_roof_rectangle_against_engine():
    ex = OpsExecutor(fixtures.test_building())
    out = say(ex, "vaihda pulpettikatto, korkea reuna pohjoisessa")
    assert out["tool_calls"][0]["ok"], out["reply"]
    r = ex.spec.roof
    assert r.type.value == "shed" and r.ridge_axis == "x" and r.shed_high_side == "max"
    m = model_of(ex.spec)
    assert m.roof is not None and m.roof.planes and len(m.roof.planes) == 1


def test_locked_roof_overhang_against_engine():
    ex = OpsExecutor(fixtures.test_building())
    ex.spec = ex.spec.model_copy(update={"roof": ex.spec.roof.model_copy(update={"locked": True})})
    out = say(ex, "räystäs 800 mm")
    assert out["tool_calls"][0]["ok"] is False and ex.spec.roof.overhang_mm == 500
    assert out["pending_approvals"][0]["name"] == "set_roof_overhang"
    assert "hyväksy" in out["reply"].lower()


def test_engine_rejects_bad_l_shape_with_clear_reply():
    ex = OpsExecutor(fixtures.test_building())
    out = say(ex, "tee L-mallinen 10 x 8 m talo, siipi 6 m, päärunko 4 m")
    assert out["tool_calls"][0]["ok"] is False
    assert "Siiven leveys" in out["reply"] and "Suunnitelmaa ei muutettu" in out["reply"]


# ---------------------------------------------------------------- chat-API ja tapahtumaloki (tietokanta)

def P(pid):
    return f"/api/projects/{pid}"


def test_chat_example_logs_every_tool_call_as_ai_event(client, owner, project):
    h, pid = owner["headers"], project["id"]
    r = client.post(P(pid) + "/chat", json={"message": EXAMPLE}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "simulator"
    calls = body["tool_calls"]
    assert [c["name"] for c in calls] == (["create_building"] + ["add_interior_wall"] * 3 + ["create_room"] * 4
                                          + ["add_terrace"]), body["reply"]
    assert all(c["ok"] for c in calls), body["reply"]
    assert len(body["model"]["rooms"]) == 4 and len(body["model"]["terraces"]) == 1
    assert body["version"] == 1 + len(calls)
    ev = client.get(P(pid) + "/events?limit=100", headers=h).json()
    ai = [e for e in ev if e["source"] == "ai"]
    assert sorted(e["tool"] for e in ai) == sorted(c["name"] for c in calls)
    assert not [e for e in ai if e["args"].get("confirm_locked")]
    # viimeinen muutos (terassi) on kumottavissa kuten käyttöliittymän muutos
    after = client.post(P(pid) + "/undo", headers=h).json()
    assert after["spec"]["terraces"] == [] and len(after["spec"]["floors"][0]["rooms"]) == 4


def test_chat_phase2_commands_and_quote(client, owner, project, db):
    from app.db.models import Organization
    db.get(Organization, owner["org_id"]).kind = "customer"      # asiakaskanava (org.kind != manufacturer)
    db.commit()
    h, pid = owner["headers"], project["id"]

    def chat(msg):
        r = client.post(P(pid) + "/chat", json={"message": msg}, headers=h)
        assert r.status_code == 200, r.text
        return r.json()

    b = chat("räystäs 600 mm")
    assert [(c["name"], c["ok"]) for c in b["tool_calls"]] == [("set_roof_overhang", True)]
    assert b["spec"]["roof"]["overhang_mm"] == 600
    b = chat("terassi 4 × 3 m etelään")
    assert b["tool_calls"][0]["ok"] and b["spec"]["terraces"][0]["id"] == "T1"
    b = chat("poista seinä W5")
    assert b["tool_calls"][0]["ok"] and "W5" not in {w["id"] for w in b["spec"]["floors"][0]["walls"]}
    # asiakkaan kanava: kate ei ole AI:n asetettavissa, eikä tarjousta tehdä eri arvolla
    b = chat("tee tarjous katteella 20 %")
    assert b["tool_calls"] == []
    assert client.get(P(pid) + "/quotations", headers=h).json() == []
    b = chat("tee tarjous")
    assert [(c["name"], c["ok"]) for c in b["tool_calls"]] == [("generate_quotation", True)], b["reply"]
    qs = client.get(P(pid) + "/quotations", headers=h).json()
    assert len(qs) == 1 and qs[0]["status"] == "draft"
    b = chat("lähetä tarjous asiakkaalle")
    assert b["tool_calls"] == [] and client.get(P(pid) + "/quotations", headers=h).json()[0]["status"] == "draft"
    ev = client.get(P(pid) + "/events?limit=100", headers=h).json()
    assert {e["tool"] for e in ev if e["source"] == "ai"} >= {"set_roof_overhang", "add_terrace", "remove_wall",
                                                              "generate_quotation"}

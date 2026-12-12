"""POST /chat: AI-muutokset kulkevat saman työkaluputken kautta (versio + tapahtuma, source=ai);
lukittua muutosta ei koskaan vahvisteta automaattisesti."""
import sys
import types

import pytest
from sqlalchemy import select


def _stub(monkeypatch, fn):
    import app.ai as ai  # noqa: F401  (todellinen moduuli, jos olemassa)
    monkeypatch.setattr(sys.modules["app.ai"], "run_chat", fn)


@pytest.fixture()
def ai_module(monkeypatch):
    try:
        import app.ai  # noqa: F401
    except Exception:
        mod = types.ModuleType("app.ai")
        mod.run_chat = None
        monkeypatch.setitem(sys.modules, "app.ai", mod)
    return sys.modules["app.ai"]


def test_chat_uses_tool_pipeline(client, owner, project, db, monkeypatch, ai_module):
    seen = {}

    def fake_run_chat(message, history, context, executor, *, settings=None):
        seen["context"] = context
        seen["history"] = history
        names = {t["name"] for t in executor.list_tools()}
        assert {"move_opening", "set_roof_pitch"} <= names
        assert all(set(t) == {"name", "description", "input_schema"} for t in executor.list_tools())
        ok = executor.call("set_roof_pitch", {"pitch_deg": 22})
        lock = executor.call("set_lock", {"target": "roof"})
        denied = executor.call("set_roof_pitch", {"pitch_deg": 10, "confirm_locked": True})
        bad = executor.call("move_opening", {"opening_id": "O1"})
        blocked = executor.call("export_manufacturing_data", {})
        calc = executor.call("validate_design", {})
        calls = [("set_roof_pitch", ok), ("set_lock", lock), ("set_roof_pitch", denied), ("move_opening", bad),
                 ("export_manufacturing_data", blocked), ("validate_design", calc)]
        seen["results"] = [r for _, r in calls]
        return {"reply": "Tehty.", "tool_calls": [{"name": n, "args": {}, "ok": r["ok"],
                                                    "result_summary": r["summary"]} for n, r in calls],
                "messages": history + [{"role": "user", "content": message},
                                       {"role": "assistant", "content": "Tehty."}]}

    monkeypatch.setattr(ai_module, "run_chat", fake_run_chat)
    h, pid = owner["headers"], project["id"]
    r = client.post(f"/api/projects/{pid}/chat", json={"message": "Kattokulma 22 astetta"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    ok, lock, denied, bad, blocked, calc = seen["results"]
    assert ok["ok"] and ok["data"]["version"] == 2 and ok["error"] is None
    assert lock["ok"]
    assert not denied["ok"] and denied["error"]["code"] == "LOCKED_FIELD"
    assert not bad["ok"] and bad["error"]["code"] == "VALIDATION_ERROR"
    assert not blocked["ok"] and blocked["error"]["code"] == "PRODUCTION_BLOCKED"
    assert calc["ok"] and calc["data"]["result"]["production_blocked"] is True
    assert body["reply"] == "Tehty." and body["spec"]["roof"]["pitch_deg"] == 22 and body["spec"]["roof"]["locked"]
    assert body["version"] == 3 and "model" in body
    assert seen["context"]["project"]["id"] == pid and seen["history"] == []

    from app.db.models import AIConversation, ToolEvent
    evs = db.scalars(select(ToolEvent).where(ToolEvent.project_id == project["id"], ToolEvent.source == "ai")).all()
    assert {e.tool for e in evs} == {"set_roof_pitch", "set_lock", "validate_design"}
    conv = db.scalar(select(AIConversation).where(AIConversation.project_id == project["id"]))
    assert len(conv.messages) == 2
    # toinen viesti saa historian
    r = client.post(f"/api/projects/{pid}/chat", json={"message": "kiitos"}, headers=h)
    assert len(seen["history"]) == 2
    assert client.get(f"/api/projects/{pid}/chat", headers=h).json()["messages"][-1]["content"] == "Tehty."
    # AI:n muutos on kumottavissa kuten UI:n
    assert client.post(f"/api/projects/{pid}/undo", headers=h).json()["spec"]["roof"]["locked"] is False


def test_chat_with_real_simulator(client, owner, project):
    try:
        import app.ai  # noqa: F401
        from app.ai import run_chat  # noqa: F401
    except Exception:
        pytest.skip("app.ai ei ole vielä saatavilla")
    h, pid = owner["headers"], project["id"]
    r = client.post(f"/api/projects/{pid}/chat", json={"message": "Muuta kattokaltevuus 25 asteeseen"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reply"]
    assert body["spec"]["roof"]["pitch_deg"] == 25 and body["version"] == 2


def test_chat_validation(client, owner, project):
    r = client.post(f"/api/projects/{project['id']}/chat", json={"message": ""}, headers=owner["headers"])
    assert r.status_code == 422 and r.json()["detail"]["code"] == "VALIDATION_ERROR"


def test_chat_ai_failure_rolls_back(client, owner, project, monkeypatch, ai_module):
    def boom(message, history, context, executor, *, settings=None):
        executor.call("set_roof_pitch", {"pitch_deg": 15})
        raise RuntimeError("verkko")

    monkeypatch.setattr(ai_module, "run_chat", boom)
    h, pid = owner["headers"], project["id"]
    r = client.post(f"/api/projects/{pid}/chat", json={"message": "x"}, headers=h)
    assert r.status_code == 502 and r.json()["detail"]["code"] == "AI_ERROR"
    d = client.get(f"/api/projects/{pid}", headers=h).json()
    assert d["version"] == 1 and d["spec"]["roof"]["pitch_deg"] == 30

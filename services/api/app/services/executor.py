"""ToolExecutor-toteutus AI:lle (app.ai.ToolExecutor -protokolla).

Kutsuu täsmälleen samaa putkea kuin POST /api/projects/{id}/tools/{name}, joten AI:n muutokset versioidaan
ja kirjataan kuten käyttöliittymän muutokset (source = "ai"). Lukitun ominaisuuden muutos palautetaan
virheenä LOCKED_FIELD; AI ei voi vahvistaa sitä (confirm_locked poistetaan aina).
"""
from __future__ import annotations

from typing import Any

from logengine.model import Severity
from logengine.ops import TOOLS, ToolError
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..errors import ApiError
from . import projects as svc

_ISSUE_SEVERITIES = {Severity.error.value, Severity.warning.value, Severity.blocks_production.value}


class ProjectToolExecutor:
    def __init__(self, db: Session, ctx: Ctx, project_id: str):
        self.db, self.ctx, self.project_id = db, ctx, project_id
        self.calls: list[dict[str, Any]] = []
        self.last_state: dict[str, Any] | None = None

    def list_tools(self) -> list[dict]:
        return [{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                for t in TOOLS.values()]

    def call(self, name: str, args: dict) -> dict:
        args = dict(args or {}) if isinstance(args, dict) else args
        if isinstance(args, dict):
            args.pop("confirm_locked", None)
        sp = self.db.begin_nested()
        try:
            res = svc.run_tool(self.db, self.ctx, self.project_id, name, args, source="ai")
            sp.commit()
        except ToolError as e:
            if sp.is_active:
                if e.code in svc.KEEP_AUDIT_CODES:
                    sp.commit()      # säilytä audit-merkintä kieltäytymisestä
                else:
                    sp.rollback()
            out = {"ok": False, "summary": e.message, "issues": [], "error": {"code": e.code, "message": e.message},
                   "data": None}
            self.calls.append({"name": name, "ok": False, "error": e.code})
            return out
        except ApiError as e:
            if sp.is_active:
                sp.rollback()
            d = e.detail if isinstance(e.detail, dict) else {"code": "ERROR", "message": str(e.detail)}
            self.calls.append({"name": name, "ok": False, "error": d.get("code")})
            return {"ok": False, "summary": d.get("message", ""), "issues": [],
                    "error": {"code": d.get("code"), "message": d.get("message")}, "data": None}
        self.last_state = res
        issues = [i for i in res["issues"] if i["severity"] in _ISSUE_SEVERITIES][:20]
        data: dict[str, Any] = {"event_id": res["event_id"], "version": res["version"],
                                "changed_paths": res["changed_paths"][:30]}
        if "result" in res:
            data["result"] = res["result"]
        self.calls.append({"name": name, "ok": True, "event_id": res["event_id"]})
        return {"ok": True, "summary": res["summary"], "issues": issues, "error": None, "data": data}

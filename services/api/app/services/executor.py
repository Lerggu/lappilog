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
            args.pop("confirm_replace", None)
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
            data["result"] = _compact_result(name, res["result"], args)
        self.calls.append({"name": name, "ok": True, "event_id": res["event_id"]})
        return {"ok": True, "summary": res["summary"], "issues": issues, "error": None, "data": data}


_COMPONENT_KEYS = ("id", "manufacturer", "model", "type", "subtype", "use", "category", "status", "price_eur",
                   "price_unit", "width_mm", "height_mm", "size_range", "power_kw", "room_min_m3", "room_max_m3",
                   "tiers", "flue_diameter_mm", "outer_diameter_mm", "finish", "wood", "profile", "length_mm",
                   "parametric", "u_value", "color_code", "color_name", "hex", "min_pitch_deg", "max_pitch_deg")
AI_COMPONENT_ITEMS = 12
AI_COLORS_PER_ITEM = 12


def _compact_colors(colors: list, query: str | None) -> list[dict]:
    q = (query or "").lower()
    rows = [c for c in colors if isinstance(c, dict)]
    if q:
        rows = [c for c in rows if q in f"{c.get('code') or ''} {c.get('name') or ''}".lower()] or rows
    return [{k: c.get(k) for k in ("code", "name", "hex", "color_family") if c.get(k) is not None}
            for c in rows[:AI_COLORS_PER_ITEM]]


def _compact_result(name: str, result: Any, args: dict | None = None) -> Any:
    """list_components: mallille vain tunnistus- ja valintakentät (token-raja); koko tuote haetaan GET /api/components/{id}."""
    if name == "list_templates" and isinstance(result, dict):
        items = [{"id": t.get("id"), "name": t.get("name"), "category": t.get("category"),
                  "description": str(t.get("description") or "")[:110],
                  "preview": {k: (t.get("preview") or {}).get(k) for k in ("area_m2", "rooms", "features")},
                  "param_names": [p.get("name") for p in t.get("params") or []]} for t in result.get("items") or []]
        return {"total": result.get("total"), "items": items, "unsupported": [u.get("id") for u in
                                                                              result.get("unsupported") or []]}
    if name != "list_components" or not isinstance(result, dict):
        return result
    cap = min(AI_COMPONENT_ITEMS, int((args or {}).get("limit") or AI_COMPONENT_ITEMS))
    items = []
    for it in (result.get("items") or [])[:cap]:
        row = {k: it[k] for k in _COMPONENT_KEYS if k in it}
        if it.get("colors"):
            row["colors"] = _compact_colors(it["colors"], (args or {}).get("color"))
            row["colors_total"] = len(it["colors"])
        items.append(row)
    out = {k: v for k, v in result.items() if k != "items"}
    out["items"] = items
    out["truncated"] = bool(result.get("truncated")) or len(result.get("items") or []) > cap
    out["shown"] = len(items)
    return out

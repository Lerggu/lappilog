"""AI-chat: Claude API -tool calling validoitujen työkalujen päällä, tai sääntöpohjainen simulaattori.

Backend käyttää tätä rajapintaa:

    from app.ai import run_chat, build_context, ToolExecutor

    ctx = build_context(spec.model_dump(mode="json"), model.model_dump(mode="json"))
    out = run_chat(message, history, ctx, executor)
    # out = {"reply", "tool_calls": [{name, args, ok, result_summary}], "messages",
    #        "mode": "claude"|"simulator", "pending_approvals": [...], ("usage"), ("error")}

`history` = edellisen vuoron `out["messages"]` (tallennetaan AIConversations-tauluun).
Ilman ANTHROPIC_API_KEY-muuttujaa (tai AI_MODE=simulator) käytetään simulaattoria.
Katso docs/AI_AGENTS.md.
"""
from __future__ import annotations

import logging
from typing import Protocol, runtime_checkable

from .common import clip
from .config import AISettings, load_settings
from .context import build_context

__all__ = ["ToolExecutor", "run_chat", "build_context", "AISettings", "load_settings"]

log = logging.getLogger("app.ai")


@runtime_checkable
class ToolExecutor(Protocol):
    def list_tools(self) -> list[dict]:
        """[{name, description, input_schema}] – sama rekisteri kuin GET /api/tools."""
        ...

    def call(self, name: str, args: dict) -> dict:
        """{"ok": bool, "summary": str, "issues": list[dict], "error": {"code","message"} | None, "data": dict | None}

        Executor validoi argumentit, soveltaa muutoksen projektiin, kirjaa tapahtumalokin ja
        palauttaa LOCKED_FIELD-virheen lukitun ominaisuuden muutoksesta (AI ei koskaan lähetä
        confirm_locked-argumenttia).
        """
        ...


def run_chat(message: str, history: list[dict], context: dict, executor: ToolExecutor, *,
             settings: dict | None = None) -> dict:
    cfg = load_settings(settings)
    text = clip(message, cfg.message_max_chars)
    log.debug("AI-chat: tila=%s viestin pituus=%d historia=%d", "claude" if cfg.use_claude else "simulator",
              len(text), len(history or []))
    if cfg.use_claude:
        from .claude_agent import run_claude
        return run_claude(text, history or [], context or {}, executor, cfg)
    from .simulator import run_simulator
    return run_simulator(text, history or [], context or {}, executor, cfg)

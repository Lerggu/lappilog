"""POST /chat: keskustelu tallennetaan ai_conversations-tauluun (projekti + käyttäjä)."""
from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import Ctx
from ..config import get_settings
from ..db.models import AIConversation
from ..errors import ApiError
from . import engine as eng
from . import projects as svc
from .audit import audit
from .executor import ProjectToolExecutor

MAX_STORED_MESSAGES = 200
log = logging.getLogger("app.chat")


def _ai() -> tuple[Callable, Optional[Callable]]:
    try:
        from app.ai import run_chat  # type: ignore
    except Exception as e:  # pragma: no cover - riippuu ai-moduulin tilasta
        raise ApiError(503, "AI_UNAVAILABLE", f"AI-palvelu ei ole käytettävissä ({type(e).__name__}).") from None
    try:
        from app.ai import build_context  # type: ignore
    except Exception:  # pragma: no cover
        build_context = None
    return run_chat, build_context


def chat(db: Session, ctx: Ctx, project_id: str, message: str) -> dict[str, Any]:
    run_chat, build_context = _ai()
    project = svc.get_project(db, ctx, project_id)
    conv = db.scalar(select(AIConversation).where(AIConversation.project_id == project.id,
                                                  AIConversation.user_id == ctx.user_id).with_for_update())
    if conv is None:
        conv = AIConversation(organization_id=ctx.org_id, project_id=project.id, user_id=ctx.user_id, messages=[])
        db.add(conv)
        db.flush()
    spec = svc.spec_of(svc.version_row(db, project))
    model = eng.model_for(spec)
    spec_d, model_d = spec.model_dump(mode="json"), model.model_dump(mode="json")
    if build_context is not None:
        context = build_context(spec_d, model_d)
    else:  # pragma: no cover
        context = {"spec": spec_d, "issues": model_d["issues"]}
    context = {**context, "project": {"id": str(project.id), "name": project.name,
                                      "version": project.current_version}, "role": ctx.role}
    s = get_settings()
    settings = {"model": s.ANTHROPIC_MODEL} if s.ANTHROPIC_MODEL else None

    executor = ProjectToolExecutor(db, ctx, str(project.id))
    try:
        out = run_chat(message, list(conv.messages or []), context, executor, settings=settings)
    except ApiError:
        raise
    except Exception as e:  # AI-palvelun virhe: ei osittaisia muutoksia
        db.rollback()
        log.exception("AI-chat epäonnistui")
        raise ApiError(502, "AI_ERROR", f"AI-palvelu ei vastannut ({type(e).__name__}). Muutoksia ei tallennettu.") from None

    msgs = list(out.get("messages") or [])[-MAX_STORED_MESSAGES:]
    conv.messages = msgs
    audit(db, ctx, "ai.chat", "project", str(project.id),
          {"tool_calls": [c.get("name") for c in out.get("tool_calls", [])], "mode": out.get("mode")})
    db.refresh(project)
    spec = svc.spec_of(svc.version_row(db, project))
    model = eng.model_for(spec)
    return {"reply": out.get("reply", ""), "tool_calls": out.get("tool_calls", []), "mode": out.get("mode"),
            "pending_approvals": out.get("pending_approvals", []), **svc.state_json(db, project, spec, model)}

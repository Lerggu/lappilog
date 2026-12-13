"""POST /chat: keskustelu tallennetaan ai_conversations-tauluun (projekti + käyttäjä)."""
from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from logengine.countries import get_country

from ..auth import Ctx
from ..config import get_settings
from ..db.models import AIConversation, AuditLog
from ..errors import ApiError
from ..ratelimit import check_ai_user_rate, too_many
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


def channel_for(ctx: Ctx) -> str:
    """AI-kanava päätetään palvelimella käyttäjän roolista ja organisaation lajista, ei koskaan viestistä (SEC-005):
    owner/designer valmistajaorganisaatiossa → internal (myös tilausluonnos), muuten customer."""
    kind = getattr(ctx.org, "kind", None) or "customer"
    return "internal" if kind == "manufacturer" and ctx.role in ("owner", "designer") else "customer"


def _check_quota(db: Session, ctx: Ctx) -> None:
    """Per-organisaatio AI-viestikiintiö UTC-vuorokaudessa (SEC-008); laskuri = audit_logs 'ai.chat' (yhteinen
    kaikille prosesseille). Lisäksi käyttäjäkohtainen minuuttiraja (prosessikohtainen)."""
    limit = get_settings().AI_DAILY_MESSAGES_PER_ORG
    if limit > 0:
        now = datetime.now(timezone.utc)
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        used = db.scalar(select(func.count()).select_from(AuditLog).where(
            AuditLog.organization_id == ctx.org_id, AuditLog.action == "ai.chat", AuditLog.created_at >= start)) or 0
        if used >= limit:
            e = too_many(f"Organisaation päivittäinen AI-kiintiö ({limit} viestiä) on käytetty. Kiintiö nollautuu "
                         "keskiyöllä (UTC).", (86400 - (now - start).total_seconds()), code="AI_QUOTA_EXCEEDED")
            e.detail["limit"] = limit
            raise e
    check_ai_user_rate(str(ctx.user_id))


def chat(db: Session, ctx: Ctx, project_id: str, message: str) -> dict[str, Any]:
    run_chat, build_context = _ai()
    project = svc.get_project(db, ctx, project_id)
    _check_quota(db, ctx)
    conv = db.scalar(select(AIConversation).where(AIConversation.project_id == project.id,
                                                  AIConversation.user_id == ctx.user_id).with_for_update().execution_options(populate_existing=True))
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
    site_country = project.country or ctx.org.country
    cprof = get_country(site_country)
    country_info = ({"code": cprof["code"], "name": cprof["name"].get(ctx.lang) or cprof["name"]["en"],
                     "currency": cprof["currency"]} if cprof else None)
    context = {**context, "project": {"id": str(project.id), "name": project.name,
                                      "version": project.current_version}, "role": ctx.role,
               # vaihe 5: kieli ja maa; rakennusmääräyksiä ei mallinneta (ei määräystenmukaisuusväitteitä)
               "locale": {"language": ctx.lang, "country": site_country, "building_regulations": "not_modelled"}}
    s = get_settings()
    channel = channel_for(ctx)
    settings: dict[str, Any] = {"channel": channel, "lang": ctx.lang, "country": country_info}
    if s.ANTHROPIC_MODEL:
        settings["model"] = s.ANTHROPIC_MODEL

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
          {"tool_calls": [c.get("name") for c in out.get("tool_calls", [])], "mode": out.get("mode"),
           "channel": channel, "usage": out.get("usage")})
    db.refresh(project)
    spec = svc.spec_of(svc.version_row(db, project))
    model = eng.model_for(spec)
    return {"reply": out.get("reply", ""), "tool_calls": out.get("tool_calls", []), "mode": out.get("mode"),
            "pending_approvals": out.get("pending_approvals", []), **svc.state_json(db, project, spec, model)}

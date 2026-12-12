from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from ..auth import Ctx
from ..db.models import AuditLog


def audit(db: Session, ctx: Optional[Ctx], action: str, entity_type: Optional[str] = None,
          entity_id: Optional[str] = None, data: Optional[dict[str, Any]] = None) -> None:
    db.add(AuditLog(organization_id=ctx.org_id if ctx else None, user_id=ctx.user_id if ctx else None,
                    action=action, entity_type=entity_type, entity_id=entity_id, data=data or {}))

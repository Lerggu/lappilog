"""Kehitysdatan siemen (idempotentti). Käyttö: `python -m app.seed` (vain APP_ENV=dev tai test).

Luo organisaation "Demo", käyttäjän demo@lappilog.local / demo (omistaja), testirakennusprojektin (§17)
ja yleisen ESIMERKKIhinnaston price_lists-tauluun. Ei koskaan tuotannossa.
"""
from __future__ import annotations

import sys

from sqlalchemy import select

from .auth import Ctx, hash_password
from .config import get_settings
from .db import SessionLocal
from .db.models import Membership, Organization, PriceList, Project, User
from .services import engine as eng
from .services.projects import create_project

DEMO_EMAIL = "demo@lappilog.local"
DEMO_PASSWORD = "demo"
DEMO_ORG = "Demo"
DEMO_PROJECT = "Testirakennus §17"


def seed() -> dict:
    s = get_settings()
    if not s.is_dev:
        raise SystemExit(f"Siementä ei ajeta ympäristössä APP_ENV={s.APP_ENV} (vain dev/test).")
    db = SessionLocal()
    try:
        created = []
        org = db.scalar(select(Organization).where(Organization.name == DEMO_ORG).order_by(Organization.created_at))
        if org is None:
            org = Organization(name=DEMO_ORG, kind="manufacturer")
            db.add(org)
            db.flush()
            created.append("organization")
        elif org.kind != "manufacturer":
            org.kind = "manufacturer"      # demo-organisaatio on valmistaja/myyjä (sisäinen AI-kanava)
        user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if user is None:
            user = User(email=DEMO_EMAIL, password_hash=hash_password(DEMO_PASSWORD), display_name="Demo-käyttäjä")
            db.add(user)
            db.flush()
            created.append("user")
        m = db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.organization_id == org.id))
        if m is None:
            db.add(Membership(user_id=user.id, organization_id=org.id, role="owner"))
            db.flush()
            created.append("membership")
        if db.scalar(select(PriceList).where(PriceList.organization_id.is_(None), PriceList.manufacturer == "vaara")) is None:
            data = eng.file_pricing("vaara")
            db.add(PriceList(organization_id=None, manufacturer="vaara", version=str(data.get("pricing_version")),
                             data=data, is_example=bool(data.get("is_example", True))))
            created.append("price_list")
        if db.scalar(select(Project).where(Project.organization_id == org.id, Project.name == DEMO_PROJECT)) is None:
            create_project(db, Ctx(user=user, org=org, role="owner"), DEMO_PROJECT, "test_building")
            created.append("project")
        db.commit()
        return {"organization_id": str(org.id), "user": DEMO_EMAIL, "created": created}
    finally:
        db.close()


if __name__ == "__main__":
    out = seed()
    print(f"Siemen valmis: {out}", file=sys.stdout)

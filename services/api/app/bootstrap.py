"""Ensimmäisen omistajakäyttäjän luonti pilviympäristössä (idempotentti).

Ajetaan kontin käynnistyksessä migraatioiden jälkeen: `python -m app.bootstrap`.
Toimii vain, jos BOOTSTRAP_OWNER_EMAIL ja BOOTSTRAP_OWNER_PASSWORD on asetettu (salasana Key Vaultista).
Olemassa olevan käyttäjän salasanaa ei koskaan muuteta. Stagingissa luodaan lisäksi §17-testirakennusprojekti.
"""
from __future__ import annotations

import os
import sys

from sqlalchemy import select

from .auth import Ctx, hash_password
from .config import get_settings
from .db import SessionLocal
from .db.models import Membership, Organization, PriceList, Project, User
from .services import engine as eng
from .services.projects import create_project

ORG_NAME = "Lappilog"
DEMO_PROJECT = "Testirakennus §17"


def bootstrap(email: str, password: str) -> dict:
    s = get_settings()
    db = SessionLocal()
    try:
        created: list[str] = []
        email = email.strip().lower()
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, password_hash=hash_password(password), display_name="Omistaja")
            db.add(user)
            db.flush()
            created.append("user")
        org = db.scalar(select(Organization).where(Organization.name == ORG_NAME).order_by(Organization.created_at))
        if org is None:
            org = Organization(name=ORG_NAME, kind="manufacturer")
            db.add(org)
            db.flush()
            created.append("organization")
        if db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.organization_id == org.id)) is None:
            db.add(Membership(user_id=user.id, organization_id=org.id, role="owner"))
            db.flush()
            created.append("membership")
        if db.scalar(select(PriceList).where(PriceList.organization_id.is_(None), PriceList.manufacturer == "vaara")) is None:
            data = eng.file_pricing("vaara")
            db.add(PriceList(organization_id=None, manufacturer="vaara", version=str(data.get("pricing_version")),
                             data=data, is_example=bool(data.get("is_example", True))))
            created.append("price_list")
        if s.APP_ENV != "production" and db.scalar(
                select(Project).where(Project.organization_id == org.id, Project.name == DEMO_PROJECT)) is None:
            create_project(db, Ctx(user=user, org=org, role="owner"), DEMO_PROJECT, "test_building")
            created.append("project")
        db.commit()
        return {"user": email, "created": created}
    finally:
        db.close()


def main() -> None:
    email = os.environ.get("BOOTSTRAP_OWNER_EMAIL", "").strip()
    password = os.environ.get("BOOTSTRAP_OWNER_PASSWORD", "")
    if not email or not password:
        print("Bootstrap ohitettu (BOOTSTRAP_OWNER_EMAIL/PASSWORD puuttuu).")
        return
    if len(password) < 12:
        raise SystemExit("BOOTSTRAP_OWNER_PASSWORD on liian lyhyt (vähintään 12 merkkiä).")
    out = bootstrap(email, password)
    print(f"Bootstrap valmis: {out['user']} luotu: {out['created'] or 'ei mitään (jo olemassa)'}", file=sys.stdout)


if __name__ == "__main__":
    main()

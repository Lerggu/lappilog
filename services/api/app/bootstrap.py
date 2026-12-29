"""Ensimmäisen omistajakäyttäjän luonti pilviympäristössä (idempotentti).

Ajetaan kontin käynnistyksessä migraatioiden jälkeen: `python -m app.bootstrap`.
Toimii vain, jos BOOTSTRAP_ENABLED=true sekä BOOTSTRAP_OWNER_EMAIL ja BOOTSTRAP_OWNER_PASSWORD on asetettu
(salasana Key Vaultista). Olemassa olevan käyttäjän salasanaa EI muuteta, paitsi jos BOOTSTRAP_ROTATE=true
(salasanan kierto: päivittää vain bootstrap-käyttäjän salasanan). Stagingissa luodaan lisäksi §17-testirakennusprojekti.
"""
from __future__ import annotations

import os
import sys

from sqlalchemy import select

from .auth import Ctx, hash_password
from .config import get_settings
from .db import SessionLocal
from .db.models import Membership, OrgConfiguratorSettings, Organization, PriceList, Project, User
from .services import engine as eng
from .services.projects import create_project

ORG_NAME = "Lappilog"
ORG_SLUG = "lappilog"      # varattu slug (RESERVED_SLUGS): vain operaattori/bootstrap asettaa; konfiguraattorin oletusvalmistaja
DEMO_PROJECT = "Testirakennus §17"


def bootstrap(email: str, password: str, rotate: bool = False) -> dict:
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
        elif rotate:
            user.password_hash = hash_password(password)
            created.append("password_rotated")
        org = db.scalar(select(Organization).where(Organization.name == ORG_NAME).order_by(Organization.created_at))
        if org is None:
            org = Organization(name=ORG_NAME, kind="manufacturer")
            db.add(org)
            db.flush()
            created.append("organization")
        # Konfiguraattori julkaistuna valmistajaorganisaatiolle (hinnat näkyvissä; omistaja voi muuttaa PATCH /api/org/configurator)
        if org.slug is None and db.scalar(select(Organization.id).where(Organization.slug == ORG_SLUG)) is None:
            org.slug = ORG_SLUG
            created.append("slug")
        if db.get(OrgConfiguratorSettings, org.id) is None:
            db.add(OrgConfiguratorSettings(organization_id=org.id, enabled=True, configurator_show_prices=True,
                                           allowed_origins=[]))
            created.append("configurator")
        if db.scalar(select(Membership).where(Membership.user_id == user.id, Membership.organization_id == org.id)) is None:
            db.add(Membership(user_id=user.id, organization_id=org.id, role="owner"))
            db.flush()
            created.append("membership")
        # Yleinen hinnasto on tiedoston kopio: kun tiedosto muuttuu, lisätään uusi versio (vanhat rivit jäävät historiaksi).
        # Organisaatioiden omiin hinnastoihin ei kosketa.
        data = eng.file_pricing("vaara")
        latest = db.scalars(select(PriceList).where(PriceList.organization_id.is_(None), PriceList.manufacturer == "vaara")
                            .order_by(PriceList.created_at.desc())).first()
        if latest is None or latest.data != data:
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
    if os.environ.get("BOOTSTRAP_ENABLED", "").strip().lower() != "true":
        print("Bootstrap ohitettu (BOOTSTRAP_ENABLED ei ole true).")
        return
    email = os.environ.get("BOOTSTRAP_OWNER_EMAIL", "").strip()
    password = os.environ.get("BOOTSTRAP_OWNER_PASSWORD", "")
    if not email or not password:
        print("Bootstrap ohitettu (BOOTSTRAP_OWNER_EMAIL/PASSWORD puuttuu).")
        return
    if len(password) < 12:
        raise SystemExit("BOOTSTRAP_OWNER_PASSWORD on liian lyhyt (vähintään 12 merkkiä).")
    rotate = os.environ.get("BOOTSTRAP_ROTATE", "").strip().lower() == "true"
    out = bootstrap(email, password, rotate)
    print(f"Bootstrap valmis: {out['user']} luotu: {out['created'] or 'ei mitään (jo olemassa)'}", file=sys.stdout)


if __name__ == "__main__":
    main()

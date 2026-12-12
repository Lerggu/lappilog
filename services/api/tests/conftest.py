"""Testit ajetaan oikeaa PostgreSQL-kantaa vasten.

TEST_DATABASE_URL (oletus postgresql+psycopg://postgres@localhost:55432/lappilog_test) tyhjennetään
(DROP SCHEMA public CASCADE) ja migroidaan `alembic upgrade head` -komennolla istunnon alussa.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://postgres@localhost:55432/lappilog_test")
os.environ["DATABASE_URL"] = TEST_DB
os.environ["APP_ENV"] = "test"
os.environ["MATERIALS_TIME_LIMIT_S"] = "1"
os.environ.pop("ANTHROPIC_API_KEY", None)
# Testit lähettävät kymmeniä chat-viestejä peräkkäin (fuzz); minuuttiraja testataan erikseen (test_hardening.py).
os.environ.setdefault("AI_MESSAGES_PER_MINUTE_PER_USER", "100000")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

API_DIR = Path(__file__).resolve().parents[1]


def alembic_cfg(url: str) -> Config:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def reset_db(url: str) -> None:
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    eng.dispose()


@pytest.fixture(scope="session")
def _db():
    reset_db(TEST_DB)
    command.upgrade(alembic_cfg(TEST_DB), "head")
    yield


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """Prosessikohtaiset rajoittimet (kirjautuminen, AI) nollataan jokaisen testin alussa."""
    from app.ratelimit import reset_all
    reset_all()
    yield


@pytest.fixture(scope="session")
def client(_db):
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db(_db):
    from app.db import SessionLocal
    s = SessionLocal()
    yield s
    s.close()


def make_user(role: str = "owner", org_id: uuid.UUID | None = None, password: str = "salasana-123",
              kind: str = "manufacturer"):
    """Luo (organisaation ja) käyttäjän. Palauttaa (email, password, org_id)."""
    from app.auth import hash_password
    from app.db import SessionLocal
    from app.db.models import Membership, Organization, User
    s = SessionLocal()
    try:
        if org_id is None:
            org = Organization(name=f"Org {uuid.uuid4().hex[:6]}", kind=kind)
            s.add(org)
            s.flush()
            org_id = org.id
        email = f"u{uuid.uuid4().hex[:10]}@example.test"
        u = User(email=email, password_hash=hash_password(password), display_name="Testaaja")
        s.add(u)
        s.flush()
        s.add(Membership(user_id=u.id, organization_id=org_id, role=role))
        s.commit()
        return email, password, org_id
    finally:
        s.close()


def login(client, email: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture()
def owner(client):
    email, pw, org = make_user("owner")
    return {"headers": login(client, email, pw), "org_id": org, "email": email}


@pytest.fixture()
def project(client, owner):
    r = client.post("/api/projects", json={"name": "Testi §17", "template": "test_building"}, headers=owner["headers"])
    assert r.status_code == 201, r.text
    return r.json()

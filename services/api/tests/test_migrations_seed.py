"""Migraatiot tyhjään kantaan ja takaisin; siemen on idempotentti eikä aja tuotannossa."""
import uuid
import os

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect

from conftest import alembic_cfg, reset_db

MIG_DB = os.environ.get("TEST_MIGRATION_DATABASE_URL", "postgresql+psycopg://postgres@localhost:55432/lappilog_mig")
EXPECTED = {"organizations", "users", "memberships", "customers", "projects", "project_versions", "tool_events",
            "ai_conversations", "audit_logs", "documents", "price_lists", "quotations", "purchase_orders"}


def test_upgrade_downgrade_empty_db():
    reset_db(MIG_DB)
    cfg = alembic_cfg(MIG_DB)
    command.upgrade(cfg, "head")
    eng = create_engine(MIG_DB)
    assert EXPECTED <= set(inspect(eng).get_table_names())
    command.downgrade(cfg, "base")
    assert set(inspect(eng).get_table_names()) == {"alembic_version"}
    command.upgrade(cfg, "head")
    assert EXPECTED <= set(inspect(eng).get_table_names())
    eng.dispose()


def test_models_match_migrations():
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.db.models import Base
    eng = create_engine(MIG_DB)
    with eng.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c), Base.metadata)
    eng.dispose()
    assert diff == []


def test_seed_idempotent_and_login(client):
    from app.seed import DEMO_EMAIL, DEMO_PASSWORD, seed
    a = seed()
    b = seed()
    assert b["created"] == [] and a["organization_id"] == b["organization_id"]
    r = client.post("/api/auth/login", json={"email": DEMO_EMAIL, "password": DEMO_PASSWORD})
    assert r.status_code == 200
    projects = client.get("/api/projects", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert [p["name"] for p in projects].count("Testirakennus §17") == 1


def test_seed_refuses_production(monkeypatch):
    import app.seed as s
    from app.config import Settings
    monkeypatch.setattr(s, "get_settings", lambda: Settings(APP_ENV="production", DATABASE_URL="postgresql://x/y",
                                                            JWT_SECRET="x" * 40))
    with pytest.raises(SystemExit):
        s.seed()


def test_production_settings_require_secrets(monkeypatch):
    from app.config import Settings
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError):
        Settings(APP_ENV="production", DATABASE_URL="postgresql://x/y", JWT_SECRET="")
    with pytest.raises(ValueError):
        Settings(APP_ENV="production", DATABASE_URL="postgresql://x/y", JWT_SECRET="short")
    with pytest.raises(ValueError):
        Settings(APP_ENV="staging", JWT_SECRET="x" * 40)
    ok = Settings(APP_ENV="production", DATABASE_URL="postgresql://x/y", JWT_SECRET="x" * 40)
    assert ok.cors_origins == []


def test_bootstrap_owner_idempotent_and_login(client, monkeypatch):
    from app import bootstrap as b
    email, pw = "Omistaja@Lappilog.local", "Bootstrap-Salasana-123"
    first = b.bootstrap(email, pw)
    second = b.bootstrap(email, "toinen-salasana-ei-vaihdu")
    assert "user" in first["created"] and second["created"] == []
    r = client.post("/api/auth/login", json={"email": email.lower(), "password": pw})
    assert r.status_code == 200
    projects = client.get("/api/projects", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert [p["name"] for p in projects].count("Testirakennus §17") == 1


def test_bootstrap_skips_without_env_and_rejects_short(monkeypatch, capsys):
    from app import bootstrap as b
    monkeypatch.delenv("BOOTSTRAP_OWNER_EMAIL", raising=False)
    monkeypatch.delenv("BOOTSTRAP_OWNER_PASSWORD", raising=False)
    b.main()
    assert "ohitettu" in capsys.readouterr().out
    monkeypatch.setenv("BOOTSTRAP_OWNER_EMAIL", "a@b.local")
    monkeypatch.setenv("BOOTSTRAP_OWNER_PASSWORD", "lyhyt")
    monkeypatch.delenv("BOOTSTRAP_ENABLED", raising=False)
    b.main()                                         # SEC-026: ilman BOOTSTRAP_ENABLED=true ei tehdä mitään
    assert "BOOTSTRAP_ENABLED" in capsys.readouterr().out
    monkeypatch.setenv("BOOTSTRAP_ENABLED", "true")
    with pytest.raises(SystemExit):
        b.main()


def test_bootstrap_password_rotation_only_when_requested(client):
    from app import bootstrap as b
    email = f"rot-{uuid.uuid4().hex[:6]}@example.test"
    b.bootstrap(email, "vanha-salasana-12")
    b.bootstrap(email, "uusi-salasana-123")                          # ei kiertoa: vanha pätee yhä
    assert client.post("/api/auth/login", json={"email": email, "password": "vanha-salasana-12"}).status_code == 200
    out = b.bootstrap(email, "uusi-salasana-123", rotate=True)
    assert "password_rotated" in out["created"]
    assert client.post("/api/auth/login", json={"email": email, "password": "vanha-salasana-12"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": email, "password": "uusi-salasana-123"}).status_code == 200

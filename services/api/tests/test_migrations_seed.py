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


def test_0005_backfills_customer_org_and_downgrades():
    """BUG-023: migraatio 0005 täyttää customer_org_id olemassa oleville riveille ja downgrade toimii."""
    from sqlalchemy import text
    reset_db(MIG_DB)
    cfg = alembic_cfg(MIG_DB)
    command.upgrade(cfg, "0004")
    eng = create_engine(MIG_DB)
    ids = {k: str(uuid.uuid4()) for k in ("m", "a", "b", "u", "p", "q", "o", "c1", "c2", "c3")}
    with eng.begin() as c:
        c.execute(text("insert into organizations (id, name, kind) values (:m,'M','manufacturer'), (:a,'A','customer'), (:b,'B','customer')"), ids)
        c.execute(text("insert into users (id, email, password_hash) values (:u, :e, 'x')"), {**ids, "e": f"{ids['u']}@x.test"})
        c.execute(text("insert into projects (id, organization_id, name, current_version) values (:p,:m,'P',1)"), ids)
        c.execute(text("insert into project_shares (project_id, owner_org_id, customer_org_id, id) values (:p,:m,:a,gen_random_uuid())"), ids)
        c.execute(text("insert into quotations (id, organization_id, project_id, version, number, status, data, total_excl_vat_eur,"
                       " total_incl_vat_eur, contains_example_prices) values (:q,:m,:p,1,'TAR-1','sent','{}',1,1,false)"), ids)
        c.execute(text("insert into orders (id, organization_id, number, project_id, quotation_id, version, spec_hash, net_cents,"
                       " vat_cents, gross_cents, contains_example_prices, notes) values (:o,:m,'TLK-1',:p,:q,1,'h',1,0,1,false,'huom')"), ids)
        c.execute(text("insert into project_comments (id, project_id, organization_id, author_org_id, author_kind, body) values"
                       " (:c1,:p,:m,:b,'customer','k'), (:c2,:p,:m,:m,'staff','s')"), ids)
    command.upgrade(cfg, "0005")
    with eng.connect() as c:
        assert str(c.scalar(text("select customer_org_id from quotations where id=:q"), ids)) == ids["a"]
        row = c.execute(text("select customer_org_id, customer_notes, internal_notes from orders where id=:o"), ids).one()
        assert str(row[0]) == ids["a"] and row[1] == "huom" and row[2] is None
        got = {str(r[0]): str(r[1]) for r in c.execute(text("select id, customer_org_id from project_comments"))}
        assert got[ids["c1"]] == ids["b"] and got[ids["c2"]] == ids["a"]      # ainoa aktiivinen jako → henkilökunnan kommentti
        assert c.scalar(text("select email_verified from users where id=:u"), ids) is True
    command.downgrade(cfg, "0004")
    with eng.connect() as c:
        assert c.scalar(text("select notes from orders where id=:o"), ids) == "huom"
    command.upgrade(cfg, "head")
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


def test_0006_phase4_tables_roles_and_downgrade():
    """Vaihe 4: uudet taulut + rooli production; downgrade poistaa production-jäsenyydet ja -kutsut ja palauttaa vanhat rajoitteet."""
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError
    reset_db(MIG_DB)
    cfg = alembic_cfg(MIG_DB)
    command.upgrade(cfg, "head")
    eng = create_engine(MIG_DB)
    phase4 = {"machine_profiles", "design_approvals", "production_validations", "production_jobs", "production_steps",
              "production_labels", "production_scans", "production_events", "inventory_items", "inventory_movements",
              "inventory_reservations", "quality_inspections", "quality_deviations", "production_loads", "claims",
              "claim_events"}
    assert phase4 <= set(inspect(eng).get_table_names())
    ids = {k: str(uuid.uuid4()) for k in ("m", "u1", "u2", "i")}
    with eng.begin() as c:
        c.execute(text("insert into organizations (id, name, kind) values (:m,'M','manufacturer')"), ids)
        c.execute(text("insert into users (id, email, password_hash) values (:u1,'a@x.test','x'), (:u2,'b@x.test','x')"), ids)
        c.execute(text("insert into memberships (user_id, organization_id, role, id) values (:u1,:m,'production',gen_random_uuid()),"
                       " (:u2,:m,'owner',gen_random_uuid())"), ids)
        c.execute(text("insert into portal_invitations (id, organization_id, purpose, kind, email, token_hash, expires_at) values"
                       " (:i,:m,'production','individual','p@x.test','h1', now() + interval '1 day')"), ids)
        # varasto: CHECK-rajoitteet (saldo ei negatiivinen, varattu <= saldo)
        c.execute(text("insert into inventory_items (id, organization_id, kind, raw_material_id, length_mm, quantity_on_hand, source)"
                       " values (gen_random_uuid(), :m, 'raw', 'r', 1000, 2, 'purchase')"), ids)
    for bad in ("quantity_on_hand = -1", "quantity_reserved = 3"):
        with pytest.raises(IntegrityError):
            with eng.begin() as c:
                c.execute(text(f"update inventory_items set {bad}"))
    command.downgrade(cfg, "0005")
    names = set(inspect(eng).get_table_names())
    assert not (phase4 & names)
    with eng.connect() as c:
        assert c.scalar(text("select count(*) from memberships where role = 'production'")) == 0
        assert c.scalar(text("select count(*) from memberships where role = 'owner'")) == 1
        assert c.scalar(text("select count(*) from portal_invitations where purpose = 'production'")) == 0
    with pytest.raises(IntegrityError):
        with eng.begin() as c:
            c.execute(text("insert into memberships (user_id, organization_id, role, id) values (:u1,:m,'production',gen_random_uuid())"), ids)
    command.upgrade(cfg, "head")
    assert phase4 <= set(inspect(eng).get_table_names())
    eng.dispose()


def test_0007_merges_duplicate_lots_adds_unique_index_and_triggers_and_downgrades():
    """BUG-037/SEC-041: 0007 yhdistää kaksoiserät (saldot, tapahtumat, varaukset), lisää uniikin indeksin ja append-only-triggerit."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    reset_db(MIG_DB)
    cfg = alembic_cfg(MIG_DB)
    command.upgrade(cfg, "0006")
    eng = create_engine(MIG_DB)
    i1, i2, org = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        c.execute(text("insert into organizations (id, name, kind) values (:o,'M','manufacturer')"), {"o": org})
        for i, q in ((i1, 2), (i2, 3)):
            c.execute(text("insert into inventory_items (id, organization_id, kind, raw_material_id, length_mm, quantity_on_hand, source)"
                           " values (:i,:o,'raw','vaara-raw-210x288',6000,:q,'purchase')"), {"i": i, "o": org, "q": q})
            c.execute(text("insert into inventory_movements (id, organization_id, item_id, kind, quantity, on_hand_after, reserved_after)"
                           " values (gen_random_uuid(),:o,:i,'receipt',:q,:q,0)"), {"i": i, "o": org, "q": q})
    command.upgrade(cfg, "0007")
    with eng.connect() as c:
        rows = c.execute(text("select quantity_on_hand from inventory_items")).all()
        assert [r[0] for r in rows] == [5]
        assert c.scalar(text("select count(distinct item_id) from inventory_movements")) == 1
        with pytest.raises(DBAPIError):
            c.execute(text("delete from inventory_movements"))
        c.rollback()
        with pytest.raises(DBAPIError):
            c.execute(text("insert into inventory_items (id, organization_id, kind, raw_material_id, length_mm, source)"
                           " values (gen_random_uuid(),:o,'raw','vaara-raw-210x288',6000,'purchase')"), {"o": org})
        c.rollback()
    command.downgrade(cfg, "0006")
    with eng.begin() as c:
        c.execute(text("delete from inventory_movements"))      # triggeri poistettu
    command.upgrade(cfg, "head")
    eng.dispose()


def test_bootstrap_refreshes_general_price_list_only_when_file_changes(client, db, monkeypatch):
    from sqlalchemy import func, select

    from app import bootstrap as b
    from app.db.models import PriceList
    from app.services import engine as eng
    count = lambda: db.scalar(select(func.count()).select_from(PriceList).where(PriceList.organization_id.is_(None)))
    email = f"hinta{uuid.uuid4().hex[:8]}@example.test"
    b.bootstrap(email, "pitka-salasana-123")
    db.rollback()
    n = count()
    assert "price_list" not in b.bootstrap(email, "pitka-salasana-123")["created"]
    old = eng.file_pricing("vaara")
    changed = {**old, "pricing_version": "testi-uusi"}
    with monkeypatch.context() as m:
        m.setattr(eng, "file_pricing", lambda _m: changed)
        assert "price_list" in b.bootstrap(email, "pitka-salasana-123")["created"]
    db.rollback()
    assert count() == n + 1 and eng.pricing(db, None, "vaara")["pricing_version"] == "testi-uusi"
    b.bootstrap(email, "pitka-salasana-123")            # palauttaa tiedoston hinnaston uusimmaksi
    db.rollback()
    assert eng.pricing(db, None, "vaara")["pricing_version"] == old["pricing_version"]

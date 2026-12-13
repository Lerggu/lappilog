"""Staging-demokirjautuminen ilman salasanaa (omistajan päätös 2026-12-13): vain kun DEMO_AUTOLOGIN, ei tuotannossa."""
import pytest

from app.config import Settings, get_settings
from tests.conftest import make_user


@pytest.fixture()
def owner_email():
    return make_user("owner")[0]


def test_demo_disabled_by_default(client):
    assert client.get("/api/auth/demo").json() == {"enabled": False}
    r = client.post("/api/auth/demo-login")
    assert r.status_code == 404


def test_demo_login_works_when_enabled(client, monkeypatch, owner_email):
    st = get_settings()
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN", True)
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN_EMAIL", owner_email)
    assert client.get("/api/auth/demo").json() == {"enabled": True}
    r = client.post("/api/auth/demo-login")
    assert r.status_code == 200, r.text
    tok = r.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200


def test_demo_login_unknown_user_404(client, monkeypatch):
    st = get_settings()
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN", True)
    monkeypatch.setattr(st, "DEMO_AUTOLOGIN_EMAIL", "ei-ole@lappilog.local")
    assert client.post("/api/auth/demo-login").status_code == 404


def test_demo_forbidden_in_production():
    with pytest.raises(Exception):
        Settings(APP_ENV="production", DATABASE_URL="postgresql+psycopg://x@y/z", JWT_SECRET="x" * 40,
                 DEMO_AUTOLOGIN=True, DEMO_AUTOLOGIN_EMAIL="a@b.fi")

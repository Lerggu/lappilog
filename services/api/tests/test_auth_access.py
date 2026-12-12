"""Kirjautuminen, organisaatioerottelu (404) ja roolit (katselija 403)."""
from conftest import login, make_user


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json()["db"] == "ok"


def test_login_and_me(client):
    email, pw, org = make_user("designer")
    h = login(client, email, pw)
    me = client.get("/api/auth/me", headers=h).json()
    assert me["user"]["email"] == email and me["role"] == "designer" and me["organization"]["id"] == str(org)


def test_login_failures(client):
    email, pw, _ = make_user()
    for body in ({"email": email, "password": "väärä"}, {"email": "ei@ole.test", "password": "x"}):
        r = client.post("/api/auth/login", json=body)
        assert r.status_code == 401
        assert r.json()["detail"]["code"] == "UNAUTHORIZED"
        assert "salasana" in r.json()["detail"]["message"]
    r = client.post("/api/auth/login", json={"email": email})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "VALIDATION_ERROR"


def test_requires_token(client, project):
    assert client.get("/api/projects").status_code == 401
    r = client.get(f"/api/projects/{project['id']}", headers={"Authorization": "Bearer roskaa"})
    assert r.status_code == 401 and r.json()["detail"]["code"] == "UNAUTHORIZED"


def test_org_isolation_returns_404(client, owner, project):
    email, pw, _ = make_user("owner")             # toinen organisaatio
    other = login(client, email, pw)
    pid = project["id"]
    assert all(p["id"] != pid for p in client.get("/api/projects", headers=other).json())
    for method, path, body in (("GET", f"/api/projects/{pid}", None), ("GET", f"/api/projects/{pid}/model", None),
                               ("GET", f"/api/projects/{pid}/versions", None),
                               ("GET", f"/api/projects/{pid}/export/logs.csv", None),
                               ("POST", f"/api/projects/{pid}/tools/set_roof_pitch", {"pitch_deg": 20}),
                               ("POST", f"/api/projects/{pid}/undo", None),
                               ("POST", f"/api/projects/{pid}/chat", {"message": "hei"}),
                               ("DELETE", f"/api/projects/{pid}", None)):
        r = client.request(method, path, json=body, headers=other)
        assert r.status_code == 404, (path, r.status_code, r.text)
        assert r.json()["detail"]["code"] == "NOT_FOUND"
    assert client.get("/api/projects/not-a-uuid", headers=other).status_code == 404
    # alkuperäinen omistaja näkee edelleen, eikä mikään muuttunut
    d = client.get(f"/api/projects/{pid}", headers=owner["headers"]).json()
    assert d["version"] == 1


def test_viewer_cannot_mutate(client, owner, project):
    email, pw, _ = make_user("viewer", org_id=owner["org_id"])
    v = login(client, email, pw)
    pid = project["id"]
    assert client.get(f"/api/projects/{pid}", headers=v).status_code == 200
    assert client.get(f"/api/projects/{pid}/model", headers=v).status_code == 200
    assert client.get(f"/api/projects/{pid}/export/logs.csv", headers=v).status_code == 200
    for method, path, body in (("POST", f"/api/projects/{pid}/tools/set_roof_pitch", {"pitch_deg": 20}),
                               ("POST", f"/api/projects/{pid}/tools/validate_design", {}),
                               ("POST", f"/api/projects/{pid}/undo", None),
                               ("POST", f"/api/projects/{pid}/redo", None),
                               ("POST", f"/api/projects/{pid}/chat", {"message": "hei"}),
                               ("POST", "/api/projects", {"name": "x"}),
                               ("PATCH", f"/api/projects/{pid}", {"name": "x"}),
                               ("DELETE", f"/api/projects/{pid}", None),
                               ("POST", "/api/customers", {"name": "x"})):
        r = client.request(method, path, json=body, headers=v)
        assert r.status_code == 403, (path, r.status_code, r.text)
        assert r.json()["detail"]["code"] == "FORBIDDEN"


def test_designer_cannot_delete_but_owner_can(client, owner):
    email, pw, _ = make_user("designer", org_id=owner["org_id"])
    d = login(client, email, pw)
    pid = client.post("/api/projects", json={"name": "Poistettava", "template": "empty"}, headers=d).json()["id"]
    assert client.delete(f"/api/projects/{pid}", headers=d).status_code == 403
    assert client.delete(f"/api/projects/{pid}", headers=owner["headers"]).status_code == 204
    assert client.get(f"/api/projects/{pid}", headers=owner["headers"]).status_code == 404

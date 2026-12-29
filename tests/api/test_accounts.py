"""Sign-in, roles, user accounts and the first administrator (spec 11.1, 11.2, 13, 18.1)."""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from api.create_admin import create_first_admin
from api.main import app
from tests.conftest import PASSWORD

NEW = "another long password"


def login(username, password=PASSWORD):
    c = TestClient(app)
    return c, c.post("/api/auth/login", json={"username": username, "password": password}).status_code


def test_there_is_no_default_account(client, conn):
    assert conn.execute("select count(*) as n from admin_user").fetchone()["n"] == 0


def test_first_admin_can_sign_in_and_is_created_once(client, conn):
    create_first_admin("Principal", PASSWORD)
    c, status = login("principal")
    assert status == 200 and c.get("/api/auth/me").json() == {"username": "principal", "role": "admin"}
    with pytest.raises(ValueError, match="already exists"):
        create_first_admin("second", PASSWORD)
    with pytest.raises(ValueError, match="at least 12"):
        create_first_admin("second", "short")


def test_wrong_password_and_unknown_user_look_the_same(sign_in, client):
    sign_in("viewer")
    a = client.post("/api/auth/login", json={"username": "viewer", "password": "wrong"})
    b = client.post("/api/auth/login", json={"username": "nobody", "password": "wrong"})
    assert (a.status_code, a.json()) == (b.status_code, b.json()) == (401, {"detail": "Wrong username or password"})


def test_repeated_failures_are_locked_out_then_released(sign_in, conn):
    sign_in("viewer")
    assert [login("viewer", "wrong")[1] for _ in range(6)] == [401] * 5 + [429]
    assert login("viewer")[1] == 429
    conn.execute("update audit_log set at = at - interval '16 minutes'")
    assert login("viewer")[1] == 200


def test_cookie_is_protected_and_password_is_hashed(sign_in, client, conn):
    sign_in("viewer")
    r = client.post("/api/auth/login", json={"username": "viewer", "password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    token = client.cookies["fpf_session"]
    assert PASSWORD not in str(conn.execute("select password_hash from admin_user").fetchall())
    assert token not in str(conn.execute("select token_hash from user_session").fetchall())


def test_cookie_needs_https_unless_switched_off(sign_in, client, monkeypatch):
    sign_in("viewer")
    monkeypatch.delenv("COOKIE_SECURE")
    r = client.post("/api/auth/login", json={"username": "viewer", "password": PASSWORD})
    assert "secure" in r.headers["set-cookie"].lower()


def test_logout_and_expiry_end_the_session(sign_in, conn):
    v = sign_in("viewer")
    token = v.cookies["fpf_session"]
    assert v.post("/api/auth/logout").status_code == 204
    assert v.get("/api/auth/me", headers={"cookie": f"fpf_session={token}"}).status_code == 401
    a = sign_in("approver")
    conn.execute("update user_session set expires_at = now()")
    assert a.get("/api/auth/me").status_code == 401


def test_changing_my_password_signs_out_my_other_sessions(sign_in):
    here = sign_in("viewer")
    there, _ = login("viewer")
    assert here.post("/api/auth/password", json={"current_password": "wrong", "new_password": NEW}).status_code == 400
    assert here.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": NEW}).status_code == 204
    assert here.get("/api/auth/me").status_code == 200 and there.get("/api/auth/me").status_code == 401
    assert login("viewer")[1] == 401 and login("viewer", NEW)[1] == 200


# Every route in this phase, with the lowest role allowed to use it.
ROUTES = [
    ("GET", "/auth/me", 1), ("GET", "/people", 1), ("GET", "/people/1", 1), ("GET", "/schedule", 1),
    ("POST", "/auth/password", 1),
    ("GET", "/permissions", 2), ("POST", "/permissions", 2), ("POST", "/permissions/1/decision", 2),
    ("GET", "/backups", 3), ("GET", "/users", 3), ("POST", "/users", 3), ("PATCH", "/users/1", 3), ("POST", "/users/1/password", 3),
    ("POST", "/people", 3), ("PATCH", "/people/1", 3), ("PUT", "/schedule", 3),
    ("POST", "/people/1/faces", 3), ("DELETE", "/people/1/faces", 3), ("POST", "/enrol/check", 3),
    ("GET", "/settings", 1), ("PUT", "/settings/movement", 3),
    ("GET", "/events", 1), ("GET", "/events/1", 1), ("GET", "/unrecognised", 1), ("GET", "/camera-record", 2), ("GET", "/events/1/snapshot", 1), ("POST", "/events/1/review", 2),
    ("GET", "/movement-sessions", 1), ("GET", "/people/1/timeline", 1),
    ("GET", "/alerts", 2), ("POST", "/alerts/1/resolve", 2),
    ("GET", "/events/1/face", 1), ("GET", "/sightings", 1), ("GET", "/stats/today", 1), ("GET", "/stats/yesterday", 1),
    ("GET", "/cameras", 1), ("GET", "/camera/health", 1), ("GET", "/live/1.mjpg", 1),
    ("POST", "/cameras/1/test", 3), ("POST", "/camera/snapshot", 3),
]


def test_every_route_checks_the_role(client, sign_in):
    clients = {0: client, 1: sign_in("viewer"), 2: sign_in("approver"), 3: sign_in("admin")}
    for method, path, needed in ROUTES:
        for level, c in clients.items():
            status = c.request(method, "/api" + path, json={}).status_code
            if level == 0:
                assert status == 401, (method, path)
            elif level < needed:
                assert status == 403, (method, path, level)
            else:
                assert status not in (401, 403), (method, path, level)


def test_the_route_list_above_is_complete():
    paths = app.openapi()["paths"]
    found = {(m.upper(), p) for p, methods in paths.items() for m in methods}
    listed = {(m, "/api" + p.replace("/users/1", "/users/{user_id}").replace("/people/1", "/people/{person_id}")
               .replace("/permissions/1", "/permissions/{permission_id}").replace("/events/1", "/events/{event_id}")
               .replace("/alerts/1", "/alerts/{alert_id}")
               .replace("/cameras/1", "/cameras/{camera_id}").replace("/live/1", "/live/{camera_id}")) for m, p, _ in ROUTES}
    assert found - listed == {("POST", "/api/auth/login"), ("POST", "/api/auth/logout"), ("GET", "/api/health"), ("GET", "/internal/config"),
                              ("POST", "/internal/crossings"), ("POST", "/internal/heartbeat"),
                              ("POST", "/internal/identify")}


def test_accounts_are_created_changed_and_deactivated(admin, conn):
    made = admin.post("/api/users", json={"username": "Meera", "password": PASSWORD, "role": "viewer"})
    assert made.status_code == 201 and "password" not in made.text
    assert admin.post("/api/users", json={"username": "meera", "password": PASSWORD, "role": "viewer"}).status_code == 409
    url = f"/api/users/{made.json()['id']}"
    meera, _ = login("meera")
    assert meera.get("/api/permissions").status_code == 403
    admin.patch(url, json={"role": "approver"})
    assert meera.get("/api/permissions").status_code == 200      # the new role applies at once
    admin.patch(url, json={"active": False})
    assert meera.get("/api/auth/me").status_code == 401          # signed out at once
    assert login("meera")[1] == 401
    admin.patch(url, json={"active": True})
    assert meera.get("/api/auth/me").status_code == 401          # the old session stays dead
    assert admin.post(url + "/password", json={"password": NEW}).status_code == 204
    assert login("meera", NEW)[1] == 200
    actions = [r["action"] for r in conn.execute("select action from audit_log where admin_user_id = 1 order by id")]
    assert actions == ["login", "user_created", "user_changed", "user_changed", "user_changed", "password_reset"]


def test_the_last_administrator_is_protected(admin, sign_in):
    for change in ({"active": False}, {"role": "viewer"}):
        assert admin.patch("/api/users/1", json=change).status_code == 409
    sign_in("admin", "second")
    assert admin.patch("/api/users/1", json={"role": "viewer"}).status_code == 200


def test_two_administrators_cannot_remove_each_other_at_once(sign_in, conn):
    for _ in range(5):
        conn.execute("truncate admin_user cascade")
        a, b = sign_in("admin", "a"), sign_in("admin", "b")
        ids = {u["username"]: u["id"] for u in a.get("/api/users").json()}
        with ThreadPoolExecutor(2) as pool:
            jobs = [pool.submit(a.patch, f"/api/users/{ids['b']}", json={"active": False}),
                    pool.submit(b.patch, f"/api/users/{ids['a']}", json={"active": False})]
            [j.result() for j in jobs]
        assert conn.execute("select count(*) as n from admin_user where active").fetchone()["n"] == 1


def test_a_rejected_password_is_not_repeated_in_the_reply(admin):
    r = admin.post("/api/users", json={"username": "x1", "password": "tooshort", "role": "viewer"})
    assert r.status_code == 422 and "tooshort" not in r.text

import pytest

LINE = {"x1": 0.1, "y1": 0.6, "x2": 0.9, "y2": 0.62, "inward": -1}
SECRET = "s" * 32


def test_the_gate_line_is_stored_shown_and_audited(admin, conn):
    assert admin.get("/api/settings").json()["movement"]["door_line"] is None
    assert admin.put("/api/settings/movement", json={"mode": "door_line", "door_line": LINE}).json()["door_line"] == LINE
    admin.put("/api/settings/movement", json={"door_line": LINE})                    # no change, no second record
    assert admin.get("/api/settings").json()["movement"]["door_line"] == LINE
    assert admin.put("/api/settings/movement", json={"door_line": None}).json()["door_line"] is None
    rows = conn.execute("select actor, detail from audit_log where action = 'gate_line_changed' order by id").fetchall()
    assert [r["detail"] for r in rows] == [{"before": None, "after": LINE}, {"before": LINE, "after": None}]
    assert rows[0]["actor"] == "admin"


@pytest.mark.parametrize("wrong", [
    {"door_line": LINE | {"x1": 1.2}}, {"door_line": LINE | {"inward": 0}}, {"door_line": LINE | {"x2": 0.1, "y2": 0.6}},
    {"door_line": {"x1": 0.1}}, {"door_line": LINE, "mode": "frame_edge"}, {"door_line": LINE, "clear_frames": 1}, {}])
def test_a_wrong_line_is_refused(admin, conn, wrong):
    assert admin.put("/api/settings/movement", json=wrong).status_code == 422
    assert conn.execute("select count(*) as n from setting").fetchone()["n"] == 0


def test_the_worker_gets_its_settings_only_with_the_secret(client, admin, monkeypatch):
    monkeypatch.setenv("WORKER_SECRET", SECRET)
    assert client.get("/internal/config").status_code == 401
    assert client.get("/internal/config", headers={"X-Worker-Secret": "wrong"}).status_code == 401
    assert admin.get("/internal/config").status_code == 401                          # a dashboard sign-in is not enough

    def ask():
        return client.get("/internal/config", headers={"X-Worker-Secret": SECRET}).json()
    first = ask()
    assert ask() == first and first["settings"]["movement"]["door_line"] is None and "auth" not in first["settings"]
    admin.put("/api/settings/movement", json={"door_line": LINE})
    assert ask()["version"] != first["version"] and ask()["settings"]["movement"]["door_line"] == LINE
    monkeypatch.setenv("WORKER_SECRET", "")
    assert client.get("/internal/config", headers={"X-Worker-Secret": ""}).status_code == 401

"""What the dashboard reads: figures, recognition list, camera state and the live view (spec 11.7, 11.8, 12.2)."""
import asyncio
import json
import socket
import threading
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Header, HTTPException, Response, WebSocket
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from api import sessions, worker
from api.main import app
from tests.api.test_faces import ASHA, MODEL, RAVI, direction, near
from tests.api.test_movement import SECRET, gate  # noqa: F401

WORKER = {"X-Worker-Secret": SECRET}
STRANGER = direction()



@pytest.fixture
def noon(monkeypatch):
    """Makes "now" 12:00 in the college, so that the tests also work around midnight."""
    fixed = datetime.combine(sessions.local(datetime.now(timezone.utc)).date(), datetime.min.time(), sessions.zone()) + timedelta(hours=12)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed.astimezone(tz)
    for module in ("api.routes.stats", "api.routes.events", "api.routes.internal"):
        monkeypatch.setattr(module + ".datetime", Clock)
    return fixed


def test_figures_count_people_by_their_last_state(gate, sign_in, noon):  # noqa: F811
    today = noon.date()
    gate("9:05", "IN", day=today), gate("9:10", "IN", RAVI, day=today), gate("11:00", "OUT", RAVI, day=today)
    gate("11:10", "IN", STRANGER, day=today), gate("11:20", "IN", None, day=today)
    gate("9:05", "IN", day=today - timedelta(days=1)), gate("13:00", "OUT", day=today - timedelta(days=1))
    viewer = sign_in("viewer")
    now = viewer.get("/api/stats/today").json()
    assert {k: now[k] for k in ("registered", "inside", "on_break", "outside", "entries", "exits", "people_seen", "unidentified", "unrecognised")} == {
        "registered": 2, "inside": 1, "on_break": 0, "outside": 1, "entries": 2, "exits": 1, "people_seen": 2, "unidentified": 1, "unrecognised": 1}
    assert now["to_review"] >= 1 and now["uptime_pct"] is None and now["day"] == today.isoformat()
    before = viewer.get("/api/stats/yesterday").json()       # only up to the present time of day
    assert (before["entries"], before["exits"], before["people_seen"]) == (1, 0, 1)


def test_unrecognised_faces_have_their_own_list_and_count_for_nobody(gate, sign_in, noon):  # noqa: F811
    today = noon.date()
    gate("9:00", "IN", day=today), gate("9:30", "IN", STRANGER, day=today), gate("9:40", "IN", None, day=today)
    unsure = gate("9:50", "OUT", near(ASHA, 0.36), day=today)
    for path in ("events", "sightings"):
        rows = gate.admin.get(f"/api/{path}?day=today").json()
        assert [r["identity_result"] for r in rows] == ["low_confidence", "no_usable_face", "matched"], path
    ask = lambda who, day="today": who.get(f"/api/unrecognised?day={day}").json()  # noqa: E731
    (face,) = ask(gate.admin)
    assert (face["direction"], face["person_id"], face["identity_result"], face["verification_status"]) == ("IN", None, "not_registered", "auto")
    assert gate.admin.get(face["face"]).status_code == 200 and ask(gate.admin, today - timedelta(days=1)) == []
    # Viewers see that somebody passed, not the face.
    viewer = sign_in("viewer")
    assert ask(viewer)[0]["face"] is None and viewer.get(face["face"]).status_code == 403
    one = gate.admin.get(f"/api/events/{face['event_id']}").json()
    assert one["snapshot"] is None and one["face"] == face["face"] and "crop_path" not in one
    assert gate.admin.get("/api/events/999").status_code == 404

    # An uncertain face joins the list once a person has said that it is nobody registered.
    gate.admin.post(f"/api/events/{unsure}/review", json={"decision": "confirm"})
    assert [f["event_id"] for f in ask(gate.admin)] == [unsure, face["event_id"]]
    now = gate.admin.get("/api/stats/today").json()
    assert (now["unrecognised"], now["unidentified"], now["entries"], now["exits"], now["inside"]) == (2, 1, 1, 0, 1)
    # A face that turns out to be a colleague leaves it and counts.
    gate.admin.post(f"/api/events/{face['event_id']}/review", json={"decision": "correct", "person_id": 2})
    assert [f["event_id"] for f in ask(gate.admin)] == [unsure]
    assert gate.admin.get("/api/stats/today").json()["inside"] == 2


def test_face_pictures_follow_the_same_rule_as_snapshots(gate, sign_in, noon):  # noqa: F811
    today = noon.date()
    gate("9:00", "IN", day=today), gate("9:30", "IN", near(ASHA, 0.36), day=today)
    viewer, approver = sign_in("viewer"), sign_in("approver")
    unsure, known = viewer.get("/api/sightings?day=today").json()
    assert known["person_name"] == "Asha Rao" and known["score"] > 0.9
    picture = viewer.get(known["face"])
    assert picture.status_code == 200 and picture.headers["cache-control"] == "no-store"
    # Nobody is named for the other one: approvers only.
    address = f"/api/events/{unsure['event_id']}/face"
    assert unsure["face"] is None and viewer.get(address).status_code == 403
    assert approver.get("/api/sightings?day=today").json()[0]["face"] == address and approver.get(address).status_code == 200


def beat(client, stream="online", **more):
    reply = client.post("/internal/heartbeat", json={"camera_id": 1, "stream": stream} | more, headers=WORKER)
    assert reply.status_code == 200, reply.text


def test_camera_state_without_its_address(client, sign_in, conn, monkeypatch):
    monkeypatch.setenv("WORKER_SECRET", SECRET)
    admin, viewer = sign_in("admin"), sign_in("viewer")
    camera = lambda c=admin: c.get("/api/cameras").json()[0]  # noqa: E731
    assert camera()["status"] == "worker_silent"
    beat(client, "not_used")
    assert camera()["status"] == "switched_off"
    beat(client, "offline", detail="No answer from 192.0.2.7.")
    assert camera()["status"] == "offline" and "192.0.2.7" in camera()["detail"] and "192.0.2.7" not in json.dumps(camera(viewer))
    beat(client, light="BRIGHT", frames_ok=50, width=1920, height=1080)
    conn.execute("update camera_health set minute = minute - interval '1 minute', frames_ok = 300")
    now = camera()
    assert (now["status"], now["width"], now["height"], now["analysed_fps"], now["light"]) == ("online", 1920, 1080, 5.0, "BRIGHT")
    assert now["stream"] == {"type": "mjpeg", "url": "/api/live/1.mjpg"} and now["brand"] == "CP Plus"
    conn.execute("update camera set last_heartbeat_at = now() - interval '5 minutes'")
    assert camera()["status"] == "worker_silent"


def test_health_shows_minutes_without_a_report(client, sign_in, conn):
    conn.execute("insert into camera_health (camera_id, minute, status, light, frames_ok) values"
                 " (1, date_trunc('minute', now()) - interval '2 minutes', 'ok', 'DIM', 290)")
    rows = sign_in("viewer").get("/api/camera/health?minutes=4").json()
    assert [r["status"] for r in rows] in (["none", "none", "ok", "none"], ["none", "ok", "none", "none"])


def test_a_name_for_the_live_view_stores_nothing(gate, conn):  # noqa: F811
    before = conn.execute("select (select count(*) from movement_event) as a, (select count(*) from audit_log) as b").fetchone()
    ask = lambda face, headers=WORKER: gate.admin.post(  # noqa: E731
        "/internal/identify", json={"embedding": face, "model_version": MODEL}, headers=headers)
    assert ask(ASHA).json()["name"] == "Asha Rao" and ask(STRANGER).json()["name"] is None
    assert ask(ASHA).json()["person_id"] and ask(STRANGER).json()["person_id"] is None
    assert ask(ASHA, {}).status_code == 401
    assert conn.execute("select (select count(*) from movement_event) as a, (select count(*) from audit_log) as b").fetchone() == before


# --- the live view, with a stand-in for the vision worker

@pytest.fixture
def vision(monkeypatch):
    stub, state = FastAPI(), {"on": True, "open": 0}

    def check(secret):
        if secret != SECRET:
            raise HTTPException(401)

    @stub.get("/live.mjpg")
    async def live(x_worker_secret: str = Header("")):
        check(x_worker_secret)
        if not state["on"]:
            raise HTTPException(409, "The camera is switched off.")

        async def parts():
            state["open"] += 1
            try:
                while True:
                    yield b"--picture\r\nContent-Length: 3\r\n\r\nabc\r\n"
                    await asyncio.sleep(0.02)
            finally:
                state["open"] -= 1
        return StreamingResponse(parts(), media_type="multipart/x-mixed-replace; boundary=picture")

    @stub.post("/camera/snapshot")
    def snapshot(x_worker_secret: str = Header("")):
        check(x_worker_secret)
        if not state["on"]:
            raise HTTPException(409, "The camera is switched off.")
        return Response(b"\xff\xd8\xff", media_type="image/jpeg")

    @stub.post("/camera/test")
    def test(x_worker_secret: str = Header("")):
        check(x_worker_secret)
        return {"ok": False, "reason": "No answer"}

    @stub.websocket("/tracks")
    async def tracks(ws: WebSocket):
        assert ws.headers["x-worker-secret"] == SECRET
        await ws.accept()
        try:
            while True:
                await ws.send_json({"w": 1, "h": 1, "tracks": []})
                await asyncio.sleep(0.02)
        except (WebSocketDisconnect, RuntimeError):
            pass

    url, stop = serve(stub)
    monkeypatch.setenv("WORKER_SECRET", SECRET)
    monkeypatch.setenv("WORKER_URL", url)
    yield state
    stop()


def serve(what):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(what, host="127.0.0.1", port=port, log_level="error", lifespan="off", timeout_graceful_shutdown=1))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.01)

    def stop():
        server.should_exit = True
        thread.join()
    return f"http://127.0.0.1:{port}", stop


def test_the_live_picture_ends_when_its_user_is_signed_out(vision, client, sign_in, conn, monkeypatch):
    monkeypatch.setattr("api.routes.camera.CHECK_AGAIN", 0.1)
    viewer = sign_in("viewer")
    cookies = {"fpf_session": viewer.cookies["fpf_session"]}
    url, stop = serve(app)        # a real server: the test client cannot read an endless reply
    try:
        assert httpx.get(url + "/api/live/1.mjpg").status_code == 401
        assert httpx.get(url + "/api/live/9.mjpg", cookies=cookies).status_code == 404
        with httpx.stream("GET", url + "/api/live/1.mjpg", cookies=cookies) as r:
            parts = r.iter_raw()
            assert b"Content-Length: 3" in next(parts) and vision["open"] == 1
            conn.execute("update admin_user set active = false")
            assert sum(1 for _ in parts) < 100          # ends by itself
        time.sleep(0.2)
        assert vision["open"] == 0
        conn.execute("update admin_user set active = true")
        vision["on"] = False
        off = httpx.get(url + "/api/live/1.mjpg", cookies=cookies)
        assert (off.status_code, off.json()["detail"]) == (503, "The camera is switched off.")
    finally:
        stop()


def test_boxes_need_a_sign_in_and_the_dashboard_page(vision, client, sign_in, conn, monkeypatch):
    monkeypatch.setattr("api.routes.camera.CHECK_AGAIN", 0.1)
    viewer = sign_in("viewer")
    for who, origin in ((TestClient(app), "http://testserver"), (viewer, "http://localhost:9999")):
        with pytest.raises(WebSocketDisconnect), who.websocket_connect("/api/live/1/tracks", headers={"origin": origin}):
            pass
    with viewer.websocket_connect("/api/live/1/tracks", headers={"origin": "http://testserver"}) as ws:
        assert ws.receive_json() == {"w": 1, "h": 1, "tracks": []}
        conn.execute("delete from user_session")
        with pytest.raises(WebSocketDisconnect):
            for _ in range(200):
                ws.receive_json()


def test_camera_test_and_still_picture(vision, admin, conn):
    assert admin.post("/api/cameras/1/test").json() == {"ok": False, "reason": "No answer"}
    assert admin.post("/api/cameras/9/test").status_code == 404
    assert admin.post("/api/camera/snapshot").content == b"\xff\xd8\xff"
    vision["on"] = False
    assert admin.post("/api/camera/snapshot").json()["detail"] == "The camera is switched off."


def test_a_missing_worker_is_said_plainly(admin, monkeypatch):
    monkeypatch.setenv("WORKER_URL", "http://127.0.0.1:9")
    for reply in (admin.get("/api/live/1.mjpg"), admin.post("/api/camera/snapshot"), admin.post("/api/cameras/1/test")):
        assert (reply.status_code, reply.json()["detail"]) == (503, worker.NOT_RUNNING)


# --- the pages themselves

def test_the_dashboard_is_served_and_may_load_nothing_from_outside(client):
    page = client.get("/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    policy = page.headers["content-security-policy"]
    assert "default-src 'self'" in policy and "https:" not in policy and "frame-ancestors 'none'" in policy
    assert client.get("/js/api.js").status_code == 200
    assert client.get("/../api/main.py").status_code == 404 and client.get("/api/nothing").status_code == 404

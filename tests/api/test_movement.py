"""Crossings become events, sessions and alerts (spec 5.4, 6.4, 7, 8, 17.2 and 18.5). Made-up embeddings, no pictures of people."""
import base64
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from api import images, jobs, sessions, worker
from api.config import settings
from services.vision import outbox
from tests.api.test_faces import ASHA, MODEL, RAVI, add_person, direction, enrol, near, photo

SECRET = "s" * 32
JPEG = base64.b64encode(b"\xff\xd8\xff not a real picture").decode()
IST = ZoneInfo("Asia/Kolkata")
MONDAY = date(2026, 12, 21)
HOURS = {"is_working_day": True, "start": "09:00", "end": "17:00"}
WEEK = {"days": [HOURS | {"day_of_week": d, "breaks": [{"start": "13:00", "end": "14:00"}]} for d in range(6)]
        + [{"day_of_week": 6, "is_working_day": False}]}


def at(clock, day=MONDAY):
    h, m, *s = map(int, clock.split(":"))
    return datetime(day.year, day.month, day.day, h, m, *s, tzinfo=IST)


@pytest.fixture
def gate(admin, client, monkeypatch, tmp_path):
    """The backend with Asha and Ravi enrolled and a schedule. gate(...) sends one crossing."""
    monkeypatch.setattr(worker, "check_photo", json.loads)
    monkeypatch.setenv("WORKER_SECRET", SECRET)
    monkeypatch.setenv("IMAGE_DIR", str(tmp_path / "images"))
    asha, ravi = add_person(admin), add_person(admin, "FAC002", "Ravi Menon")
    enrol(admin, asha, photo(ASHA)), enrol(admin, ravi, photo(RAVI))
    admin.put("/api/schedule", json=WEEK)

    def message(clock, way, face=ASHA, day=MONDAY, **change):
        faces = [] if face is None else [{"embedding": face, "face_px": 90, "sharpness": 100, "light": "BRIGHT", "crop": JPEG}]
        return {"key": uuid.uuid4().hex, "camera_id": 1, "at": at(clock, day).isoformat(), "direction": way, "rule": "door_line",
                "track_id": 1, "light": "BRIGHT", "model_version": MODEL, "faces": faces, "snapshot": JPEG} | change

    def post(body):
        return client.post("/internal/crossings", json=body, headers={"X-Worker-Secret": SECRET})

    def send(*args, **change):
        reply = post(message(*args, **change))
        assert reply.status_code == 200, reply.text
        return reply.json().get("event_id")
    send.message, send.post, send.asha, send.ravi, send.admin = message, post, asha["id"], ravi["id"], admin
    send.folder = tmp_path / "images"
    return send


def events(gate, **query):
    return list(reversed(gate.admin.get("/api/events", params=query).json()))


def types(gate, **query):
    return [e["event_type"] for e in events(gate, **query)]


def spans(gate, person=None):
    rows = gate.admin.get("/api/movement-sessions", params={"person_id": person} if person else {}).json()
    clock = lambda t: t and datetime.fromisoformat(t).astimezone(IST).strftime("%H:%M")  # noqa: E731
    return [(clock(r["check_in_at"]), clock(r["check_out_at"]), r["status"]) for r in reversed(rows)]


def alerts(gate, status="open"):
    return [a["alert_type"] for a in reversed(gate.admin.get("/api/alerts", params={"status": status}).json())]


def pictures(gate):
    return sorted(p.name[33:] for p in gate.folder.iterdir()) if gate.folder.exists() else []


def permit(gate, start, end, person="asha", kind="permission", approve=True):
    made = gate.admin.post("/api/permissions", json={"person_id": person and getattr(gate, person), "kind": kind,
                                                     "starts_at": at(start).isoformat(), "ends_at": at(end).isoformat()}).json()["id"]
    if approve:
        gate.admin.post(f"/api/permissions/{made}/decision", json={"decision": "approved"})
    return made


# --- a normal day

def test_a_whole_day(gate):
    for clock, way in (("8:45", "IN"), ("11:30", "OUT"), ("11:50", "IN"), ("13:15", "OUT"), ("13:40", "IN"), ("17:10", "OUT")):
        gate(clock, way)
    assert types(gate) == ["CHECK_IN", "RESTRICTED_EXIT", "CHECK_IN", "BREAK_EXIT", "BREAK_RETURN", "CHECK_OUT"]
    assert spans(gate) == [("08:45", "11:30", "closed"), ("11:50", "17:10", "closed")]
    rows = events(gate)
    assert rows[2]["returns_from_event_id"] == rows[1]["id"] and rows[0]["person_name"] == "Asha Rao"
    assert len({e["session_id"] for e in rows}) == 2 and alerts(gate) == ["restricted_exit"]
    shown = gate.admin.get(f"/api/people/{gate.asha}/timeline?day=2026-12-21").json()
    assert len(shown["events"]) == 6 and len(shown["sessions"]) == 2 and "embedding" not in json.dumps(shown)


def test_two_people_do_not_affect_each_other(gate):
    gate("8:45", "IN"), gate("8:45", "IN", RAVI, track_id=2), gate("13:05", "OUT", RAVI)
    assert spans(gate, gate.asha) == [("08:45", None, "open")] and spans(gate, gate.ravi) == [("08:45", None, "on_break")]


def test_contradictions_are_flagged_and_do_not_change_the_session(gate):
    gate("8:45", "IN"), gate("10:30", "IN")
    assert spans(gate) == [("08:45", None, "open")] and alerts(gate) == ["contradiction"]
    assert events(gate)[1]["verification_status"] == "needs_review"
    gate("9:30", "OUT", RAVI)
    assert spans(gate, gate.ravi) == [] and alerts(gate)[1:] == ["restricted_exit", "contradiction"]


def test_late_return_from_a_break(gate):
    gate("8:45", "IN"), gate("13:15", "OUT"), gate("14:20", "IN")
    assert spans(gate) == [("08:45", None, "open")] and alerts(gate) == ["late_break_return"]


def test_without_a_schedule_nobody_is_accused(gate):
    gate.admin.put("/api/schedule", json={"days": []})
    gate("8:45", "IN"), gate("11:30", "OUT")
    assert types(gate) == ["CHECK_IN", None] and spans(gate) == [("08:45", "11:30", "closed")] and alerts(gate) == []


def test_special_days_and_their_breaks(gate, monkeypatch):
    gate.admin.put("/api/schedule", json=WEEK | {"special_days": [
        {"day": "2026-12-21", "is_working_day": False}, HOURS | {"day": "2026-12-22", "end": "13:30"}]})
    tuesday = MONDAY + timedelta(days=1)
    gate("8:45", "IN"), gate("11:30", "OUT")
    gate("8:45", "IN", day=tuesday), gate("13:10", "OUT", day=tuesday), gate("13:20", "IN", day=tuesday), gate("13:40", "OUT", day=tuesday)
    assert types(gate) == ["CHECK_IN", "CHECK_OUT", "CHECK_IN", "BREAK_EXIT", "BREAK_RETURN", "CHECK_OUT"]
    monkeypatch.setitem(settings()["college"], "special_day_breaks", "none")
    gate("8:45", "IN", RAVI, tuesday), gate("13:10", "OUT", RAVI, tuesday)
    assert types(gate, person_id=gate.ravi)[-1] == "RESTRICTED_EXIT"


# --- permissions

def test_permissions_at_the_time_of_the_crossing(gate):
    permit(gate, "15:00", "16:00"), permit(gate, "10:00", "10:30", None, "emergency"), permit(gate, "11:00", "12:00", approve=False)
    for clock, way in (("8:45", "IN"), ("10:00", "OUT"), ("10:40", "IN"), ("11:30", "OUT"), ("11:40", "IN"), ("15:59", "OUT"), ("16:10", "IN")):
        gate(clock, way)
    assert types(gate) == ["CHECK_IN", "AUTHORISED_EXIT", "CHECK_IN", "RESTRICTED_EXIT", "CHECK_IN", "AUTHORISED_EXIT", "CHECK_IN"]
    assert events(gate)[5]["permission_id"] and alerts(gate) == ["restricted_exit"]


def test_a_late_approval_changes_the_type_and_closes_the_alert(gate, conn):
    gate("8:45", "IN"), gate("11:30", "OUT"), gate("9:00", "IN", RAVI), gate("11:30", "OUT", RAVI)
    request = permit(gate, "11:00", "12:00", approve=False)
    before = conn.execute("select ts, direction, score, recognised_person_id from movement_event where id = 2").fetchone()
    gate.admin.post(f"/api/permissions/{request}/decision", json={"decision": "approved"})
    assert types(gate, person_id=gate.asha) == ["CHECK_IN", "AUTHORISED_EXIT"] and types(gate, person_id=gate.ravi)[1] == "RESTRICTED_EXIT"
    assert alerts(gate) == ["restricted_exit"] and alerts(gate, "resolved") == ["restricted_exit"]
    assert conn.execute("select ts, direction, score, recognised_person_id from movement_event where id = 2").fetchone() == before
    row = conn.execute("select actor, detail from audit_log where action = 'exit_authorised'").fetchall()
    assert len(row) == 1 and row[0]["actor"] == "admin" and row[0]["detail"]["before"] == "RESTRICTED_EXIT"


# --- who it was, and the pictures

def test_pictures_follow_the_result(gate, conn, sign_in):
    known, unsure = gate("8:45", "IN"), gate("9:00", "IN", near(ASHA, 0.36))
    nobody, stranger = gate("9:10", "IN", None), gate("9:20", "IN", direction())
    results = [r["identity_result"] for r in conn.execute("select identity_result from movement_event order by id")]
    assert results == ["matched", "low_confidence", "no_usable_face", "not_registered"]
    assert pictures(gate) == ["face.jpg"] * 3 + ["snapshot.jpg"] * 3        # of a stranger, the face only
    assert [e["verification_status"] for e in events(gate)] == ["auto", "needs_review", "needs_review"]      # a stranger is in another list
    assert [e["snapshot"] is not None for e in events(gate)] == [True, True, True]
    viewer = sign_in("viewer")
    assert [e["snapshot"] is not None for e in reversed(viewer.get("/api/events").json())] == [True, False, False]
    assert [viewer.get(f"/api/events/{i}/snapshot").status_code for i in (known, unsure, nobody)] == [200, 403, 403]
    assert gate.admin.get(f"/api/events/{unsure}/snapshot").headers["cache-control"] == "no-store"
    assert gate.admin.get(f"/api/events/{stranger}/snapshot").status_code == 404
    assert conn.execute("select count(*) as n from face_template").fetchone()["n"] == 2     # crossing embeddings are not kept


def test_a_stranger_changes_nothing_for_faculty(gate, conn):
    gate("8:45", "IN")
    before = spans(gate), alerts(gate), events(gate)
    gate("9:20", "IN", direction()), gate("9:30", "OUT", direction())
    assert (spans(gate), alerts(gate), events(gate)) == before
    assert {(r["person_id"], r["event_type"], r["session_id"]) for r in conn.execute(
        "select * from movement_event where identity_result = 'not_registered'")} == {(None, None, None)}


def test_a_failure_leaves_nothing_behind(gate, conn, monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("stop here")
    body = gate.message("11:30", "OUT")
    monkeypatch.setattr(sessions, "_alert", broken)
    with pytest.raises(RuntimeError):
        gate.post(body)
    assert events(gate) == [] and pictures(gate) == []
    monkeypatch.undo()
    monkeypatch.setenv("WORKER_SECRET", SECRET), monkeypatch.setenv("IMAGE_DIR", str(gate.folder))
    assert gate.post(body).json()["stored"] and len(events(gate)) == 1


def test_two_people_seen_together_cannot_both_be_asha(gate, conn):
    gate("8:45", "IN", near(ASHA, 0.6), track_id=1, together_with=[2])
    second = gate("8:45:02", "IN", near(ASHA, 0.9), track_id=2, together_with=[1])
    rows = events(gate)
    assert [e["person_id"] for e in rows] == [None, gate.asha] and rows[0]["verification_status"] == "needs_review"
    assert spans(gate) == [("08:45", None, "open")] and rows[1]["session_id"] and alerts(gate) == []
    third = gate("8:45:04", "OUT", near(ASHA, 0.7), track_id=3, together_with=[1, 2])
    assert events(gate)[2]["identity_result"] == "low_confidence" and spans(gate) == [("08:45", None, "open")]
    assert second and third
    assert conn.execute("select count(*) as n from audit_log where action = 'identity_withdrawn'").fetchone()["n"] == 1


# --- repeats and order

def test_the_same_crossing_is_stored_once(gate):
    body = gate.message("8:45", "IN")
    assert gate.post(body).json() == gate.post(body).json() and len(events(gate)) == 1


def test_repeats_are_ignored_by_crossing_time(gate):
    gate("8:45", "IN")
    assert gate.post(gate.message("8:45:20", "IN")).json() == {"stored": False, "reason": "repeat"}
    assert gate.post(gate.message("8:44:50", "IN")).json()["reason"] == "repeat"      # arrives later, happened earlier
    gate("8:45:25", "OUT"), gate("8:45:40", "IN")                                     # really went out and in again
    assert len(events(gate)) == 3 and spans(gate)[-1] == ("08:45", None, "open")
    gate("8:46:30", "IN")
    assert len(events(gate)) == 4


def test_an_outage_gives_the_same_result_as_no_outage(gate, tmp_path):
    """Spec 18.5: the backend is away during an exit and a later entry."""
    day = [gate.message(c, w, f) for c, w, f in (("8:45", "IN", ASHA), ("8:50", "IN", RAVI), ("11:30", "OUT", ASHA), ("11:50", "IN", ASHA),
                                                 ("13:05", "OUT", RAVI), ("13:30", "IN", RAVI), ("17:05", "OUT", ASHA))]
    box, away = outbox.Outbox(tmp_path / "outbox"), []

    def send(message):
        if away:
            raise outbox.Unavailable("error 503")
        reply = gate.post(message)
        if reply.status_code == 422:
            raise outbox.Refused("error 422")
        if len(events(gate)) == 2 and not away and message is not None and reply.json()["event_id"] == 2:
            away.append(True)                     # the backend stops after two crossings
    for m in day[:5]:
        box.add(m)
        box.send_all(send)
    assert len(events(gate)) == 2 and len(box.waiting()) == 3
    away.clear()
    box = outbox.Outbox(tmp_path / "outbox")      # the worker was restarted as well
    for m in day[5:]:
        box.add(m)
    box.send_all(send)
    assert not box.waiting() and not list(box.failed.iterdir())
    assert types(gate) == ["CHECK_IN", "CHECK_IN", "RESTRICTED_EXIT", "CHECK_IN", "BREAK_EXIT", "BREAK_RETURN", "CHECK_OUT"]
    assert spans(gate, gate.asha) == [("08:45", "11:30", "closed"), ("11:50", "17:05", "closed")]
    assert spans(gate, gate.ravi) == [("08:50", None, "open")] and alerts(gate) == ["restricted_exit"]


def test_a_crossing_that_arrives_too_late_waits_for_review(gate):
    gate("8:45", "IN"), gate("13:15", "OUT")
    late = gate("11:30", "OUT")
    assert spans(gate) == [("08:45", None, "on_break")] and alerts(gate) == ["late_message"]
    row = next(e for e in events(gate) if e["id"] == late)
    assert (row["event_type"], row["verification_status"], row["counts"], row["session_id"]) == ("RESTRICTED_EXIT", "needs_review", False, None)
    gate.admin.post(f"/api/events/{late}/review", json={"decision": "confirm"})
    assert spans(gate) == [("08:45", "11:30", "closed")] and alerts(gate) == ["restricted_exit"]


def test_what_is_refused(gate, conn):
    good = gate.message("8:45", "IN")
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    for wrong in ({"key": "../../etc/passwd"}, {"camera_id": 9}, {"at": future}, {"at": "2026-12-21T08:45:00"}, {"direction": "UP"},
                  {"snapshot": base64.b64encode(b"<script>").decode()}, {"faces": [good["faces"][0] | {"embedding": [0.0] * 512}]},
                  {"faces": [good["faces"][0] | {"embedding": [0.1] * 5}]}):
        assert gate.post(good | wrong).status_code == 422, wrong
    assert events(gate) == [] and pictures(gate) == []


# --- reviews

def review(gate, event_id, **body):
    return gate.admin.post(f"/api/events/{event_id}/review", json=body)


def test_naming_an_unknown_crossing(gate):
    gate("8:45", "IN")
    unknown = gate("11:30", "OUT", None)
    gate("11:50", "IN")
    assert spans(gate) == [("08:45", None, "open")] and alerts(gate) == ["contradiction"]
    done = review(gate, unknown, decision="correct", person_id=gate.asha).json()
    assert (done["event_type"], done["verification_status"]) == ("RESTRICTED_EXIT", "corrected") and done["snapshot"]
    assert spans(gate) == [("08:45", "11:30", "closed"), ("11:50", None, "open")] and "restricted_exit" in alerts(gate)


def test_wrong_name_corrected(gate, conn):
    gate("8:45", "IN"), gate("9:00", "IN", RAVI)
    wrong = gate("11:30", "OUT")
    review(gate, wrong, decision="correct", person_id=gate.ravi, note="It was Ravi")
    assert spans(gate, gate.asha) == [("08:45", None, "open")] and spans(gate, gate.ravi) == [("09:00", "11:30", "closed")]
    open_ = gate.admin.get("/api/alerts?status=open").json()
    assert [(a["alert_type"], a["person_id"]) for a in open_] == [("restricted_exit", gate.ravi)]
    row = conn.execute("select person_id, recognised_person_id from movement_event where id = %s", (wrong,)).fetchone()
    assert row == {"person_id": gate.ravi, "recognised_person_id": gate.asha}          # what the camera said is kept
    assert conn.execute("select detail from audit_log where action = 'event_corrected'").fetchone()["detail"]["note"] == "It was Ravi"


def test_pictures_after_a_review(gate):
    first, exit_ = gate("8:45", "IN"), gate("11:30", "OUT")
    unseen, unsure = gate("12:00", "OUT", None), gate("12:10", "OUT", near(ASHA, 0.36))
    assert review(gate, unseen, decision="confirm").json()["snapshot"] is None
    review(gate, exit_, decision="reject"), review(gate, unsure, decision="reject")
    assert pictures(gate) == ["face.jpg", "snapshot.jpg"] and alerts(gate) == [] and spans(gate) == [("08:45", None, "open")]
    # It was somebody who is not registered: the face stays, in the list of unrecognised faces.
    shown = review(gate, first, decision="correct", person_id=None).json()
    assert pictures(gate) == ["face.jpg"] and spans(gate) == [] and shown["snapshot"] is None and shown["face"]
    review(gate, first, decision="reject")
    assert pictures(gate) == []


def test_a_type_can_be_set_by_hand(gate):
    gate.admin.put("/api/schedule", json={"days": []})
    gate("8:45", "IN")
    exit_ = gate("11:30", "OUT")
    assert review(gate, exit_, decision="correct", event_type="BREAK_EXIT").json()["event_type"] == "BREAK_EXIT"
    assert spans(gate) == [("08:45", None, "on_break")]
    unknown = gate("12:00", "OUT", None)
    for wrong in ({"decision": "correct", "event_type": "CHECK_IN"}, {"decision": "correct"}, {"decision": "confirm", "person_id": 1},
                  {"decision": "correct", "person_id": 99}):
        assert review(gate, exit_, **wrong).status_code == 422
    assert review(gate, unknown, decision="correct", event_type="CHECK_OUT").status_code == 422
    assert review(gate, 999, decision="confirm").status_code == 404


def test_alerts_are_closed_once(gate, conn):
    gate("8:45", "IN"), gate("11:30", "OUT")
    alert = gate.admin.get("/api/alerts?status=open").json()[0]
    assert alert["person_name"] == "Asha Rao" and alert["event_type"] == "RESTRICTED_EXIT"
    url = f"/api/alerts/{alert['id']}/resolve"
    assert gate.admin.post(url, json={"status": "dismissed", "note": "Spoke to them"}).json()["resolved_by"] == "admin"
    assert gate.admin.post(url, json={}).status_code == 409
    assert conn.execute("select count(*) as n from audit_log where action = 'alert_dismissed'").fetchone()["n"] == 1


# --- by the clock

def beat(client, **report):
    r = client.post("/internal/heartbeat", json={"camera_id": 1, "stream": "online"} | report, headers={"X-Worker-Secret": SECRET})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_end_of_the_day_waits_for_the_outbox(gate, conn):
    gate("8:45", "IN"), gate("9:00", "IN", RAVI), gate("17:10", "OUT", RAVI)
    night = at("00:10", MONDAY + timedelta(days=1))
    report = "update camera set last_heartbeat_at = %s, outbox_waiting = %s"
    conn.execute(report, (night, 3))
    assert not jobs.end_of_day(conn, night) and spans(gate, gate.asha)[0][2] == "open"
    conn.execute(report, (at("00:00", MONDAY + timedelta(days=1)), 0))      # reported before midnight was really over
    assert not jobs.end_of_day(conn, night)
    conn.execute(report, (night, 0))
    assert jobs.end_of_day(conn, night) and not jobs.end_of_day(conn, night)
    assert spans(gate, gate.asha) == [("08:45", None, "needs_review")] and spans(gate, gate.ravi) == [("09:00", "17:10", "closed")]
    assert alerts(gate) == ["open_at_day_end"]
    gate("17:20", "OUT")                                                    # arrives after the day was closed
    assert spans(gate, gate.asha)[0][2] == "needs_review" and "late_message" in alerts(gate)
    review(gate, events(gate)[-1]["id"], decision="confirm")
    assert spans(gate, gate.asha) == [("08:45", "17:20", "closed")] and alerts(gate) == []


def test_the_day_is_closed_after_a_wait_if_the_worker_is_silent(gate, conn):
    gate("8:45", "IN")
    assert not jobs.end_of_day(conn, at("05:59", MONDAY + timedelta(days=1)))
    assert jobs.end_of_day(conn, at("06:00", MONDAY + timedelta(days=1)))


def test_yesterdays_open_session_does_not_block_today(gate):
    gate("8:45", "IN"), gate("8:50", "IN", day=MONDAY + timedelta(days=1))
    assert spans(gate) == [("08:45", None, "needs_review"), ("08:50", None, "open")]
    assert types(gate) == ["CHECK_IN", "CHECK_IN"] and alerts(gate) == ["open_at_day_end"]


def test_an_outage_raises_one_alert_and_one_for_each_open_session(gate, conn):
    gate("8:45", "IN"), gate("9:00", "IN", RAVI), gate("17:10", "OUT", RAVI)
    client, now, long_ago = gate.admin, datetime.now(timezone.utc), datetime(2020, 1, 1, tzinfo=timezone.utc)
    beat(client, frames_ok=50, light="BRIGHT"), beat(client, frames_ok=49, frames_bad=1)
    health = conn.execute("select sum(frames_ok) as ok, sum(frames_bad) as bad from camera_health").fetchone()
    assert (health["ok"], health["bad"]) == (99, 1)
    jobs.watch_camera(conn, now, long_ago)
    assert alerts(gate) == []
    later = now + timedelta(minutes=5)
    jobs.watch_camera(conn, later, later)                                   # the backend has only just started
    assert alerts(gate) == []
    for _ in range(3):
        jobs.watch_camera(conn, later, long_ago)
    assert sorted(alerts(gate)) == ["camera_fault", "camera_gap"] and spans(gate, gate.asha)[0][2] == "open"
    beat(client)
    jobs.watch_camera(conn, datetime.now(timezone.utc), long_ago)
    assert alerts(gate) == ["camera_gap"]


def test_a_camera_that_is_not_switched_on_raises_nothing(gate, conn):
    beat(gate.admin, stream="not_used")
    jobs.watch_camera(conn, datetime.now(timezone.utc) + timedelta(days=1), datetime(2020, 1, 1, tzinfo=timezone.utc))
    assert alerts(gate) == [] and conn.execute("select count(*) as n from camera_health").fetchone()["n"] == 0


def test_reports_tell_about_new_settings_and_refused_crossings(gate, client):
    first = beat(client)["config_version"]
    line = {"x1": 0.1, "y1": 0.6, "x2": 0.9, "y2": 0.6, "inward": 1}
    gate.admin.put("/api/settings/movement", json={"door_line": line})
    config = client.get("/internal/config", headers={"X-Worker-Secret": SECRET}).json()
    assert beat(client, outbox_failed=2)["config_version"] == config["version"] != first and config["camera_id"] == 1
    beat(client, outbox_failed=2)
    assert alerts(gate) == ["crossing_refused"]


def test_old_and_stray_pictures_are_deleted(gate, conn, monkeypatch):
    gate("8:45", "IN"), gate("9:10", "IN", None)
    week = timedelta(days=settings()["retention"]["unreviewed_images_days"])
    assert jobs.clean_images(conn, at("9:00") + week) == []
    names = jobs.clean_images(conn, at("9:11") + week)
    images.remove(*names)
    assert len(names) == 1 and pictures(gate) == ["face.jpg", "snapshot.jpg"]       # the identified one stays
    (gate.folder / "stray.jpg").write_bytes(b"x")
    assert jobs.remove_strays(conn, datetime.now(timezone.utc)) == 0
    assert jobs.remove_strays(conn, datetime.now(timezone.utc) + timedelta(hours=2)) == 1 and len(pictures(gate)) == 2
    monkeypatch.setitem(settings()["retention"], "images_days", 1)
    assert len(jobs.clean_images(conn, at("9:11") + week)) == 2


def test_unrecognised_faces_are_deleted_after_their_own_time(gate, conn, monkeypatch):
    gate("9:00", "IN", near(ASHA, 0.36)), gate("9:00", "IN", direction())
    monkeypatch.setitem(settings()["retention"], "unrecognised_images_days", 2)
    assert jobs.clean_images(conn, at("8:59") + timedelta(days=2)) == []
    names = jobs.clean_images(conn, at("9:01") + timedelta(days=2))
    assert len(names) == 1 and names[0].endswith("-face.jpg")          # the uncertain one still waits for its review
    assert conn.execute("select count(*) as n from movement_event").fetchone()["n"] == 2
    monkeypatch.setitem(settings()["retention"], "unrecognised_images_days", None)
    gate("9:20", "IN", direction())
    assert not [n for n in jobs.clean_images(conn, at("9:21") + timedelta(days=99)) if n.endswith("-face.jpg") and n in names]
    assert conn.execute("select count(*) as n from movement_event where identity_result = 'not_registered' and crop_path is not null").fetchone()["n"] == 1


def test_all_jobs_run(gate, caplog):
    jobs.run_once(datetime.now(timezone.utc))
    assert "failed" not in caplog.text


def test_a_dashboard_sign_in_does_not_open_the_worker_addresses(gate):
    for path in ("crossings", "heartbeat"):
        assert gate.admin.post(f"/internal/{path}", json={}).status_code == 401

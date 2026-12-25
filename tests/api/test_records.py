"""Faculty, schedule and permissions (spec 11.3, 11.5, 11.6, 18.1)."""
import pytest


@pytest.fixture
def asha(admin):
    return admin.post("/api/people", json={"faculty_id": " fac001 ", "name": "Asha Rao", "department": "CSE", "consent": True}).json()


def test_register_and_list(admin, asha, conn):
    assert asha["faculty_id"] == "FAC001" and asha["registration_status"] == "needs_photos" and asha["consent_at"]
    # the fields the dashboard already reads
    assert {"id", "name", "role", "group", "consent", "templates", "enrolled_at"} <= asha.keys() and asha["group"] == "CSE"
    assert admin.post("/api/people", json={"faculty_id": "FAC001", "name": "Other"}).status_code == 409
    other = admin.post("/api/people", json={"faculty_id": "FAC002", "name": "Other"}).json()
    assert other["registration_status"] == "needs_consent" and other["consent_at"] is None
    assert [p["faculty_id"] for p in admin.get("/api/people").json()] == ["FAC001", "FAC002"]
    assert admin.get("/api/people/99").status_code == 404
    conn.execute("insert into person (name, role) values ('A student', 'student')")
    assert len(admin.get("/api/people").json()) == 2


def test_update_deactivate_and_audit(admin, asha, conn):
    url = f"/api/people/{asha['id']}"
    changed = admin.patch(url, json={"designation": "Professor", "department": ""}).json()
    assert (changed["name"], changed["designation"], changed["department"]) == ("Asha Rao", "Professor", None)
    assert changed["consent_at"] == asha["consent_at"]
    assert admin.patch(url, json={"active": False}).json()["registration_status"] == "inactive"
    assert admin.get("/api/people?active=true").json() == []
    assert admin.patch(url, json={"consent": False}).json()["consent_at"] is None
    last = conn.execute("select actor, action, detail from audit_log order by id desc limit 1").fetchone()
    assert last == {"actor": "admin", "action": "faculty_changed", "detail": {"before": {"consent": True}, "after": {"consent": False}}}


@pytest.mark.parametrize("change", [{"faculty_id": "FAC009"}, {"name": None}, {"name": "  "}, {"active": None}])
def test_changes_that_are_refused(admin, asha, change):
    assert admin.patch(f"/api/people/{asha['id']}", json=change).status_code == 422


def test_embeddings_are_never_returned(admin, asha, conn):
    conn.execute("insert into face_template (person_id, embedding, source) values (%s, array_fill(0.123::real, array[512])::vector, 'upload')",
                 (asha["id"],))
    r = admin.get("/api/people")
    assert r.json()[0]["templates"] == 1 and r.json()[0]["registration_status"] == "registered"
    assert "embedding" not in r.text and "0.123" not in r.text


def week(**monday):
    first = {"day_of_week": 0, "is_working_day": True, "start": "09:00", "end": "17:00",
             "breaks": [{"start": "15:00", "end": "15:15"}, {"start": "13:00", "end": "14:00"}]} | monday
    return [first] + [{"day_of_week": d, "is_working_day": False} for d in range(1, 7)]


def test_schedule_is_empty_until_entered_then_replaced(admin, conn):
    empty = admin.get("/api/schedule").json()
    assert empty["configured"] is False and empty["days"] == [] and empty["timezone"] == "Asia/Kolkata"
    body = {"days": week(), "special_days": [{"day": "2027-01-26", "is_working_day": False, "note": "Republic Day"}]}
    saved = admin.put("/api/schedule", json=body).json()
    assert [b["start"] for b in saved["days"][0]["breaks"]] == ["13:00:00", "15:00:00"]
    assert admin.get("/api/schedule").json() == saved
    # what GET returns can be sent straight back
    assert admin.put("/api/schedule", json={k: saved[k] for k in ("days", "special_days")}).json() == saved
    cleared = admin.put("/api/schedule", json={"days": []}).json()
    assert cleared["configured"] is False and cleared["special_days"] == []
    assert conn.execute("select count(*) as n from audit_log where action = 'schedule_changed'").fetchone()["n"] == 3


@pytest.mark.parametrize("days", [
    week()[:6],                                                              # a day is missing
    week() + week()[:1],                                                     # a day is repeated
    week(end="08:00"), week(start=None), week(start="09:00+05:30"),
    week(breaks=[{"start": "08:00", "end": "09:30"}]),                       # before work starts
    week(breaks=[{"start": "13:00", "end": "14:00"}, {"start": "13:30", "end": "14:30"}]),
    week(breaks=[{"start": "14:00", "end": "13:00"}]),
    week(is_working_day=False),                                              # closed, but with hours
])
def test_a_bad_schedule_is_refused_and_the_old_one_kept(admin, days):
    good = admin.put("/api/schedule", json={"days": week()}).json()
    assert admin.put("/api/schedule", json={"days": days}).status_code == 422
    assert admin.get("/api/schedule").json() == good


TIMES = {"starts_at": "2027-01-04T15:00:00+05:30", "ends_at": "2027-01-04T17:00:00+05:30"}


def test_permission_request_and_decision(admin, asha, sign_in, conn):
    approver = sign_in("approver")
    made = approver.post("/api/permissions", json={"person_id": asha["id"], "kind": "leave", "reason": "Clinic", **TIMES}).json()
    assert made["status"] == "pending" and made["starts_at"] == "2027-01-04T09:30:00+00:00" and made["created_by"] == "approver"
    url = f"/api/permissions/{made['id']}/decision"
    done = admin.post(url, json={"decision": "approved", "note": "ok"}).json()
    assert (done["status"], done["decided_by"], done["decision_note"]) == ("approved", "admin", "ok")
    assert admin.post(url, json={"decision": "rejected"}).status_code == 409
    assert admin.post(url, json={"decision": "cancelled"}).json()["status"] == "cancelled"
    assert admin.post(url, json={"decision": "approved"}).status_code == 409
    actions = [r["action"] for r in conn.execute("select action from audit_log where entity = 'movement_permission' order by id")]
    assert actions == ["permission_created", "permission_approved", "permission_cancelled"]
    assert admin.post("/api/permissions/99/decision", json={"decision": "approved"}).status_code == 404


def test_rejection_records_who_decided(admin, asha):
    made = admin.post("/api/permissions", json={"person_id": asha["id"], "kind": "permission", **TIMES}).json()
    done = admin.post(f"/api/permissions/{made['id']}/decision", json={"decision": "rejected"}).json()
    assert (done["status"], done["decided_by"]) == ("rejected", "admin")
    assert len(admin.get("/api/permissions?status=rejected").json()) == 1 and admin.get("/api/permissions?status=approved").json() == []


def test_only_an_emergency_can_be_for_everyone(admin):
    assert admin.post("/api/permissions", json={"kind": "emergency", **TIMES}).status_code == 201
    assert admin.post("/api/permissions", json={"kind": "leave", **TIMES}).status_code == 422


@pytest.mark.parametrize("change", [
    {"person_id": 99}, {"ends_at": TIMES["starts_at"]}, {"starts_at": "2027-01-04T15:00:00"}, {"kind": "holiday"}])
def test_bad_permissions_are_refused(admin, asha, change):
    body = {"person_id": asha["id"], "kind": "permission", **TIMES} | change
    assert admin.post("/api/permissions", json=body).status_code == 422

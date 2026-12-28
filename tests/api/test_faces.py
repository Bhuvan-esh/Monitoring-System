"""Enrolment and matching. No pictures: the vision worker is replaced by made-up embeddings."""
import json
import math
import random

import pytest

from api import measure_matching, worker
from api.identify import average, decide, identify, unit

MODEL = "test-model"
random.seed(7)


def direction():
    return unit([random.gauss(0, 1) for _ in range(512)])


def near(base, similarity):
    """A vector with exactly this cosine similarity to `base`."""
    other = direction()
    along = sum(a * b for a, b in zip(base, other))
    side = unit([o - along * b for o, b in zip(other, base)])
    return [similarity * b + math.sqrt(1 - similarity ** 2) * s for b, s in zip(base, side)]


ASHA, RAVI = direction(), direction()


def photo(embedding, **change):
    """A 'photo' whose bytes tell the stand-in worker what to answer."""
    found = {"model_version": MODEL, "faces": 1, "face_px": 200, "sharpness": 150.0, "light": "BRIGHT",
             "problems": [], "embedding": embedding} | change
    return json.dumps(found).encode()


@pytest.fixture(autouse=True)
def stand_in_worker(monkeypatch):
    monkeypatch.setattr(worker, "check_photo", json.loads)


def add_person(admin, faculty_id="FAC001", name="Asha Rao", consent=True):
    return admin.post("/api/people", json={"faculty_id": faculty_id, "name": name, "consent": consent}).json()


def enrol(client, person, *photos):
    return client.post(f"/api/people/{person['id']}/faces", files=[("photos", (f"{i}.jpg", p)) for i, p in enumerate(photos)])


@pytest.fixture
def gallery(admin):
    asha, ravi = add_person(admin), add_person(admin, "FAC002", "Ravi Menon")
    assert enrol(admin, asha, photo(ASHA), photo(near(ASHA, 0.8))).json()["added"] == 2
    assert enrol(admin, ravi, photo(RAVI)).json()["added"] == 1
    return asha, ravi


def test_enrolment_stores_the_embedding_and_never_returns_it(admin, conn):
    asha = add_person(admin)
    reply = enrol(admin, asha, photo(ASHA), photo(near(ASHA, 0.8)))
    assert reply.status_code == 201
    assert reply.json()["person"]["registration_status"] == "registered" and reply.json()["person"]["templates"] == 2
    row = conn.execute("select model_version, source, light, face_px, crop_path from face_template limit 1").fetchone()
    assert row == {"model_version": MODEL, "source": "upload", "light": "BRIGHT", "face_px": 200, "crop_path": None}
    check = admin.post("/api/enrol/check", files={"photo": photo(near(ASHA, 0.7))})
    log = conn.execute("select action, detail from audit_log where entity = 'person' and action like 'faces%'").fetchall()
    assert log == [{"action": "faces_enrolled", "detail": {"added": 2, "total": 2, "source": "upload"}}]
    everything = reply.text + check.text + admin.get("/api/people").text + admin.get(f"/api/people/{asha['id']}").text
    assert "embedding" not in everything and f"{ASHA[0]:.4f}" not in everything


@pytest.mark.parametrize("change", [{"consent": False}, {"active": False}])
def test_no_enrolment_or_match_without_consent_and_an_active_record(admin, gallery, conn, change):
    asha, _ = gallery
    admin.patch(f"/api/people/{asha['id']}", json=change)
    assert enrol(admin, asha, photo(near(ASHA, 0.7))).status_code == 409
    assert identify(conn, [ASHA], MODEL).person_id is None


def test_only_an_administrator_can_handle_face_data(admin, gallery, sign_in, client):
    asha, _ = gallery
    for user, code in ((sign_in("approver"), 403), (client, 401)):
        assert enrol(user, asha, photo(ASHA)).status_code == code
        assert user.post("/api/enrol/check", files={"photo": photo(ASHA)}).status_code == code
        assert user.delete(f"/api/people/{asha['id']}/faces").status_code == code


def test_each_bad_photo_is_refused_with_its_reason(admin, gallery):
    asha, _ = gallery
    done = enrol(admin, asha, photo(None, faces=0, problems=["No face was found."]), photo(near(RAVI, 0.9)),
                 photo(ASHA), photo(direction()), photo(near(ASHA, 0.7))).json()
    reasons = [" ".join(p["problems"]) for p in done["photos"]]
    assert "No face" in reasons[0] and "looks like Ravi Menon" in reasons[1] and "already enrolled" in reasons[2]
    assert "other photos" in reasons[3] and reasons[4] == "" and done["added"] == 1


def test_two_people_are_compared_even_in_one_request(admin):
    done = enrol(admin, add_person(admin), photo(ASHA), photo(RAVI)).json()
    assert [p["accepted"] for p in done["photos"]] == [True, False]


def test_limits(admin):
    asha = add_person(admin)
    assert enrol(admin, asha, *[photo(ASHA)] * 11).status_code == 422
    assert enrol(admin, asha, *[photo(near(ASHA, 0.7)) for _ in range(10)]).json()["added"] == 10
    assert "most that is kept" in enrol(admin, asha, photo(ASHA)).json()["photos"][0]["problems"][0]
    assert "larger than 10 MB" in enrol(admin, asha, b"x" * (10 * 1024 * 1024 + 1)).json()["photos"][0]["problems"][0]


def test_check_reports_a_look_alike_and_stores_nothing(admin, gallery, conn):
    asha, _ = gallery
    before = conn.execute("select count(*) as n from face_template").fetchone()
    found = admin.post("/api/enrol/check", files={"photo": photo(near(ASHA, 0.7))}).json()
    assert found["face_found"] and found["lookalike"]["name"] == "Asha Rao"
    own = admin.post("/api/enrol/check", files={"photo": photo(near(ASHA, 0.7))}, data={"person_id": asha["id"]}).json()
    assert own["lookalike"] is None
    assert conn.execute("select count(*) as n from face_template").fetchone() == before

    small = photo(near(ASHA, 0.7), face_px=85, problems=["The face is too small."])
    assert admin.post("/api/enrol/check", files={"photo": small}).json()["identity"]["name"] == "Asha Rao"
    assert enrol(admin, asha, small).json()["added"] == 0  # good enough to recognise, not to enrol


def test_deleting_face_data_removes_it_and_is_logged(admin, gallery, conn):
    asha, _ = gallery
    assert admin.delete(f"/api/people/{asha['id']}/faces").json()["deleted"] == 2
    assert conn.execute("select count(*) as n from face_template where person_id = %s", (asha["id"],)).fetchone()["n"] == 0
    assert identify(conn, [ASHA], MODEL).result == "not_registered"
    log = conn.execute("select detail from audit_log where action = 'faces_deleted'").fetchall()
    assert log == [{"detail": {"deleted": 2}}]


@pytest.mark.parametrize("scores, result", [
    ([0.42, 0.36], "matched"), ([0.80], "matched"), ([0.41, 0.1], "low_confidence"), ([0.60, 0.55], "low_confidence"),
    ([0.30], "low_confidence"), ([0.29], "not_registered"), ([], "not_registered")])
def test_match_rules(scores, result):
    assert decide(scores) == result


def test_identify(gallery, conn):
    asha, ravi = gallery
    seen = identify(conn, [near(ASHA, 0.7)] * 3, MODEL)
    assert (seen.result, seen.person_id) == ("matched", asha["id"]) and seen.score == pytest.approx(0.7, abs=0.15)
    assert identify(conn, [RAVI], MODEL).person_id == ravi["id"]
    assert identify(conn, [direction()], MODEL).result == "not_registered"
    assert identify(conn, [], MODEL).result == "no_usable_face"
    weak = identify(conn, [near(RAVI, 0.36)], MODEL)
    assert (weak.result, weak.person_id) == ("low_confidence", None)


def test_pictures_of_two_people_name_nobody(gallery, conn):
    assert identify(conn, [ASHA, RAVI], MODEL).result == "low_confidence"
    assert average([ASHA, ASHA]) == pytest.approx(ASHA)


def test_another_model_version_is_never_compared(gallery, conn):
    with pytest.raises(RuntimeError, match="Enrol the photos again"):
        identify(conn, [ASHA], "newer-model")


@pytest.mark.parametrize("bad", [[0.0] * 512, [1.0] * 128, [float("nan")] * 512])
def test_a_broken_embedding_is_refused(gallery, conn, bad):
    with pytest.raises(ValueError):
        identify(conn, [bad], MODEL)


def test_measuring_counts_right_and_wrong_names(admin, gallery, conn):
    m = measure_matching.measure(conn)
    assert (m["people"], m["photos"]) == (2, 3)
    assert m["enrolled"] == {"right_name": 2} and m["stranger"] == {"no_name": 3}
    assert m["lowest_same_person"] == pytest.approx(0.8, abs=0.01)

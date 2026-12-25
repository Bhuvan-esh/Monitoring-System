"""Spec 18.3: the six rules in 9.4 hold in the database itself, and failures roll back."""
import psycopg
import pytest
from psycopg.errors import CheckViolation, NotNullViolation, RaiseException, UniqueViolation

from api.config import database_conninfo
from api.migrate import migrate


@pytest.fixture
def faculty(conn):
    conn.execute("insert into room (name) values ('Main gate')")
    conn.execute("insert into camera (room_id, name) values (1, 'Gate')")
    return conn.execute("insert into person (name, role, faculty_id) values ('A', 'faculty', 'FAC001') returning id").fetchone()["id"]


def event(conn, person, key="k1", direction="OUT", event_type=None):
    return conn.execute(
        "insert into movement_event (camera_id, ts, direction, rule, track_id, person_id, light, event_key, identity_result, event_type)"
        " values (1, now(), %s, 'door_line', 1, %s, 'BRIGHT', %s, %s, %s) returning id",
        (direction, person, key, "matched" if person else "no_usable_face", event_type)).fetchone()["id"]


def test_1_faculty_id_is_unique_and_required(conn, faculty):
    with pytest.raises(UniqueViolation):
        conn.execute("insert into person (name, role, faculty_id) values ('B', 'faculty', 'FAC001')")
    with pytest.raises(CheckViolation):
        conn.execute("insert into person (name, role) values ('B', 'faculty')")


def test_2_a_crossing_is_stored_once(conn, faculty):
    event(conn, faculty)
    with pytest.raises(UniqueViolation):
        event(conn, faculty)
    with pytest.raises(NotNullViolation):
        event(conn, faculty, key=None)


@pytest.mark.parametrize("change", [
    "ts = now() + interval '1 hour'", "direction = 'IN'", "event_key = 'other'", "score = 0.9", "track_id = 9",
    "light = 'DIM'", "identity_result = 'low_confidence'", "recognised_person_id = 1", "model_version = 'x'"])
def test_3_the_camera_record_cannot_change(conn, faculty, change):
    event(conn, faculty)
    with pytest.raises(RaiseException, match="cannot be changed"):
        conn.execute(f"update movement_event set {change}")


def test_3_the_decision_can_change(conn, faculty):
    event(conn, faculty, event_type="RESTRICTED_EXIT")
    conn.execute("update movement_event set event_type = 'AUTHORISED_EXIT', verification_status = 'corrected'")


def test_4_an_event_type_needs_a_person_and_must_fit_the_direction(conn, faculty):
    event(conn, None, key="unknown")
    with pytest.raises(CheckViolation):
        event(conn, None, key="typed", event_type="CHECK_OUT")
    with pytest.raises(CheckViolation):
        event(conn, faculty, key="wrong way", direction="IN", event_type="CHECK_OUT")


def test_5_only_an_emergency_applies_to_everyone(conn, faculty):
    insert = "insert into movement_permission (kind, starts_at, ends_at) values (%s, now(), now() + interval '1 hour')"
    conn.execute(insert, ("emergency",))
    for kind in ("permission", "leave", "official_duty"):
        with pytest.raises(CheckViolation):
            conn.execute(insert, (kind,))


def test_6_one_active_session_per_person(conn, faculty):
    insert = "insert into movement_session (person_id, check_in_at, status) values (%s, now(), %s)"
    for status in ("closed", "needs_review", "closed", "open"):
        conn.execute(insert, (faculty, status))
    for status in ("open", "on_break"):
        with pytest.raises(UniqueViolation):
            conn.execute(insert, (faculty, status))


def test_a_failed_transaction_leaves_nothing(conn, faculty):
    with pytest.raises(CheckViolation), conn.transaction():
        conn.execute("insert into movement_session (person_id, check_in_at, status) values (%s, now(), 'open')", (faculty,))
        event(conn, faculty)
        conn.execute("insert into alert (person_id, alert_type) values (%s, 'not a type')", (faculty,))
    for table in ("movement_session", "movement_event", "alert"):
        assert conn.execute(f"select count(*) as n from {table}").fetchone()["n"] == 0


def test_migrations_run_once_and_cannot_be_edited(conn, tmp_path):
    assert migrate() == []
    (tmp_path / "0001_movement_monitoring.sql").write_text("select 1;")
    with pytest.raises(RuntimeError, match="changed after it was applied"):
        migrate(folder=tmp_path)


def test_a_failed_migration_leaves_nothing(conn, tmp_path):
    (tmp_path / "9999_bad.sql").write_text("create table half_done (id int); select 1/0;")
    with pytest.raises(psycopg.errors.DivisionByZero):
        migrate(folder=tmp_path)
    assert conn.execute("select to_regclass('half_done') as t").fetchone()["t"] is None
    assert not conn.execute("select 1 from schema_migration where name = '9999_bad.sql'").fetchone()

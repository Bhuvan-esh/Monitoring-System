"""Movement events, their review, and sessions (spec 5.4, 11.3 and 11.4)."""
from datetime import date, datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import db, images, sessions
from ..auth import ROLES, Approver, Viewer
from .people import fetch as fetch_person

router = APIRouter(tags=["movement"])

EVENT = """
select e.id, e.ts, e.direction, e.person_id, p.name as person_name, p.faculty_id, p.department, p.designation,
       e.score, e.track_id, e.light, e.camera_id,
       e.event_type, e.identity_result, e.verification_status, e.session_id, e.permission_id, e.returns_from_event_id,
       e.counts, e.snapshot_path, e.crop_path
from movement_event e left join person p on p.id = e.person_id
"""
# Unrecognised faces have their own list (/unrecognised) and appear in no other (spec 5.4 and 12.2).
LISTED = f"not {sessions.UNRECOGNISED}"
SIGHTING = """
select e.id as event_id, e.ts, e.direction, e.person_id, p.name as person_name, p.faculty_id, e.score, e.light,
       e.identity_result, e.verification_status, e.crop_path
from movement_event e left join person p on p.id = e.person_id
"""
FILES = {"snapshot": "snapshot_path", "face": "crop_path"}
SESSION = """
select s.id, s.person_id, p.name as person_name, p.faculty_id, s.check_in_at, s.check_out_at, s.status
from movement_session s join person p on p.id = s.person_id
"""
INSIDE = {"IN": ("CHECK_IN", "BREAK_RETURN"), "OUT": ("CHECK_OUT", "BREAK_EXIT", "RESTRICTED_EXIT", "AUTHORISED_EXIT")}


def _shown(event: dict, user: dict) -> dict:
    """`snapshot` and `face` are the addresses of the pictures, or null when there is none or this user may not see it."""
    may = event["person_id"] is not None or ROLES[user["role"]] >= ROLES["approver"]
    number = event.get("id") or event["event_id"]
    return {k: v for k, v in event.items() if k not in FILES.values()} | {
        which: f"/api/events/{number}/{which}" if event[path] and may else None for which, path in FILES.items() if path in event}


def _day(value: str | None) -> tuple[datetime | None, datetime | None]:
    if value is None:
        return None, None
    try:
        day = sessions.local(datetime.now(timezone.utc)).date() if value == "today" else date.fromisoformat(value)
        return sessions.bounds(day)
    except (ValueError, OverflowError):
        raise HTTPException(422, "Write the day as 2027-01-31 or today") from None


@router.get("/events")
def list_events(user: Viewer, day: str | None = None, person_id: int | None = None,
                status: Literal["auto", "needs_review", "confirmed", "corrected", "rejected"] | None = None,
                limit: Annotated[int, Query(ge=1, le=2000)] = 500, offset: Annotated[int, Query(ge=0)] = 0):
    start, end = _day(day)
    with db.transaction() as conn:
        rows = conn.execute(
            EVENT + f"where {LISTED} and (%(a)s::timestamptz is null or e.ts >= %(a)s) and (%(b)s::timestamptz is null or e.ts < %(b)s)"
            " and (%(p)s::bigint is null or e.person_id = %(p)s) and (%(s)s::text is null or e.verification_status = %(s)s)"
            " order by e.ts desc, e.id desc limit %(l)s offset %(o)s",
            {"a": start, "b": end, "p": person_id, "s": status, "l": limit, "o": offset}).fetchall()
    return [_shown(r, user) for r in rows]


@router.get("/sightings")
def list_sightings(user: Viewer, day: str | None = None, limit: Annotated[int, Query(ge=1, le=2000)] = 500):
    """What face recognition found at each crossing. `face` is the address of the best face picture, or null."""
    return _faces(LISTED, day, limit, user)


@router.get("/unrecognised")
def list_unrecognised(user: Viewer, day: str | None = None, limit: Annotated[int, Query(ge=1, le=2000)] = 500):
    """Faces seen at the gate that belong to nobody registered. They count for no faculty member."""
    return _faces(sessions.UNRECOGNISED, day, limit, user)


def _faces(which: str, day: str | None, limit: int, user: dict) -> list[dict]:
    start, end = _day(day)
    with db.transaction() as conn:
        rows = conn.execute(
            SIGHTING + f"where {which} and e.verification_status <> 'rejected' and (%(a)s::timestamptz is null or e.ts >= %(a)s)"
            " and (%(b)s::timestamptz is null or e.ts < %(b)s) order by e.ts desc, e.id desc limit %(l)s",
            {"a": start, "b": end, "l": limit}).fetchall()
    return [_shown(r, user) for r in rows]


@router.get("/camera-record")
def camera_record(_: Approver, day: str = "today"):
    """What the system decided by itself on one day, whatever a person changed afterwards: every stored crossing, and the
    frames analysed in each minute, in the college's time. scripts/accuracy.py compares it with crossings counted by hand (spec 18.8)."""
    start, end = _day(day)
    zone = sessions.zone().key
    with db.transaction() as conn:
        crossings = conn.execute(
            "select e.ts at time zone %s as at, e.direction, extract(epoch from e.received_at - e.ts)::float8 as delay_s, case when w.id is null then p.faculty_id end as faculty_id,"
            " case when w.id is null then e.identity_result else 'low_confidence' end as identity_result"
            " from movement_event e left join person p on p.id = e.recognised_person_id left join lateral (select id from audit_log"
            " where action = 'identity_withdrawn' and entity = 'movement_event' and entity_id = e.id limit 1) w on true"
            " where e.ts >= %s and e.ts < %s order by e.ts, e.id", (zone, start, end)).fetchall()
        minutes = conn.execute("select minute at time zone %s as at, status, frames_ok from camera_health where minute >= %s and minute < %s"
                               " order by minute", (zone, start, end)).fetchall()
    return {"crossings": crossings, "minutes": minutes}


@router.get("/events/{event_id}")
def get_event(event_id: int, user: Viewer):
    """One crossing from any list."""
    with db.transaction() as conn:
        event = conn.execute(EVENT + "where e.id = %s", (event_id,)).fetchone()
    if not event:
        raise HTTPException(404, "No such event")
    return _shown(event, user)


@router.get("/events/{event_id}/snapshot")
def snapshot(event_id: int, user: Viewer):
    return _picture(event_id, user, "snapshot")


@router.get("/events/{event_id}/face")
def face(event_id: int, user: Viewer):
    return _picture(event_id, user, "face")


def _picture(event_id: int, user: dict, which: str) -> FileResponse:
    with db.transaction() as conn:
        event = conn.execute(f"select person_id, {FILES[which]} as path from movement_event where id = %s", (event_id,)).fetchone()
    if event and event["person_id"] is None and ROLES[user["role"]] < ROLES["approver"]:
        raise HTTPException(403, "This needs the approver role")
    if not event or not event["path"] or not (images.folder() / event["path"]).is_file():
        raise HTTPException(404, "There is no picture for this event")
    return FileResponse(images.folder() / event["path"], media_type="image/jpeg",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


class Review(BaseModel):
    """confirm: the record is right. correct: change who it was, what it was, or both. Leave out event_type to let the
    rules decide it; person_id null means nobody known. reject: this crossing did not happen."""
    model_config = {"extra": "forbid"}
    decision: Literal["confirm", "correct", "reject"]
    person_id: int | None = None
    event_type: Literal["CHECK_IN", "CHECK_OUT", "BREAK_EXIT", "BREAK_RETURN", "RESTRICTED_EXIT", "AUTHORISED_EXIT"] | None = None
    note: str | None = Field(default=None, max_length=1000)


@router.post("/events/{event_id}/review")
def review_event(event_id: int, body: Review, user: Approver):
    given = body.model_fields_set & {"person_id", "event_type"}
    if (body.decision == "correct") != bool(given):
        raise HTTPException(422, "A correction needs a person or an event type, and only a correction can have them")
    with db.transaction() as conn:
        sessions.lock(conn)
        event = conn.execute("select * from movement_event where id = %s for update", (event_id,)).fetchone()
        if not event:
            raise HTTPException(404, "No such event")
        person_id = body.person_id if "person_id" in given else event["person_id"]
        if body.event_type and (person_id is None or body.event_type not in INSIDE[event["direction"]]):
            raise HTTPException(422, "This event type does not fit: the crossing was " + event["direction"] if person_id else "Say who it was first")
        if person_id is not None and person_id != event["person_id"] and not conn.execute(
                "select 1 from person where id = %s and role = 'faculty'", (person_id,)).fetchone():
            raise HTTPException(422, "No faculty member has that id")
        status = {"confirm": "confirmed", "correct": "corrected", "reject": "rejected"}[body.decision]
        delete = sessions.review(conn, event, user, status, person_id, body.event_type, body.note)
        shown = _shown(conn.execute(EVENT + "where e.id = %s", (event_id,)).fetchone(), user)
    images.remove(*delete)
    return shown


@router.get("/movement-sessions")
def list_sessions(_: Viewer, day: str | None = None, person_id: int | None = None,
                  status: Literal["open", "on_break", "closed", "needs_review"] | None = None,
                  limit: Annotated[int, Query(ge=1, le=2000)] = 500, offset: Annotated[int, Query(ge=0)] = 0):
    start, end = _day(day)
    with db.transaction() as conn:
        return conn.execute(
            SESSION + "where (%(a)s::timestamptz is null or s.check_in_at >= %(a)s) and (%(b)s::timestamptz is null or s.check_in_at < %(b)s)"
            " and (%(p)s::bigint is null or s.person_id = %(p)s) and (%(s)s::text is null or s.status = %(s)s)"
            " order by s.check_in_at desc, s.id desc limit %(l)s offset %(o)s",
            {"a": start, "b": end, "p": person_id, "s": status, "l": limit, "o": offset}).fetchall()


@router.get("/people/{person_id}/timeline")
def timeline(person_id: int, user: Viewer, day: str | None = None):
    """One person's events and sessions, newest first."""
    with db.transaction() as conn:
        person = fetch_person(conn, person_id)
    return {"person": person, "events": list_events(user, day, person_id, None, 500, 0),
            "sessions": list_sessions(user, day, person_id, None, 500, 0)}

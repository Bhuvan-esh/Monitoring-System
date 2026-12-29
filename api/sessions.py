"""From a crossing to an event, a session and alerts (spec sections 4 steps 10 to 12, 6, 7, 8 and 17.2).

A session is never edited step by step. It is worked out again from the person's events of that day, so a review
that changes one event gives the same sessions as if the event had been right from the beginning.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from psycopg.types.json import Jsonb

from . import db, images, policy
from .config import settings
from .identify import identify

CLOSED_DAY = "movement.closed_day"
SAME_MOMENT = timedelta(seconds=60)   # track numbers restart with the worker, so they are compared only this closely


def zone() -> ZoneInfo:
    return ZoneInfo(settings()["college"]["timezone"])


def local(at: datetime) -> datetime:
    return at.astimezone(zone())


def bounds(day: date) -> tuple[datetime, datetime]:
    """When a college day starts and ends."""
    return datetime.combine(day, time(), zone()), datetime.combine(day + timedelta(days=1), time(), zone())


def lock(conn) -> None:
    """Crossings, late approvals, reviews and the end of the day are handled one at a time."""
    conn.execute("select pg_advisory_xact_lock(hashtext('movement'))")


def schedule_for(conn, day: date) -> policy.Day | None:
    """The hours and breaks of one day, or None when no schedule has been entered."""
    hours = conn.execute("select id, is_working_day, start_time, end_time from working_hours where day_of_week = %s",
                         (day.weekday(),)).fetchone()
    special = conn.execute("select is_working_day, start_time, end_time from schedule_override where day = %s", (day,)).fetchone()
    today = special or hours
    if not today:
        return None
    if not today["is_working_day"]:
        return policy.Day()
    breaks = ()
    if hours and (not special or settings()["college"]["special_day_breaks"] == "weekday"):
        breaks = tuple((b["break_start"], b["break_end"]) for b in conn.execute(
            "select break_start, break_end from break_schedule where working_hours_id = %s order by break_start", (hours["id"],)))
    return policy.Day(today["start_time"], today["end_time"], breaks)


def closed_day(conn) -> date | None:
    row = conn.execute("select value from setting where key = %s", (CLOSED_DAY,)).fetchone()
    return date.fromisoformat(row["value"]) if row else None


# --- sessions

def _events(conn, person_id: int, day: date, until: datetime | None = None, without: int | None = None) -> list[dict]:
    start, end = bounds(day)
    return conn.execute(
        "select id, ts, direction, event_type from movement_event where person_id = %s and counts"
        " and verification_status <> 'rejected' and ts >= %s and ts < %s and (%s::bigint is null or id <> %s) order by ts, id",
        (person_id, start, min(end, until) if until else end, without, without)).fetchall()


def _fold(events: list[dict]) -> tuple[list[dict], str | None, datetime | None]:
    """The sessions these events make, the state after the last one, and when a running break was started."""
    sessions, state, break_from = [], None, None
    for e in events:
        after = policy.next_state(state, e["direction"], e["event_type"])
        if after and not state:
            sessions.append({"in": e["ts"], "out": None, "events": []})
        if state or after:
            sessions[-1]["events"].append(e["id"])
        if after == "on_break" and state == "open":
            break_from = e["ts"]
        if state and not after:
            sessions[-1]["out"] = e["ts"]
        state = after
    return sessions, state, break_from


def _alert(conn, kind: str, **links) -> None:
    conn.execute("insert into alert (alert_type, person_id, event_id, session_id, camera_id, note) values (%s, %s, %s, %s, %s, %s)",
                 (kind, *(links.get(k) for k in ("person_id", "event_id", "session_id", "camera_id", "note"))))


def _day_end_alerts(conn, person_id: int | None = None) -> None:
    """One alert for each unfinished session. An alert goes away when a review finished its session."""
    conn.execute(
        "insert into alert (alert_type, person_id, session_id) select 'open_at_day_end', s.person_id, s.id from movement_session s"
        " where s.status = 'needs_review' and (%s::bigint is null or s.person_id = %s)"
        " and not exists (select 1 from alert a where a.session_id = s.id and a.alert_type = 'open_at_day_end')", (person_id, person_id))
    conn.execute(
        "update alert a set status = 'resolved', resolved_at = now(), note = 'A review completed this session' from movement_session s"
        " where a.session_id = s.id and a.alert_type = 'open_at_day_end' and a.status = 'open' and s.status <> 'needs_review'")


def end_earlier_days(conn, before: date, person_id: int | None = None) -> None:
    """Mark sessions that began before this day and never ended. No exit time is made up."""
    changed = conn.execute(
        "update movement_session set status = 'needs_review' where status in ('open', 'on_break') and check_in_at < %s"
        " and (%s::bigint is null or person_id = %s)", (bounds(before)[0], person_id, person_id)).rowcount
    if changed:
        _day_end_alerts(conn, person_id)


def rebuild(conn, person_id: int, day: date) -> None:
    """Work out this person's sessions of this day again from their events."""
    sessions, state, _ = _fold(_events(conn, person_id, day))
    start, end = bounds(day)
    closed = closed_day(conn)
    over = (closed and day <= closed) or conn.execute(
        "select 1 from movement_event where person_id = %s and counts and verification_status <> 'rejected' and ts >= %s limit 1",
        (person_id, end)).fetchone()
    rows = [r["id"] for r in conn.execute(
        "select id from movement_session where person_id = %s and check_in_at >= %s and check_in_at < %s order by check_in_at, id",
        (person_id, start, end))]
    conn.execute("update movement_event set session_id = null where session_id = any(%s)", (rows,))
    conn.execute("update movement_session set status = 'closed' where id = any(%s)", (rows,))
    for number, s in enumerate(sessions):
        status = "closed" if s["out"] else "needs_review" if over else state
        if number < len(rows):
            session_id = rows[number]
            conn.execute("update movement_session set check_in_at = %s, check_out_at = %s, status = %s where id = %s",
                         (s["in"], s["out"], status, session_id))
        else:
            session_id = conn.execute(
                "insert into movement_session (person_id, check_in_at, check_out_at, status) values (%s, %s, %s, %s) returning id",
                (person_id, s["in"], s["out"], status)).fetchone()["id"]
        conn.execute("update movement_event set session_id = %s where id = any(%s)", (session_id, s["events"]))
    spare = rows[len(sessions):]
    if spare:
        conn.execute("update alert set session_id = null, status = 'dismissed', resolved_at = now(),"
                     " note = 'A review removed this session' where session_id = any(%s) and status = 'open'", (spare,))
        conn.execute("update alert set session_id = null where session_id = any(%s)", (spare,))
        conn.execute("delete from movement_session where id = any(%s)", (spare,))
    _day_end_alerts(conn, person_id)


# --- one crossing

@dataclass(frozen=True)
class Meaning:
    decision: policy.Decision
    permission_id: int | None
    returns_from: int | None


def meaning(conn, person_id: int, direction: str, at: datetime, without: int | None = None) -> Meaning:
    """Apply the rules with the schedule, permissions and session at the time of the crossing."""
    when, day = local(at), schedule_for(conn, local(at).date())
    _, state, break_from = _fold(_events(conn, person_id, when.date(), at, without))
    permission = last = None
    if direction == "OUT":
        permission = conn.execute(
            "select id from movement_permission where approval_status = 'approved' and starts_at <= %s and ends_at > %s"
            " and (person_id = %s or person_id is null) order by person_id nulls last, id limit 1", (at, at, person_id)).fetchone()
    else:
        last = conn.execute(
            "select id, event_type from movement_event where person_id = %s and direction = 'OUT' and counts"
            " and verification_status <> 'rejected' and ts < %s and (%s::bigint is null or id <> %s) order by ts desc, id desc limit 1",
            (person_id, at, without, without)).fetchone()
    pause = day.break_at(local(break_from).time()) if day and break_from else None
    decision = policy.decide(direction, when.time(), day, permission is not None, state, pause and pause[1])
    linked = decision.event_type == "CHECK_IN" and not state and last and last["event_type"] in ("RESTRICTED_EXIT", "AUTHORISED_EXIT")
    return Meaning(decision, permission["id"] if permission and decision.event_type == "AUTHORISED_EXIT" else None,
                   last["id"] if linked else None)


def _is_repeat(conn, person_id: int, direction: str, at: datetime) -> bool:
    """The same person crossed in the same direction just before or just after, with nothing in between."""
    limit = timedelta(seconds=settings()["movement"]["repeat_within_s"])
    for compare, order in (("<=", "desc"), (">", "asc")):
        near = conn.execute(f"select ts, direction from movement_event where person_id = %s and verification_status <> 'rejected'"
                            f" and ts {compare} %s order by ts {order}, id {order} limit 1", (person_id, at)).fetchone()
        if near and near["direction"] == direction and abs(near["ts"] - at) <= limit:
            return True
    return False


def _keep_stronger(conn, who, crossing) -> bool:
    """Two people seen together cannot be the same person: only the stronger match keeps the name (spec 4 step 10).
    Returns whether this crossing may have it."""
    others = conn.execute(
        "select id, score, ts, person_id, verification_status from movement_event where person_id = %s and track_id = any(%s)"
        " and camera_id = %s and ts between %s and %s and verification_status <> 'rejected'",
        (who.person_id, crossing.together_with, crossing.camera_id, crossing.at - SAME_MOMENT, crossing.at + SAME_MOMENT)).fetchall()
    if any(o["verification_status"] in ("confirmed", "corrected") or (o["score"] or 0) >= who.score for o in others):
        return False
    for o in others:
        conn.execute("update movement_event set person_id = null, event_type = null, permission_id = null, returns_from_event_id = null,"
                     " verification_status = 'needs_review' where id = %s", (o["id"],))
        conn.execute("update movement_event set returns_from_event_id = null where returns_from_event_id = %s", (o["id"],))
        conn.execute("update alert set status = 'dismissed', resolved_at = now(), note = 'Someone else seen at the same time matched better'"
                     " where event_id = %s and status = 'open'", (o["id"],))
        rebuild(conn, o["person_id"], local(o["ts"]).date())
        db.audit(conn, None, "identity_withdrawn", "movement_event", o["id"], person_id=o["person_id"], reason="a stronger match was seen at the same time")
    return True


# A face was seen and nobody registered was found for it, by the face check or by the person who reviewed it. These crossings
# have their own list; they never belong to a faculty member and never change a session or a count of faculty (spec 5.4).
UNRECOGNISED = ("(person_id is null and (identity_result = 'not_registered' or"
                " (identity_result <> 'no_usable_face' and verification_status in ('confirmed', 'corrected'))))")


def record(crossing) -> dict:
    """Store one crossing completely, or not at all. Sending the same crossing again changes nothing."""
    saved: list[str] = []
    try:
        with db.transaction() as conn:
            lock(conn)
            known = conn.execute("select id from movement_event where event_key = %s", (crossing.key,)).fetchone()
            if known:
                return {"stored": True, "event_id": known["id"]}
            who = identify(conn, [f.embedding for f in crossing.faces], crossing.model_version)
            result, person_id = who.result, who.person_id
            if person_id and not _keep_stronger(conn, who, crossing):
                result, person_id = "low_confidence", None
            if person_id and _is_repeat(conn, person_id, crossing.direction, crossing.at):
                return {"stored": False, "reason": "repeat"}

            day, late, m = local(crossing.at).date(), False, None
            if person_id:
                closed = closed_day(conn)
                late = bool(closed and day <= closed) or conn.execute(
                    "select 1 from movement_event where person_id = %s and ts > %s and verification_status <> 'rejected' limit 1",
                    (person_id, crossing.at)).fetchone() is not None
                if not late:
                    end_earlier_days(conn, day, person_id)
                m = meaning(conn, person_id, crossing.direction, crossing.at)
            review = late or m.decision.review if m else result != "not_registered"

            # Decided first, then written: of someone who is not registered only the face picture reaches the disk.
            for name, picture in ((f"{crossing.key}-snapshot.jpg", crossing.snapshot if result != "not_registered" else None),
                                  (f"{crossing.key}-face.jpg", crossing.faces[0].crop if crossing.faces else None)):
                if picture:
                    saved.append(name)
                    images.save(name, picture)
            snapshot, crop = (n if n in saved else None for n in (f"{crossing.key}-snapshot.jpg", f"{crossing.key}-face.jpg"))
            event_id = conn.execute(
                "insert into movement_event (event_key, camera_id, ts, direction, rule, track_id, score, light, recognised_person_id,"
                " identity_result, model_version, person_id, event_type, verification_status, permission_id, returns_from_event_id,"
                " counts, snapshot_path, crop_path)"
                " values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) returning id",
                (crossing.key, crossing.camera_id, crossing.at, crossing.direction, crossing.rule, crossing.track_id, who.score,
                 crossing.light, person_id, result, crossing.model_version, person_id, m and m.decision.event_type,
                 "needs_review" if review else "auto", m and m.permission_id, m and m.returns_from, not late, snapshot, crop)).fetchone()["id"]
            if m:
                if not late:
                    rebuild(conn, person_id, day)
                for kind in ("late_message",) if late else m.decision.alerts:
                    _alert(conn, kind, person_id=person_id, event_id=event_id, camera_id=crossing.camera_id)
            return {"stored": True, "event_id": event_id}
    except BaseException:
        images.remove(*saved)
        raise


# --- decisions made by people

def approve_late(conn, permission: dict, user: dict) -> list[int]:
    """An approval that arrives after the exit: the exit becomes authorised and its alert is closed (spec 6.4)."""
    lock(conn)
    changed = [r["id"] for r in conn.execute(
        "update movement_event set event_type = 'AUTHORISED_EXIT', permission_id = %s where event_type = 'RESTRICTED_EXIT'"
        " and verification_status <> 'rejected' and ts >= %s and ts < %s and (%s::bigint is null or person_id = %s) returning id",
        (permission["id"], permission["starts_at"], permission["ends_at"], permission["person_id"], permission["person_id"]))]
    for event_id in changed:
        conn.execute("update alert set status = 'resolved', resolved_by = %s, resolved_at = now(), note = 'Permission approved afterwards'"
                     " where event_id = %s and alert_type = 'restricted_exit' and status = 'open'", (user["id"], event_id))
        db.audit(conn, user, "exit_authorised", "movement_event", event_id, before="RESTRICTED_EXIT", after="AUTHORISED_EXIT",
                 permission_id=permission["id"])
    return changed


def review(conn, event: dict, user: dict, status: str, person_id: int | None, event_type: str | None, note: str | None) -> list[str]:
    """Apply a person's decision about an event. Returns the pictures to delete once the change is saved."""
    m = None
    if person_id and status != "rejected" and event_type is None and (person_id != event["person_id"] or not event["counts"]):
        m = meaning(conn, person_id, event["direction"], event["ts"], event["id"])
        event_type = m.decision.event_type
    elif person_id and event_type is None:
        event_type = event["event_type"]
    elif person_id:
        m = meaning(conn, person_id, event["direction"], event["ts"], event["id"])
    permission_id, returns_from = (m.permission_id, m.returns_from) if m else (event["permission_id"], event["returns_from_event_id"])
    keep = person_id is not None and status != "rejected"
    # Reviewed as nobody registered: only the face stays, in the list of unrecognised faces.
    keep_face = keep or (status != "rejected" and event["identity_result"] != "no_usable_face")
    conn.execute(
        "update movement_event set person_id = %s, event_type = %s, verification_status = %s, counts = true, permission_id = %s,"
        " returns_from_event_id = %s, snapshot_path = case when %s then snapshot_path end, crop_path = case when %s then crop_path end"
        " where id = %s",
        (person_id, event_type, status, permission_id if event_type == "AUTHORISED_EXIT" else None,
         returns_from if event_type == "CHECK_IN" else None, keep, keep_face, event["id"]))

    restricted = keep and event_type == "RESTRICTED_EXIT"
    same = restricted and person_id == event["person_id"]
    conn.execute("update alert set status = case when alert_type = 'restricted_exit' then 'dismissed' else 'resolved' end,"
                 " resolved_by = %s, resolved_at = now(), note = 'Event reviewed' where event_id = %s and status = 'open'"
                 " and not (%s and alert_type = 'restricted_exit')", (user["id"], event["id"], same))
    if restricted and not conn.execute("select 1 from alert where event_id = %s and alert_type = 'restricted_exit' and person_id = %s",
                                       (event["id"], person_id)).fetchone():
        _alert(conn, "restricted_exit", person_id=person_id, event_id=event["id"], camera_id=event["camera_id"])
    for someone in {event["person_id"], person_id} - {None}:
        end_earlier_days(conn, local(event["ts"]).date(), someone)
        rebuild(conn, someone, local(event["ts"]).date())
    db.audit(conn, user, f"event_{status}", "movement_event", event["id"], note=note,
             before={"person_id": event["person_id"], "event_type": event["event_type"], "status": event["verification_status"]},
             after={"person_id": person_id, "event_type": event_type, "status": status})
    return [event[path] for path, stays in (("snapshot_path", keep), ("crop_path", keep_face)) if not stays]


def close_day(conn, day: date) -> None:
    """The end of a college day: sessions still running are marked for review (spec 7.2)."""
    lock(conn)
    end_earlier_days(conn, day + timedelta(days=1))
    conn.execute("insert into setting (key, value, updated_by) values (%s, %s, 'system')"
                 " on conflict (key) do update set value = excluded.value, updated_at = now()", (CLOSED_DAY, Jsonb(day.isoformat())))

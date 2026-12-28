"""The figures at the top of the dashboard (spec 11.8 and 12.2)."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter

from .. import db, sessions
from ..auth import Viewer

router = APIRouter(prefix="/stats", tags=["dashboard"])


def figures(conn, start: datetime, until: datetime) -> dict:
    """`entries` and `exits` are those of named faculty. Crossings nobody was named for are counted apart, and so
    are people who are not registered, of whom only this number is kept."""
    span = {"a": start, "b": until}
    crossings = conn.execute(
        "select count(*) filter (where person_id is not null and direction = 'IN') as entries,"
        " count(*) filter (where person_id is not null and direction = 'OUT') as exits,"
        " count(distinct person_id) as people_seen,"
        " count(*) filter (where person_id is null and identity_result <> 'not_registered') as unidentified,"
        " count(*) filter (where person_id is null and identity_result = 'not_registered') as not_registered"
        " from movement_event where ts >= %(a)s and ts < %(b)s and verification_status <> 'rejected'", span).fetchone()
    minutes = conn.execute("select count(*) as n, count(*) filter (where status = 'ok') as ok from camera_health"
                           " where minute >= %(a)s and minute < %(b)s", span).fetchone()
    return crossings | {"uptime_pct": round(100 * minutes["ok"] / minutes["n"]) if minutes["n"] else None}


@router.get("/today")
def today(_: Viewer):
    now = datetime.now(timezone.utc)
    start = sessions.bounds(sessions.local(now).date())[0]
    with db.transaction() as conn:
        # Each person counts once, by their last session of the day. "Left" is only what the camera recorded.
        state = conn.execute(
            "select count(*) filter (where status = 'open') as inside, count(*) filter (where status = 'on_break') as on_break,"
            " count(*) filter (where status not in ('open', 'on_break')) as outside from (select distinct on (s.person_id) s.status"
            " from movement_session s join person p on p.id = s.person_id and p.active where s.check_in_at >= %s"
            " order by s.person_id, s.check_in_at desc, s.id desc) last", (start,)).fetchone()
        other = conn.execute(
            "select (select count(*) from person where role = 'faculty' and active) as registered,"
            " (select count(*) from alert where status = 'open') as open_alerts,"
            " (select count(*) from movement_event where verification_status = 'needs_review') as to_review").fetchone()
        return {"day": sessions.local(now).date()} | other | state | figures(conn, start, now)


@router.get("/yesterday")
def yesterday(_: Viewer):
    """Yesterday up to the present time of day, so that the two days can be compared."""
    now = sessions.local(datetime.now(timezone.utc))
    day = now.date() - timedelta(days=1)
    with db.transaction() as conn:
        return {"day": day} | figures(conn, sessions.bounds(day)[0], datetime.combine(day, now.time(), now.tzinfo))

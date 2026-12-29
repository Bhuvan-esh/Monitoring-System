"""Work that happens by the clock: camera and backup watch, end of the day and image clean-up (spec 5.4, 7.2, 16.5 and 17)."""
import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone

from . import db, images, sessions
from .config import settings

log = logging.getLogger("fpf.jobs")
EVERY = 30       # seconds
BACKUP_LATE = timedelta(hours=36)
IDLE = ("not_used", "finished")


def watch_camera(conn, now: datetime, started: datetime) -> None:
    """One alert per outage, and one for each person who may have left unseen meanwhile."""
    limit = timedelta(seconds=settings()["camera"]["offline_after_s"])
    for c in conn.execute("select * from camera where last_heartbeat_at is not null and stream_status <> all(%s) for update", (list(IDLE),)).fetchall():
        reporting = now - c["last_heartbeat_at"] <= limit
        if reporting and c["last_connected_at"] and now - c["last_connected_at"] <= limit:
            conn.execute("update alert set status = 'resolved', resolved_at = now(), note = concat_ws(' ', note, 'The camera is back.')"
                         " where camera_id = %s and alert_type = 'camera_fault' and status = 'open'", (c["id"],))
            continue
        if now - started <= limit or conn.execute(      # give the worker time to report after a restart
                "select 1 from alert where camera_id = %s and alert_type = 'camera_fault' and (%s::timestamptz is null or created_at > %s) limit 1",
                (c["id"], c["last_connected_at"], c["last_connected_at"])).fetchone():
            continue
        note = (c["status_detail"] or "The camera gives no picture.") if reporting else "The vision worker has stopped reporting."
        sessions._alert(conn, "camera_fault", camera_id=c["id"], note=note)
        conn.execute("insert into alert (alert_type, person_id, session_id, camera_id) select 'camera_gap', person_id, id, %s"
                     " from movement_session where status in ('open', 'on_break')", (c["id"],))


def watch_backups(conn, now: datetime, started: datetime) -> None:
    """In production: one alert when there has been no good backup for BACKUP_LATE, until there is one again."""
    if os.environ.get("BACKUPS_EXPECTED") != "true":
        return
    last = conn.execute("select max(at) as at from backup_run where ok").fetchone()["at"]
    if now - (last or started) <= BACKUP_LATE:
        conn.execute("update alert set status = 'resolved', resolved_at = now(), note = concat_ws(' ', note, 'There is a new backup.')"
                     " where alert_type = 'backup_fault' and status = 'open' and %s::timestamptz > created_at", (last,))
    elif not conn.execute("select 1 from alert where alert_type = 'backup_fault' and (%s::timestamptz is null or created_at > %s) limit 1",
                          (last, last)).fetchone():
        failed = conn.execute("select detail from backup_run where not ok and (%s::timestamptz is null or at > %s) order by at desc limit 1",
                              (last, last)).fetchone()
        sessions._alert(conn, "backup_fault", note=failed["detail"] if failed else "The backup service has not reported.")


def end_of_day(conn, now: datetime) -> bool:
    """Close yesterday once every crossing of that day has arrived, or after a fixed wait if the worker is silent."""
    today = sessions.local(now).date()
    yesterday, midnight = today - timedelta(days=1), sessions.bounds(today)[0]
    closed = sessions.closed_day(conn)
    if closed and closed >= yesterday:
        return False
    waited = now - midnight >= timedelta(hours=settings()["movement"]["day_end_wait_h"])
    # A report from a minute after midnight covers crossings the worker was still finishing at midnight.
    waiting = conn.execute("select 1 from camera where last_heartbeat_at is null or last_heartbeat_at < %s or outbox_waiting > 0 limit 1",
                           (midnight + timedelta(minutes=1),)).fetchone()
    if waiting and not waited:
        return False
    sessions.close_day(conn, yesterday)
    return True


def clean_images(conn, now: datetime) -> list[str]:
    """Forget pictures that are past their time. Returns the files to delete once this is saved."""
    limits, names = settings()["retention"], []
    for days, which in ((limits["unrecognised_images_days"], sessions.UNRECOGNISED),
                        (limits["unreviewed_images_days"], f"person_id is null and not {sessions.UNRECOGNISED}"),
                        (limits["images_days"], "person_id is not null")):
        if days is not None:
            names += [n for r in conn.execute(
                f"with old as (select id, snapshot_path, crop_path from movement_event where {which} and ts < %s"
                " and (snapshot_path is not null or crop_path is not null) for update)"
                " update movement_event e set snapshot_path = null, crop_path = null from old where e.id = old.id"
                " returning old.snapshot_path, old.crop_path", (now - timedelta(days=days),)) for n in r.values() if n]
    return names


def remove_strays(conn, now: datetime) -> int:
    """Files that no event names, left behind if the computer stopped at the wrong moment."""
    if not images.folder().is_dir():
        return 0
    old = [p.name for p in images.folder().iterdir() if p.is_file() and p.stat().st_mtime < now.timestamp() - 3600]
    used = {r["n"] for r in conn.execute("select unnest(array[snapshot_path, crop_path]) as n from movement_event"
                                         " where snapshot_path = any(%s) or crop_path = any(%s)", (old, old))}
    strays = [n for n in old if n not in used]
    images.remove(*strays)
    return len(strays)


def run_once(started: datetime) -> None:
    def camera(conn):
        watch_camera(conn, datetime.now(timezone.utc), started)

    def backups(conn):
        watch_backups(conn, datetime.now(timezone.utc), started)

    def day(conn):
        end_of_day(conn, datetime.now(timezone.utc))

    def pictures(conn):
        return clean_images(conn, datetime.now(timezone.utc))

    def strays(conn):
        remove_strays(conn, datetime.now(timezone.utc))
    for job in (camera, backups, day, pictures, strays):
        try:
            with db.transaction() as conn:
                names = job(conn)
            images.remove(*(names or []))
        except Exception:
            log.exception("The %s job failed and will run again", job.__name__)


async def run_forever() -> None:
    started = datetime.now(timezone.utc)
    while True:
        await asyncio.sleep(EVERY)
        await asyncio.to_thread(run_once, started)

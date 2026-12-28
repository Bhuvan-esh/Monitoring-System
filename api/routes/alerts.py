"""Alerts are requests to look at something, not findings of misconduct (spec 11.5 and 16.8)."""
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .. import db
from ..auth import Approver

router = APIRouter(prefix="/alerts", tags=["alerts"])

SELECT = """
select a.id, a.alert_type, a.status, a.created_at, a.person_id, p.name as person_name, p.faculty_id, a.event_id, e.ts as event_ts,
       e.event_type, a.session_id, s.check_in_at, a.camera_id, a.note, u.username as resolved_by, a.resolved_at
from alert a left join person p on p.id = a.person_id left join movement_event e on e.id = a.event_id
left join movement_session s on s.id = a.session_id left join admin_user u on u.id = a.resolved_by
"""


class Resolution(BaseModel):
    status: Literal["resolved", "dismissed"] = "resolved"
    note: str | None = Field(default=None, max_length=1000)


@router.get("")
def list_alerts(_: Approver, status: Literal["open", "resolved", "dismissed"] | None = None, person_id: int | None = None,
                limit: Annotated[int, Query(ge=1, le=500)] = 100, offset: Annotated[int, Query(ge=0)] = 0):
    with db.transaction() as conn:
        return conn.execute(
            SELECT + "where (%(s)s::text is null or a.status = %(s)s) and (%(p)s::bigint is null or a.person_id = %(p)s)"
            " order by a.created_at desc, a.id desc limit %(l)s offset %(o)s",
            {"s": status, "p": person_id, "l": limit, "o": offset}).fetchall()


@router.post("/{alert_id}/resolve")
def resolve(alert_id: int, body: Resolution, user: Approver):
    with db.transaction() as conn:
        alert = conn.execute("select status, alert_type from alert where id = %s for update", (alert_id,)).fetchone()
        if not alert:
            raise HTTPException(404, "No such alert")
        if alert["status"] != "open":
            raise HTTPException(409, f"This alert is already {alert['status']}")
        conn.execute("update alert set status = %s, resolved_by = %s, resolved_at = now(), note = coalesce(%s, note) where id = %s",
                     (body.status, user["id"], body.note, alert_id))
        db.audit(conn, user, f"alert_{body.status}", "alert", alert_id, type=alert["alert_type"], note=body.note)
        return conn.execute(SELECT + "where a.id = %s", (alert_id,)).fetchone()

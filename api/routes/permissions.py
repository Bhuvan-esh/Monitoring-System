"""Approved leave, official duty, other permission and emergencies (spec 6.4 and 11.5)."""
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from .. import db, sessions
from ..auth import Approver

router = APIRouter(prefix="/permissions", tags=["permissions"])

SELECT = """
select m.id, m.person_id, p.faculty_id, p.name as person_name, m.kind, m.starts_at, m.ends_at, m.reason,
       m.approval_status as status, c.username as created_by, m.created_at,
       d.username as decided_by, m.decided_at, m.decision_note
from movement_permission m left join person p on p.id = m.person_id
left join admin_user c on c.id = m.created_by left join admin_user d on d.id = m.decided_by
"""


class NewPermission(BaseModel):
    person_id: int | None = Field(default=None, description="Empty means everyone, for emergencies only")
    kind: Literal["permission", "leave", "official_duty", "emergency"]
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def check(self):
        if self.ends_at <= self.starts_at:
            raise ValueError("The end must be after the start")
        if self.person_id is None and self.kind != "emergency":
            raise ValueError("Only an emergency permission can apply to everyone")
        return self


class Decision(BaseModel):
    decision: Literal["approved", "rejected", "cancelled"]
    note: str | None = Field(default=None, max_length=1000)


def fetch(conn, permission_id: int) -> dict:
    row = conn.execute(SELECT + "where m.id = %s", (permission_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No such permission")
    return row


@router.get("")
def list_permissions(
    _: Approver,
    status: Literal["pending", "approved", "rejected", "cancelled"] | None = None,
    person_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    with db.transaction() as conn:
        return conn.execute(
            SELECT + "where (%(s)s::text is null or m.approval_status = %(s)s) and (%(p)s::bigint is null or m.person_id = %(p)s)"
            " order by m.starts_at desc, m.id desc limit %(l)s offset %(o)s",
            {"s": status, "p": person_id, "l": limit, "o": offset}).fetchall()


@router.post("", status_code=201)
def create_permission(body: NewPermission, user: Approver):
    with db.transaction() as conn:
        if body.person_id is not None and not conn.execute(
                "select 1 from person where id = %s and role = 'faculty' and active", (body.person_id,)).fetchone():
            raise HTTPException(422, "No active faculty member has that id")
        permission_id = conn.execute(
            "insert into movement_permission (person_id, kind, starts_at, ends_at, reason, created_by)"
            " values (%s, %s, %s, %s, %s, %s) returning id",
            (body.person_id, body.kind, body.starts_at, body.ends_at, body.reason, user["id"])).fetchone()["id"]
        db.audit(conn, user, "permission_created", "movement_permission", permission_id, kind=body.kind, person_id=body.person_id)
        return fetch(conn, permission_id)


@router.post("/{permission_id}/decision")
def decide(permission_id: int, body: Decision, user: Approver):
    # A pending request can go any way; an approval can still be cancelled; nothing else reopens.
    allowed_from = ["pending", "approved"] if body.decision == "cancelled" else ["pending"]
    with db.transaction() as conn:
        sessions.lock(conn)      # a crossing sees this decision completely or not at all
        conn.execute("select 1 from movement_permission where id = %s for update", (permission_id,))
        before = fetch(conn, permission_id)
        if before["status"] not in allowed_from:
            raise HTTPException(409, f"This permission is already {before['status']}")
        conn.execute(
            "update movement_permission set approval_status = %s, decided_by = %s, decided_at = now(), decision_note = %s where id = %s",
            (body.decision, user["id"], body.note, permission_id))
        db.audit(conn, user, f"permission_{body.decision}", "movement_permission", permission_id,
                 before=before["status"], note=body.note)
        if body.decision == "approved":
            sessions.approve_late(conn, before, user)
        return fetch(conn, permission_id)

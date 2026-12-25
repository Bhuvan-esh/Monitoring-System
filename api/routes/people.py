"""Faculty records (spec 11.3). Photos and face data come with Phase 2, the timeline with Phase 4.

The fields the dashboard already reads (id, name, role, group, consent, templates, enrolled_at) are kept.
"""
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from psycopg.errors import UniqueViolation
from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from .. import db
from ..auth import Admin, Viewer

router = APIRouter(prefix="/people", tags=["faculty"])

SELECT = """
select p.id, p.faculty_id, p.name, p.role, p.department, p.designation, p.department as "group", p.active,
       p.consent_given as consent, p.consent_at, p.created_at as enrolled_at, count(t.id)::int as templates,
       case when not p.active then 'inactive' when not p.consent_given then 'needs_consent'
            when count(t.id) = 0 then 'needs_photos' else 'registered' end as registration_status
from person p left join face_template t on t.person_id = p.id
where p.role = 'faculty' {where} group by p.id order by p.faculty_id
"""

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Optional = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200),
                     AfterValidator(lambda s: s or None)] | None
# Stored in capitals, so FAC001 and fac001 cannot become two people.
FacultyId = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_/-]{0,31}$")]


class NewPerson(BaseModel):
    faculty_id: FacultyId
    name: Name
    department: Optional = None
    designation: Optional = None
    consent: bool = False


class PersonChange(BaseModel):
    """The faculty ID is permanent, so it is not here."""
    model_config = {"extra": "forbid"}
    name: Name = Field(default=None)
    department: Optional = None
    designation: Optional = None
    active: bool = Field(default=None)
    consent: bool = Field(default=None)


def fetch(conn, person_id: int) -> dict:
    person = conn.execute(SELECT.format(where="and p.id = %s"), (person_id,)).fetchone()
    if not person:
        raise HTTPException(404, "No such faculty member")
    return person


@router.get("")
def list_people(_: Viewer, active: Annotated[bool | None, Query()] = None):
    with db.transaction() as conn:
        return conn.execute(SELECT.format(where="and (%(a)s::boolean is null or p.active = %(a)s)"), {"a": active}).fetchall()


@router.get("/{person_id}")
def get_person(person_id: int, _: Viewer):
    with db.transaction() as conn:
        return fetch(conn, person_id)


@router.post("", status_code=201)
def create_person(body: NewPerson, admin: Admin):
    try:
        with db.transaction() as conn:
            person_id = conn.execute(
                "insert into person (faculty_id, name, role, department, designation, consent_given, consent_at)"
                " values (%s, %s, 'faculty', %s, %s, %s, case when %s then now() end) returning id",
                (body.faculty_id, body.name, body.department, body.designation, body.consent, body.consent)).fetchone()["id"]
            db.audit(conn, admin, "faculty_created", "person", person_id, faculty_id=body.faculty_id, consent=body.consent)
            return fetch(conn, person_id)
    except UniqueViolation:
        raise HTTPException(409, f"Faculty ID {body.faculty_id} is already registered") from None


@router.patch("/{person_id}")
def change_person(person_id: int, body: PersonChange, admin: Admin):
    changes = body.model_dump(exclude_unset=True)
    with db.transaction() as conn:
        conn.execute("select 1 from person where id = %s for update", (person_id,))
        before = fetch(conn, person_id)
        changes = {k: v for k, v in changes.items() if before[k] != v}
        if changes:
            new = before | changes
            conn.execute(
                "update person set name = %s, department = %s, designation = %s, active = %s, consent_given = %s,"
                " consent_at = case when not %s then null when consent_given then consent_at else now() end where id = %s",
                (new["name"], new["department"], new["designation"], new["active"], new["consent"], new["consent"], person_id))
            db.audit(conn, admin, "faculty_changed", "person", person_id,
                     before={k: before[k] for k in changes}, after=changes)
        return fetch(conn, person_id)

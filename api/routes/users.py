"""Dashboard accounts, for administrators (spec 11.2). Accounts are deactivated, never deleted."""
from typing import Literal

from fastapi import APIRouter, HTTPException
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field

from .. import db
from ..auth import Admin, NewPassword, hash_password

router = APIRouter(prefix="/users", tags=["user accounts"])
FIELDS = "id, username, role, active, created_at"
Role = Literal["viewer", "approver", "admin"]


class NewUser(BaseModel):
    username: str = Field(pattern=r"^\s*[A-Za-z0-9][A-Za-z0-9._@-]{1,99}\s*$")
    password: NewPassword
    role: Role


class UserChange(BaseModel):
    role: Role | None = None
    active: bool | None = None


class PasswordReset(BaseModel):
    password: NewPassword


@router.get("")
def list_users(_: Admin):
    with db.transaction() as conn:
        return conn.execute(f"select {FIELDS} from admin_user order by username").fetchall()


@router.post("", status_code=201)
def create_user(body: NewUser, admin: Admin):
    try:
        with db.transaction() as conn:
            user = conn.execute(
                f"insert into admin_user (username, password_hash, role) values (%s, %s, %s) returning {FIELDS}",
                (body.username.strip().lower(), hash_password(body.password), body.role)).fetchone()
            db.audit(conn, admin, "user_created", "admin_user", user["id"], username=user["username"], role=user["role"])
    except UniqueViolation:
        raise HTTPException(409, "That username is taken") from None
    return user


@router.patch("/{user_id}")
def change_user(user_id: int, body: UserChange, admin: Admin):
    with db.transaction() as conn:
        # Locking every active administrator makes two simultaneous changes wait for each other,
        # so they cannot remove the last two administrators together.
        admins = {r["id"] for r in conn.execute(
            "select id from admin_user where role = 'admin' and active order by id for update").fetchall()}
        before = conn.execute(f"select {FIELDS} from admin_user where id = %s for update", (user_id,)).fetchone()
        if not before:
            raise HTTPException(404, "No such user")
        role = body.role if body.role is not None else before["role"]
        active = body.active if body.active is not None else before["active"]
        if admins == {user_id} and not (role == "admin" and active):
            raise HTTPException(409, "This is the last active administrator")
        after = conn.execute(f"update admin_user set role = %s, active = %s where id = %s returning {FIELDS}",
                             (role, active, user_id)).fetchone()
        if not active:
            conn.execute("delete from user_session where admin_user_id = %s", (user_id,))
        db.audit(conn, admin, "user_changed", "admin_user", user_id,
                 before={"role": before["role"], "active": before["active"]}, after={"role": role, "active": active})
    return after


@router.post("/{user_id}/password", status_code=204)
def reset_password(user_id: int, body: PasswordReset, admin: Admin):
    with db.transaction() as conn:
        if not conn.execute("update admin_user set password_hash = %s where id = %s returning id",
                            (hash_password(body.password), user_id)).fetchone():
            raise HTTPException(404, "No such user")
        conn.execute("delete from user_session where admin_user_id = %s", (user_id,))
        db.audit(conn, admin, "password_reset", "admin_user", user_id)

"""Sign in, sign out, who am I, change my own password (spec 11.1)."""
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import db
from ..auth import COOKIE, NO_USER_HASH, NewPassword, Viewer, hash_password, start_session, token_hash, verify_password
from ..config import cookie_secure, settings

router = APIRouter(prefix="/auth", tags=["sign in"])


class Login(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=256)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=256)
    new_password: NewPassword


@router.post("/login")
def login(body: Login, response: Response):
    limits = settings()["auth"]
    username = body.username.strip().lower()
    with db.transaction() as conn:
        # failures since the last successful sign-in, within the lockout period
        failures = conn.execute(
            "select count(*) as n from audit_log where action = 'login_failed' and detail->>'username' = %(u)s"
            " and at > now() - make_interval(mins => %(m)s)"
            " and at > coalesce((select max(at) from audit_log where action = 'login' and actor = %(u)s), '-infinity')",
            {"u": username, "m": limits["lockout_minutes"]}).fetchone()["n"]
        if failures >= limits["max_failed_logins"]:
            raise HTTPException(429, f"Too many failed attempts. Try again in {limits['lockout_minutes']} minutes.")
        user = conn.execute(
            "select id, username, role, password_hash from admin_user where username = %s and active", (username,)).fetchone()
    correct = verify_password(body.password, user["password_hash"] if user else NO_USER_HASH)
    with db.transaction() as conn:
        if user and correct:
            token = start_session(conn, user["id"])
            db.audit(conn, user, "login", "admin_user", user["id"])
        else:
            db.audit(conn, None, "login_failed", "admin_user", username=username)
    if not (user and correct):
        raise HTTPException(401, "Wrong username or password")
    response.set_cookie(COOKIE, token, max_age=limits["session_hours"] * 3600, httponly=True,
                        secure=cookie_secure(), samesite="strict", path="/api")
    return {"username": user["username"], "role": user["role"]}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, user: Viewer):
    with db.transaction() as conn:
        conn.execute("delete from user_session where token_hash = %s", (token_hash(request.cookies[COOKIE]),))
        db.audit(conn, user, "logout", "admin_user", user["id"])
    response.delete_cookie(COOKIE, path="/api", httponly=True, secure=cookie_secure(), samesite="strict")


@router.get("/me")
def me(user: Viewer):
    return {"username": user["username"], "role": user["role"]}


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, request: Request, user: Viewer):
    with db.transaction() as conn:
        stored = conn.execute("select password_hash from admin_user where id = %s for update", (user["id"],)).fetchone()
        if not verify_password(body.current_password, stored["password_hash"]):
            raise HTTPException(400, "The current password is wrong")
        conn.execute("update admin_user set password_hash = %s where id = %s", (hash_password(body.new_password), user["id"]))
        # sign out everywhere else
        conn.execute("delete from user_session where admin_user_id = %s and token_hash <> %s",
                     (user["id"], token_hash(request.cookies[COOKIE])))
        db.audit(conn, user, "password_changed", "admin_user", user["id"])

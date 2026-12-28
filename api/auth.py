"""Passwords, sign-in cookies and roles (spec sections 11.1, 11.2 and 13)."""
import hashlib
import hmac
import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from pydantic import AfterValidator

from . import db
from .config import settings

COOKIE = "fpf_session"
ROLES = {"viewer": 1, "approver": 2, "admin": 3}
_N, _R, _P = 2**14, 8, 5  # OWASP scrypt setting that needs about 16 MB per check


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${_scrypt(password, salt, _N, _R, _P).hex()}"


def verify_password(password: str, stored: str) -> bool:
    _, n, r, p, salt, digest = stored.split("$")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt), int(n), int(r), int(p)), bytes.fromhex(digest))


# Checked when the username does not exist, so a wrong name takes as long as a wrong password.
NO_USER_HASH = hash_password(secrets.token_hex(16))


def check_new_password(password: str) -> str:
    shortest = settings()["auth"]["min_password_length"]
    if len(password) < shortest:
        raise ValueError(f"The password needs at least {shortest} characters")
    if len(password) > 256:
        raise ValueError("The password can have at most 256 characters")
    return password


NewPassword = Annotated[str, AfterValidator(check_new_password)]


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def start_session(conn, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute("delete from user_session where expires_at <= now()")
    conn.execute(
        "insert into user_session (token_hash, admin_user_id, expires_at) values (%s, %s, now() + make_interval(hours => %s))",
        (token_hash(token), user_id, settings()["auth"]["session_hours"]))
    return token


def user_of(token: str | None) -> dict | None:
    """Whose sign-in this is. Read from the database every time, so a role change or deactivation applies at once."""
    if not token:
        return None
    with db.transaction() as conn:
        return conn.execute(
            "select u.id, u.username, u.role from user_session s join admin_user u on u.id = s.admin_user_id"
            " where s.token_hash = %s and s.expires_at > now() and u.active", (token_hash(token),)).fetchone()


def current_user(request: Request) -> dict:
    user = user_of(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "Sign in first")
    return user


def _at_least(role: str):
    def check(user: Annotated[dict, Depends(current_user)]) -> dict:
        if ROLES[user["role"]] < ROLES[role]:
            raise HTTPException(403, f"This needs the {role} role")
        return user
    return check


Viewer = Annotated[dict, Depends(_at_least("viewer"))]
Approver = Annotated[dict, Depends(_at_least("approver"))]
Admin = Annotated[dict, Depends(_at_least("admin"))]

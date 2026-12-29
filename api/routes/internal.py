"""Addresses for the vision worker only, over the private network (spec 11.9). A dashboard sign-in does not open them."""
import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import AfterValidator, AwareDatetime, Base64Bytes, BaseModel, Field

from .. import db, sessions
from ..config import settings
from ..identify import identify, unit
from .settings import current


def from_worker(x_worker_secret: Annotated[str, Header()] = "") -> None:
    secret = os.environ.get("WORKER_SECRET", "")
    if len(secret) < 32 or not hmac.compare_digest(x_worker_secret.encode(), secret.encode()):
        raise HTTPException(401, "Wrong worker secret")


router = APIRouter(prefix="/internal", tags=["vision worker"], dependencies=[Depends(from_worker)])

Light = Literal["BRIGHT", "DIM", "DARK"]


def _jpeg(picture: bytes) -> bytes:
    if not picture.startswith(b"\xff\xd8\xff"):
        raise ValueError("This is not a JPEG picture")
    return picture


Jpeg = Annotated[Base64Bytes, Field(max_length=8_000_000), AfterValidator(_jpeg)]


class SeenFace(BaseModel):
    embedding: Annotated[list[float], AfterValidator(unit)]
    face_px: int
    sharpness: float
    light: Light
    crop: Jpeg | None = None


class Crossing(BaseModel):
    key: str = Field(pattern=r"^[0-9a-f]{32}$")
    camera_id: int
    at: AwareDatetime
    direction: Literal["IN", "OUT"]
    rule: Literal["door_line"]
    track_id: int = Field(ge=0, lt=2**31)
    together_with: list[Annotated[int, Field(ge=0, lt=2**31)]] = Field(default=[], max_length=200)
    light: Light
    model_version: str = Field(min_length=1, max_length=100)
    faces: list[SeenFace] = Field(max_length=3)
    snapshot: Jpeg | None = None


class Seen(BaseModel):
    embedding: Annotated[list[float], AfterValidator(unit)]
    model_version: str = Field(min_length=1, max_length=100)


class Heartbeat(BaseModel):
    camera_id: int
    stream: Literal["connecting", "online", "offline", "login_refused", "not_used", "finished"]
    detail: str | None = Field(default=None, max_length=300)
    light: Light | None = None
    width: int | None = Field(default=None, ge=1, le=20000)
    height: int | None = Field(default=None, ge=1, le=20000)
    frames_ok: int = Field(default=0, ge=0, description="Frames analysed since the last report")
    frames_bad: int = Field(default=0, ge=0, description="Frames that could not be analysed since the last report")
    outbox_waiting: int = Field(default=0, ge=0)
    outbox_failed: int = Field(default=0, ge=0)


def _version(conn) -> tuple[str, dict]:
    merged = current(conn)
    config = {key: merged[key] for key in ("capture", "light", "detect", "track", "faces", "movement")}
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:16], config


@router.get("/config")
def worker_config():
    """What the worker needs, with a version that changes whenever any of it does."""
    with db.transaction() as conn:
        version, config = _version(conn)
        camera = conn.execute("select min(id) as id from camera").fetchone()["id"]
    return {"version": version, "camera_id": camera, "settings": config}


@router.post("/crossings")
def receive_crossing(body: Crossing):
    """Success means the crossing is stored for good and the worker may delete its copy."""
    if body.at > datetime.now(timezone.utc) + timedelta(minutes=10):
        raise HTTPException(422, "This crossing is in the future. Check the computer's clock")
    with db.transaction() as conn:
        if not conn.execute("select 1 from camera where id = %s", (body.camera_id,)).fetchone():
            raise HTTPException(422, "No camera has that id")
    return sessions.record(body)


@router.post("/identify")
def name_for_live_view(body: Seen):
    """A name to write beside a person in the live picture. Stores nothing and never makes a movement event."""
    with db.transaction() as conn:
        conn.execute("set transaction read only")
        who = identify(conn, [body.embedding], body.model_version)
        person = conn.execute("select name from person where id = %s", (who.person_id,)).fetchone()
    return {"result": who.result, "person_id": who.person_id, "name": person and person["name"], "score": who.score}


@router.post("/heartbeat")
def heartbeat(body: Heartbeat):
    """The worker's report. The reply names the current settings, so the worker knows when to ask for them again."""
    with db.transaction() as conn:
        camera = conn.execute("select outbox_failed from camera where id = %s for update", (body.camera_id,)).fetchone()
        if not camera:
            raise HTTPException(422, "No camera has that id")
        conn.execute(
            "update camera set last_heartbeat_at = now(), stream_status = %s, status_detail = %s, outbox_waiting = %s, outbox_failed = %s,"
            " last_connected_at = case when %s then now() else last_connected_at end,"
            " width = coalesce(%s, width), height = coalesce(%s, height) where id = %s",
            (body.stream, body.detail, body.outbox_waiting, body.outbox_failed, body.stream == "online",
             body.width, body.height, body.camera_id))
        if body.stream not in ("not_used", "finished"):
            status = "fault" if body.stream != "online" else "dark" if body.light == "DARK" else "ok"
            conn.execute(
                "insert into camera_health (camera_id, minute, status, light, frames_ok, frames_bad)"
                " values (%s, date_trunc('minute', now()), %s, %s, %s, %s) on conflict (camera_id, minute) do update set"
                " status = case when 'fault' in (camera_health.status, excluded.status) then 'fault' else excluded.status end,"
                " light = coalesce(excluded.light, camera_health.light), frames_ok = camera_health.frames_ok + excluded.frames_ok,"
                " frames_bad = camera_health.frames_bad + excluded.frames_bad",
                (body.camera_id, status, body.light, body.frames_ok, body.frames_bad))
        if body.outbox_failed > camera["outbox_failed"]:
            sessions._alert(conn, "crossing_refused", camera_id=body.camera_id,
                            note=f"{body.outbox_failed} crossings could not be stored. They are kept on the worker.")
        return {"config_version": _version(conn)[0]}


def ensure_camera() -> None:
    """The one gate and its camera (spec 9.2). Changing their names in the database is fine."""
    with db.transaction() as conn:
        conn.execute("lock table camera in share row exclusive mode")
        if not conn.execute("select 1 from camera limit 1").fetchone():
            gate = settings()["camera"]
            conn.execute("insert into room (name) values (%s) on conflict do nothing", (gate["location"],))
            conn.execute("insert into camera (room_id, name, location) select id, %s, name from room where name = %s", (gate["name"], gate["location"]))

"""Settings for the dashboard, the gate line, and what the vision worker needs to know (spec 5.2, 11.6 and 11.9).
Defaults come from config/settings.yaml. The gate line is stored in the setting table."""
import hashlib
import hmac
import json
import math
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .. import db
from ..auth import Admin, Viewer
from ..config import settings

router = APIRouter(prefix="/settings", tags=["settings"])
internal = APIRouter(prefix="/internal", tags=["vision worker"])

Share = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class DoorLine(BaseModel):
    """The two ends of the line on the ground, as shares of the picture's width and height."""
    model_config = ConfigDict(extra="forbid")
    x1: Share
    y1: Share
    x2: Share
    y2: Share
    inward: Literal[1, -1]

    @model_validator(mode="after")
    def check_length(self):
        if math.hypot(self.x2 - self.x1, self.y2 - self.y1) < 0.05:
            raise ValueError("The line is too short. Draw it across the whole gate")
        return self


class Movement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["door_line"] = "door_line"    # sent by the dashboard; there is no other rule
    door_line: DoorLine | None


def current(conn) -> dict:
    """All settings, with the stored gate line in place."""
    stored = conn.execute("select value from setting where key = 'movement.door_line'").fetchone()
    merged = dict(settings())
    if stored:
        merged["movement"] = merged["movement"] | {"door_line": stored["value"]}
    return merged


@router.get("")
def get_settings(_: Viewer):
    with db.transaction() as conn:
        return current(conn)


@router.put("/movement")
def set_movement(body: Movement, admin: Admin):
    """Set the gate line, or null to stop counting crossings."""
    line = body.door_line and body.door_line.model_dump()
    with db.transaction() as conn:
        conn.execute("lock table setting in share row exclusive mode")
        before = current(conn)["movement"]["door_line"]
        if line != before:
            conn.execute(
                "insert into setting (key, value, updated_by) values ('movement.door_line', %s, %s)"
                " on conflict (key) do update set value = excluded.value, updated_by = excluded.updated_by, updated_at = now()",
                (Jsonb(line), admin["username"]))
            db.audit(conn, admin, "gate_line_changed", "setting", None, before=before, after=line)
        return current(conn)["movement"]


def from_worker(x_worker_secret: Annotated[str, Header()] = "") -> None:
    secret = os.environ.get("WORKER_SECRET", "")
    if len(secret) < 32 or not hmac.compare_digest(x_worker_secret.encode(), secret.encode()):
        raise HTTPException(401, "Wrong worker secret")


@internal.get("/config", dependencies=[Depends(from_worker)])
def worker_config():
    """What the worker needs, with a version that changes whenever any of it does."""
    with db.transaction() as conn:
        merged = current(conn)
    config = {key: merged[key] for key in ("capture", "light", "detect", "track", "faces", "movement")}
    version = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:16]
    return {"version": version, "settings": config}

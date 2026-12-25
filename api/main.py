"""FastAPI service. All paths are under /api; interactive documentation is at /api/docs.

Working (Phase 1): /health, /auth, /users, /people, /schedule, /permissions.

Still to build, in the phase named by docs/build-specification.md. The dashboard (web/js/api.js) expects:
  GET  /cameras                   [{id, name, room, brand, resolution, fps, transport, status,
                                    rtsp_masked, stream: {type, url}, tracks_ws}]
                                  stream.type from settings live.playback: mjpeg -> url /api/live/{id}.mjpg,
                                  webrtc / hls -> the MediaMTX URLs. Never send the real RTSP URL.
  POST /cameras/{id}/test         open CAMERA_RTSP_URL server-side -> {ok, reason?, width, height, fps, codec}
  GET  /live/{id}.mjpg            sub stream re-encoded as MJPEG, boxes drawn in
  WS   /live/{id}/tracks          live boxes for HLS/WebRTC: {w, h, light, tracks: [{id, x, y, w, h, name, score}]}
  GET  /camera/health?minutes=N   per-minute status
  POST /camera/snapshot           one frame, for enrolment
  GET  /events?day=today          movement_event rows
  GET  /sightings?day=today       sighting rows
  GET  /sessions?day=today        today's sessions
  GET  /stats/yesterday           comparison figures for the overview
  POST /people/{id}/faces         enrolment photos
  POST /enrol/check               face found, size, sharpness, look-alike for one photo
  GET  /settings                  config/settings.yaml merged with the setting table
  PUT  /settings/movement         door line, written to setting + audit_log
"""
import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import db
from .config import settings
from .migrate import migrate
from .routes import auth, people, permissions, schedule, users

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings()
    migrate()
    db.open_pool()
    yield
    db.close_pool()


app = FastAPI(title="Faculty Movement Monitoring", lifespan=lifespan,
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
router = APIRouter(prefix="/api")
for module in (auth, users, people, schedule, permissions):
    router.include_router(module.router)


@router.get("/health", tags=["system"])
def health():
    with db.transaction() as conn:
        conn.execute("select 1")
    return {"status": "ok"}


app.include_router(router)


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, err: RequestValidationError):
    """FastAPI's default repeats the input in the reply, which could echo a password."""
    problems = [{"loc": e["loc"], "msg": e["msg"].removeprefix("Value error, ")} for e in err.errors()]
    return JSONResponse({"detail": jsonable_encoder(problems)}, 422)

"""FastAPI service. All paths are under /api; interactive documentation is at /api/docs.

Working: /health, /auth, /users, /people, /schedule, /permissions (Phase 1), /people/{id}/faces, /enrol/check (Phase 2), /settings (Phase 3),
/events, /movement-sessions, /people/{id}/timeline, /alerts and the worker's /internal addresses (Phase 4).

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
  GET  /sightings?day=today       sighting rows
  GET  /sessions?day=today        today's sessions
  GET  /stats/yesterday           comparison figures for the overview
"""
import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from . import db, jobs
from .config import settings
from .migrate import migrate
from .routes import alerts, auth, events, faces, internal, people, permissions, schedule, users
from .routes import settings as settings_routes

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings()
    migrate()
    db.open_pool()
    internal.ensure_camera()
    clock = asyncio.create_task(jobs.run_forever())
    yield
    clock.cancel()
    db.close_pool()


app = FastAPI(title="Faculty Movement Monitoring", lifespan=lifespan,
              docs_url="/api/docs", redoc_url=None, openapi_url="/api/openapi.json")
router = APIRouter(prefix="/api")
for module in (auth, users, people, faces, schedule, permissions, settings_routes, events, alerts):
    router.include_router(module.router)


@router.get("/health", tags=["system"])
def health():
    with db.transaction() as conn:
        conn.execute("select 1")
    return {"status": "ok"}


app.include_router(router)
app.include_router(internal.router)


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, err: RequestValidationError):
    """FastAPI's default repeats the input in the reply, which could echo a password."""
    problems = [{"loc": e["loc"], "msg": e["msg"].removeprefix("Value error, ")} for e in err.errors()]
    return JSONResponse({"detail": jsonable_encoder(problems)}, 422)

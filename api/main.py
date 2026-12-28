"""FastAPI service. All paths are under /api; interactive documentation is at /api/docs.

Working: /health, /auth, /users, /people, /schedule, /permissions (Phase 1), /people/{id}/faces, /enrol/check (Phase 2), /settings (Phase 3),
/events, /movement-sessions, /people/{id}/timeline, /alerts, the worker's /internal addresses (Phase 4),
/stats, /sightings, /cameras, /camera and /live (Phase 5), /backups (Phase 6). Everything else is the dashboard itself, from
web/; in production the web server delivers that (services/web).
"""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from services import logs

from . import db, jobs
from .config import settings
from .migrate import migrate
from .routes import alerts, auth, backups, camera, events, faces, internal, people, permissions, schedule, stats, users
from .routes import settings as settings_routes

logs.start("api")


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
for module in (auth, users, people, faces, schedule, permissions, settings_routes, events, alerts, stats, camera, backups):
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


class Dashboard(StaticFiles):
    """The pages in web/, from the same address as the API, so that the sign-in cookie also works for live video.
    The browser is told to load nothing from the internet."""
    HEADERS = {
        "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self' blob:;"
        " worker-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none';"
        # stream programs on this computer (scripts/live_view.py, MediaMTX)
        " connect-src 'self' http://127.0.0.1:8888 http://127.0.0.1:8889 http://127.0.0.1:8890",
        "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache"}

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers.update(self.HEADERS)
        return response


app.mount("/", Dashboard(directory=Path(__file__).resolve().parent.parent / "web", html=True), name="dashboard")

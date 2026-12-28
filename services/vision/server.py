"""The vision worker's internal address, for the backend only (spec 11.9). It has no database access and
opens no port on the computer. Every call needs the shared WORKER_SECRET.

It also runs the camera pipeline (worker.py) in the background.

    POST /embed    one photo as the request body -> quality checks and, if it passes, its embedding
"""
import hmac
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from . import count_crossings, enrol_photo, worker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
ROOT = Path(__file__).resolve().parent.parent.parent
MAX_PHOTO = 10 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    if len(os.environ.get("WORKER_SECRET", "")) < 32:
        raise RuntimeError("Set WORKER_SECRET to at least 32 characters")
    app.state.settings = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    app.state.models = await run_in_threadpool(enrol_photo.load, app.state.settings)
    faces = app.state.models
    app.state.worker = worker.from_environment(lambda settings, line: count_crossings.build(settings, line, faces))
    app.state.worker.start()
    yield
    await run_in_threadpool(app.state.worker.stop)


app = FastAPI(title="Vision worker", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def from_backend(x_worker_secret: Annotated[str, Header()] = ""):
    if not hmac.compare_digest(x_worker_secret.encode(), os.environ["WORKER_SECRET"].encode()):
        raise HTTPException(401, "Wrong worker secret")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/embed", dependencies=[Depends(from_backend)])
async def embed(request: Request):
    photo = bytearray()
    async for part in request.stream():
        photo += part
        if len(photo) > MAX_PHOTO:
            raise HTTPException(413, "The photo is larger than 10 MB")
    return await run_in_threadpool(enrol_photo.check, bytes(photo), *app.state.models, app.state.settings)

"""The vision worker's internal address, for the backend only (spec 11.9). It has no database access and
opens no port on the computer. Every call needs the shared WORKER_SECRET.

It also runs the camera pipeline (worker.py) in the background.

    POST /embed            one photo as the request body -> quality checks and, if it passes, its embedding
    POST /camera/test      can the camera be reached? -> {ok, reason?, width?, height?, fps?, codec?, note?}
    POST /camera/snapshot  the newest full-size picture
    GET  /live.mjpg        the analysed pictures, one after the other, without boxes
    WS   /tracks           the boxes and names for them
"""
import asyncio
import hmac
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import cv2
import yaml
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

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


def _is_backend(secret: str) -> bool:
    return hmac.compare_digest(secret.encode(), os.environ["WORKER_SECRET"].encode())


def from_backend(x_worker_secret: Annotated[str, Header()] = ""):
    if not _is_backend(x_worker_secret):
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


def _picture():
    shown = app.state.worker.live_view.fresh()
    if not shown:
        raise HTTPException(409, app.state.worker.why_no_picture())
    return shown


@app.post("/camera/test", dependencies=[Depends(from_backend)])
def test_camera():
    return app.state.worker.test_camera(dict(os.environ))


@app.post("/camera/snapshot", dependencies=[Depends(from_backend)])
def snapshot():
    return Response(cv2.imencode(".jpg", _picture().image, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes(), media_type="image/jpeg")


@app.get("/live.mjpg", dependencies=[Depends(from_backend)])
async def live():
    _picture()
    view = app.state.worker.live_view

    async def parts():
        async for shown in view.new_pictures():
            jpeg = await run_in_threadpool(view.jpeg, shown)
            yield b"--picture\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%s\r\n" % (len(jpeg), jpeg)
    return StreamingResponse(parts(), media_type="multipart/x-mixed-replace; boundary=picture")


@app.websocket("/tracks")
async def tracks(socket: WebSocket):
    if not _is_backend(socket.headers.get("x-worker-secret", "")):
        await socket.close(1008)
        return
    await socket.accept()
    view = app.state.worker.live_view
    try:
        async for shown in view.new_pictures():
            await socket.send_json(view.people(shown))
        await socket.close()
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass                    # the backend has left, or this program is stopping

"""The camera: its state, a connection test, a still picture and the live view (spec 11.7).

The live picture and the boxes come from the vision worker over the private network. The browser never sees the
worker, the camera's address or its login."""
import asyncio
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from .. import db, worker
from ..auth import COOKIE, ROLES, Admin, Viewer, user_of
from ..config import settings

router = APIRouter(tags=["camera"])
CHECK_AGAIN = 15       # seconds; a live view ends this soon after its user is signed out
MOST_VIEWERS = 10
_viewers: set[object] = set()
GONE = (OSError, WebSocketException, WebSocketDisconnect, RuntimeError)      # one of the two sides has left


def _state(camera: dict, now: datetime) -> str:
    if not camera["last_heartbeat_at"] or now - camera["last_heartbeat_at"] > timedelta(seconds=settings()["camera"]["offline_after_s"]):
        return "worker_silent"
    return {"online": "online", "not_used": "switched_off", "finished": "finished"}.get(camera["stream_status"], "offline")


@router.get("/cameras")
def list_cameras(user: Viewer):
    live, now = settings()["live"], datetime.now(timezone.utc)
    with db.transaction() as conn:
        rows = conn.execute(
            "select c.*, r.name as room, h.frames_ok, h.light from camera c join room r on r.id = c.room_id left join lateral"
            " (select frames_ok, light from camera_health where camera_id = c.id and minute >= date_trunc('minute', now()) - interval '1 minute'"
            " and minute < date_trunc('minute', now())) h on true order by c.id").fetchall()
    shown = []
    for c in rows:
        address = {"mjpeg": f"/api/live/{c['id']}.mjpg", "webrtc": live["webrtc_url"], "hls": live["hls_url"]}[live["playback"]]
        shown.append({
            "id": c["id"], "name": c["name"], "room": c["room"], "brand": c["brand"] or settings()["camera"]["brand"],
            "width": c["width"], "height": c["height"],
            "analysed_fps": round(c["frames_ok"] / 60, 1) if c["frames_ok"] is not None else None, "light": c["light"],
            "transport": f"RTSP over {settings()['capture']['transport'].upper()}", "status": _state(c, now),
            # The reason can contain the camera's address.
            "detail": c["status_detail"] if user["role"] == "admin" else None,
            "last_heartbeat_at": c["last_heartbeat_at"], "last_connected_at": c["last_connected_at"],
            "crossings_waiting": c["outbox_waiting"], "crossings_failed": c["outbox_failed"],
            "stream": {"type": live["playback"], "url": address}, "tracks_ws": f"/api/live/{c['id']}/tracks"})
    return shown


@router.get("/camera/health")
def health(_: Viewer, minutes: Annotated[int, Query(ge=1, le=1440)] = 180):
    """One row for every minute, oldest first. `status` is "none" where the worker did not report."""
    with db.transaction() as conn:
        return conn.execute(
            "select m as ts, coalesce(h.status, 'none') as status, h.light, coalesce(h.frames_ok, 0) as frames_ok,"
            " coalesce(h.frames_bad, 0) as frames_bad from generate_series(date_trunc('minute', now()) - make_interval(mins => %s),"
            " date_trunc('minute', now()) - interval '1 minute', interval '1 minute') m"
            " left join camera_health h on h.minute = m and h.camera_id = (select min(id) from camera) order by m", (minutes,)).fetchall()


def _exists(camera_id: int) -> None:
    with db.transaction() as conn:
        if not conn.execute("select 1 from camera where id = %s", (camera_id,)).fetchone():
            raise HTTPException(404, "No such camera")


@router.post("/cameras/{camera_id}/test")
def test_camera(camera_id: int, _: Admin):
    """Can the camera be reached? A refused login is never tried again, because the camera can lock the account."""
    _exists(camera_id)
    return worker.test_camera()


@router.post("/camera/snapshot")
def still(admin: Admin):
    """One picture from the running camera, for enrolling a face. It is not stored."""
    picture = worker.snapshot()
    with db.transaction() as conn:
        db.audit(conn, admin, "camera_snapshot", "camera")
    return Response(picture, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


async def _still_signed_in(token: str | None) -> bool:
    return await run_in_threadpool(user_of, token) is not None


@router.get("/live/{camera_id}.mjpg")
async def live(camera_id: int, request: Request, _: Viewer):
    await run_in_threadpool(_exists, camera_id)
    if len(_viewers) >= MOST_VIEWERS:
        raise HTTPException(503, "Too many people are watching at the moment")
    client = httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(10, read=20))
    try:
        reply = await client.send(client.build_request("GET", worker.address("/live.mjpg"), headers=worker.secret()), stream=True)
        if reply.status_code != 200:
            await reply.aread()
            raise HTTPException(503, worker.reason(reply.content))
    except httpx.HTTPError:
        await client.aclose()
        raise HTTPException(503, worker.NOT_RUNNING) from None
    except HTTPException:
        await client.aclose()
        raise

    async def pictures():
        me, checked = object(), time.monotonic()
        _viewers.add(me)
        try:
            async for part in reply.aiter_raw():
                if time.monotonic() - checked > CHECK_AGAIN:
                    if not await _still_signed_in(request.cookies.get(COOKIE)):
                        return
                    checked = time.monotonic()
                yield part
        except httpx.HTTPError:
            return              # the worker stopped; the browser connects again
        finally:
            _viewers.discard(me)
            await reply.aclose()
            await client.aclose()
    return StreamingResponse(pictures(), media_type=reply.headers["content-type"], headers={"Cache-Control": "no-store"})


@router.websocket("/live/{camera_id}/tracks")
async def tracks(socket: WebSocket, camera_id: int):
    """The people in the picture, a few times per second: {w, h, light, tracks: [{id, x, y, w, h, name, person_id, score}]}."""
    token, origin = socket.cookies.get(COOKIE), socket.headers.get("origin")
    user = await run_in_threadpool(user_of, token)
    # Browsers send cookies with a WebSocket from any page on this computer, so the page is checked too.
    if not user or ROLES[user["role"]] < ROLES["viewer"] or (origin and urlsplit(origin).netloc != socket.headers.get("host")):
        await socket.close(1008)
        return
    await socket.accept()

    async def forward():
        async with connect(worker.address("/tracks").replace("http", "ws", 1), additional_headers=worker.secret(), proxy=None) as source:
            async for message in source:
                await socket.send_text(message)

    async def until_signed_out():
        while await _still_signed_in(token):
            await asyncio.sleep(CHECK_AGAIN)

    async def until_closed():
        while (await socket.receive())["type"] != "websocket.disconnect":
            pass
    jobs = [asyncio.create_task(job()) for job in (forward, until_signed_out, until_closed)]
    try:
        await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for job in jobs:
            job.cancel()
        results = await asyncio.gather(*jobs, return_exceptions=True)
        for r in results:
            if isinstance(r, Exception) and not isinstance(r, GONE):
                raise r
        try:
            await socket.close(1011)
        except GONE:
            pass                # the browser closed it first

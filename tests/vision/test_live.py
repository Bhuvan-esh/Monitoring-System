"""The live view and the camera test. Noise pictures and made-up tracks, no pictures of people."""
import asyncio
import json
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from services.capture.source import CameraError, LoginRefused
from services.vision import live, server, worker
from services.vision.select_best import SeenFace
from tests.vision.test_worker import PICTURE, Backend, make, wait_for

SECRET = {"X-Worker-Secret": "s" * 32}


def track(number, x=10, quality=None, at=1.0):
    faces = [SeenFace(np.full((112, 112, 3), number, np.uint8), 90, 100, "BRIGHT", quality, at)] if quality else []
    return SimpleNamespace(id=number, box=np.array([x, 20.0, x + 30, 100.0]), data={"faces": faces} if faces else {})


class Embedder:
    @staticmethod
    def embed(aligned):
        return np.array([float(aligned[0, 0, 0])])


def view(names):
    asked = []

    def identify(embedding, _version):
        asked.append(int(embedding[0]))
        name, score = names.get(int(embedding[0]), (None, 0.1))
        return {"result": "matched" if name else "not_registered", "person_id": len(name) if name else None, "name": name, "score": score}
    return live.LiveView(identify), asked


def named(v):
    return [(t["id"], t["name"]) for t in v.people(v.shown)["tracks"]]


def test_boxes_and_names():
    v, asked = view({1: ("Asha", 0.8)})
    v.show(PICTURE, "DIM", [track(1, quality=.5), track(2, quality=.5), track(3)])
    while v.name_one(Embedder):
        pass
    assert asked == [1, 2] and named(v) == [(1, "Asha"), (2, None), (3, None)]
    assert [t["unrecognised"] for t in v.people(v.shown)["tracks"]] == [False, True, False]     # the third was not seen yet
    message = v.people(v.shown)
    json.dumps(message)
    assert (message["w"], message["h"], message["light"]) == (320, 180, "DIM")
    assert {k: message["tracks"][0][k] for k in "xywh"} == {"x": 10, "y": 20, "w": 30, "h": 80}


def test_the_reason_for_a_missing_name():
    v, _ = view({})
    v._identify = lambda *_: {"result": "low_confidence", "person_id": None, "name": None, "score": 0.4}
    small, unsure = track(1), track(2, quality=.5)
    small.data |= {"no_face": "small", "face_px": 41}
    v.show(PICTURE, "BRIGHT", [small, unsure, track(3)])
    v.name_one(Embedder)
    assert [(t["why"], t["face_px"]) for t in v.people(v.shown)["tracks"]] == [("small", 41), ("uncertain", None), (None, None)]


def test_one_name_is_written_beside_one_person_only():
    v, _ = view({1: ("Asha", 0.5), 2: ("Asha", 0.8)})
    v.show(PICTURE, "BRIGHT", [track(1, quality=.5), track(2, quality=.5)])
    while v.name_one(Embedder):
        pass
    assert named(v) == [(1, None), (2, "Asha")]


def test_a_nameless_person_is_looked_up_again_only_with_a_newer_face(monkeypatch):
    v, asked = view({})
    monkeypatch.setattr(live, "NAME_AGAIN_AFTER", 0)
    v.show(PICTURE, "BRIGHT", [track(1, quality=.5)])
    assert v.name_one(Embedder) and not v.name_one(Embedder)
    v.show(PICTURE, "BRIGHT", [track(1, quality=.6, at=2.0)])
    assert v.name_one(Embedder) and asked == [1, 1]
    v.show(PICTURE, "BRIGHT", [])
    v.name_one(Embedder)
    assert not v._asked and not v._names and not v._results


def test_large_pictures_are_made_smaller_and_prepared_once():
    v, _ = view({})
    v.show(np.zeros((1080, 1920, 3), np.uint8), "BRIGHT", [])
    first = v.jpeg(v.shown)
    assert v.jpeg(v.shown) is first
    assert cv2.imdecode(np.frombuffer(first, np.uint8), cv2.IMREAD_COLOR).shape == (540, 960, 3)


def test_the_picture_ends_when_the_camera_falls_silent(monkeypatch):
    monkeypatch.setattr(live, "STALE_AFTER", 0.2)
    v, _ = view({})
    v.show(PICTURE, "BRIGHT", [])

    async def watch():
        return [s.number async for s in v.new_pictures()]
    assert asyncio.run(asyncio.wait_for(watch(), 3)) == [1] and v.watchers == 0


def test_names_are_looked_up_only_while_somebody_watches(tmp_path):
    backend = Backend()
    backend.asked = []
    backend.identify = lambda *face: backend.asked.append(face) or {"result": "matched", "person_id": 1, "name": "Asha", "score": 0.7}
    w, _ = make(backend, tmp_path)
    w.start()
    wait_for(lambda: w.live_view.fresh() and w.live_view.fresh().boxes)
    show = w.live_view.show
    w.live_view.show = lambda image, light, tracks: show(image, light, [track(5, quality=.5)])
    wait_for(lambda: w.live_view.shown.boxes[0][0] == 5)
    w._stop.wait(0.5)
    assert backend.asked == []
    w.live_view.watchers = 1
    wait_for(lambda: named(w.live_view) == [(5, "Asha")])
    w.stop()
    assert w.failure is None


# --- the addresses

@pytest.fixture
def running(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKER_SECRET", SECRET["X-Worker-Secret"])
    w, camera = make(Backend(), tmp_path)
    server.app.state.worker = w
    yield w, camera, TestClient(server.app)       # without "with": the real start-up would load the models
    if w._threads[0].ident:
        w.stop()


def test_addresses_need_the_secret_and_say_why_there_is_no_picture(running):
    w, _, client = running
    w.stream = "not_used"
    assert client.get("/live.mjpg").status_code == client.post("/camera/test").status_code == client.post("/camera/snapshot").status_code == 401
    for reply in (client.get("/live.mjpg", headers=SECRET), client.post("/camera/snapshot", headers=SECRET)):
        assert reply.status_code == 409 and "switched off" in reply.json()["detail"]
    with pytest.raises(Exception), client.websocket_connect("/tracks"):
        pass


def test_still_picture_and_stream(running, monkeypatch):
    w, camera, client = running
    monkeypatch.setattr(live, "STALE_AFTER", 0.5)
    w.start()
    wait_for(w.live_view.fresh)
    still = client.post("/camera/snapshot", headers=SECRET)
    assert cv2.imdecode(np.frombuffer(still.content, np.uint8), cv2.IMREAD_COLOR).shape == PICTURE.shape
    assert client.post("/camera/test", headers=SECRET).json() == {"ok": True, "width": 320, "height": 180, "note": "The camera is running."}
    with client.websocket_connect("/tracks", headers=SECRET) as ws:
        assert ws.receive_json()["w"] == 320
    camera.status = "offline"
    body = client.get("/live.mjpg", headers=SECRET)      # ends because the camera fell silent
    head, rest = body.content.split(b"\r\n\r\n", 1)
    size = int(head.rsplit(b": ", 1)[1])
    assert head.startswith(b"--picture") and rest[:2] == b"\xff\xd8" and rest[size:size + 2] == b"\r\n"


def test_a_refused_login_is_tried_once_only(tmp_path, monkeypatch):
    tries = []

    def refuse(_):
        tries.append(1)
        raise LoginRefused("The camera refused the username or password.")
    monkeypatch.setattr(worker, "probe", refuse)
    w, _ = make(Backend(), tmp_path, None)
    env = {"CAMERA_SOURCE": "rtsp://192.0.2.1:554/", "CAMERA_USERNAME": "a", "CAMERA_PASSWORD": "hidden"}
    answers = [w.test_camera(env) for _ in range(3)]
    assert len(tries) == 1 and not any(a["ok"] for a in answers) and "hidden" not in json.dumps(answers)
    # The same when the running stream was refused.
    w, _ = make(Backend(), tmp_path / "b")
    w.stream = "login_refused"
    assert "not tried again" in w.test_camera(env)["reason"] and len(tries) == 1


def test_the_test_names_what_is_wrong_and_opens_no_second_stream(tmp_path, monkeypatch):
    w, _ = make(Backend(), tmp_path, None)
    assert "CAMERA_SOURCE is empty" in w.test_camera({})["reason"]

    def away(_):
        raise CameraError("No answer from 192.0.2.1.")
    monkeypatch.setattr(worker, "probe", away)
    assert w.test_camera({"CAMERA_SOURCE": "rtsp://192.0.2.1:554/"})["reason"] == "No answer from 192.0.2.1."
    w, _ = make(Backend(), tmp_path / "b")
    w.stream, w.detail = "offline", "The camera stopped sending pictures."
    monkeypatch.setattr(worker, "probe", None)            # would fail if it were called
    assert w.test_camera({})["reason"] == "The camera stopped sending pictures."

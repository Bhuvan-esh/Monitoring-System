"""The running worker with a stand-in backend and drawn or made-up input: settings, sending, reports and restarts."""
import json
import threading
import time
from datetime import datetime, timezone

import cv2
import numpy as np
import pytest

from services.capture.capture import Frame
from services.capture.source import Source
from services.vision import main, outbox, worker
from tests.vision.test_movement import SETTINGS, Embed, People, person

LINE = {"x1": 0.0, "y1": 0.5, "x2": 1.0, "y2": 0.5, "inward": 1}
CAMERA = Source("rtsp://192.0.2.1/", "admin", "hidden")
PICTURE = np.random.default_rng(3).integers(0, 256, (180, 320, 3), np.uint8)


def config(version="1", line=LINE):
    return {"version": version, "camera_id": 7, "settings": SETTINGS | {
        "movement": SETTINGS["movement"] | {"door_line": line, "faces_after_s": 0.1}, "capture": {"process_fps": 50}}}


class Backend:
    def __init__(self):
        self.now, self.up, self.sent, self.reports = config(), True, [], []

    def _check(self):
        if not self.up:
            raise ConnectionRefusedError("down")

    def config(self):
        self._check()
        return json.loads(json.dumps(self.now))

    def heartbeat(self, report):
        self._check()
        self.reports.append(report)
        return {"config_version": self.now["version"]}

    def send(self, message):
        if not self.up:
            raise outbox.Unavailable("down")
        self.sent.append(message)


class Camera:
    """Stands in for capture.Live. A person walks down through the picture, one step per frame, again and again."""
    status, error = "online", ""

    def __init__(self, people):
        self.people, self.step = people, 0

    def __call__(self, _source):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def next(self, timeout):
        if self.status != "online":
            time.sleep(0.01)
            return None
        self.step += 1
        self.people.now = [person(160, 40 + 10 * min(self.step, 12), 60)]
        return Frame(PICTURE, datetime.now(timezone.utc))


def make(backend, folder, source=CAMERA):
    people = People()
    camera = Camera(people)

    def build(settings, line):
        return main.Pipeline(settings, line, people, type("None_", (), {"find": lambda *_: []})(), Embed())
    w = worker.Worker(backend, folder, source, build, camera, report_every=0.02)
    w.on_failure = lambda: None
    return w, camera


def wait_for(check, seconds=5):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "this did not happen in time"
        time.sleep(0.01)


def test_a_crossing_reaches_the_backend_and_the_camera_is_reported(tmp_path):
    backend = Backend()
    w, _ = make(backend, tmp_path)
    w.start()
    wait_for(lambda: backend.sent and any(r["frames_ok"] for r in backend.reports))
    w.stop()
    message, = backend.sent
    assert (message["direction"], message["camera_id"], message["together_with"]) == ("IN", 7, [])
    last = backend.reports[-1]
    assert last["stream"] == "online" and last["light"] == "BRIGHT" and last["camera_id"] == 7
    assert not w.outbox.waiting() and w.failure is None


def test_crossings_wait_while_the_backend_is_away_and_go_out_after_a_restart(tmp_path):
    backend = Backend()
    w, _ = make(backend, tmp_path)
    w.start()
    wait_for(lambda: backend.reports)
    backend.up = False
    wait_for(lambda: w.outbox.waiting())
    w.stop()
    assert backend.sent == []
    # The backend is still away when the worker starts again: the settings from last time are used.
    again, _ = make(backend, tmp_path)
    again.start()
    wait_for(lambda: len(again.outbox.waiting()) == 2)
    backend.up = True
    wait_for(lambda: len(backend.sent) == 2)
    again.stop()
    assert backend.sent[0]["at"] < backend.sent[1]["at"]


def test_the_note_about_waiting_goes_away_once_the_backend_answers(tmp_path):
    backend = Backend()
    backend.up = False
    w, _ = make(backend, tmp_path, source=None)
    w.start()
    wait_for(lambda: w.detail == worker.WAITING)
    backend.up = True
    wait_for(lambda: backend.reports and backend.reports[-1]["detail"] is None)
    w.stop()


def test_a_new_gate_line_is_used_without_a_restart(tmp_path):
    backend = Backend()
    backend.now = config(line=None)
    w, camera = make(backend, tmp_path)
    w.start()
    wait_for(lambda: camera.step > 20)
    assert backend.sent == [] and not w.outbox.waiting()
    backend.now = config("2")
    wait_for(lambda: w.config["version"] == "2")
    time.sleep(0.1)
    camera.step = 0
    wait_for(lambda: backend.sent)
    w.stop()


def test_a_crossing_in_progress_is_saved_when_the_worker_stops(tmp_path):
    backend = Backend()
    backend.now["settings"]["movement"]["faces_after_s"] = 60
    w, camera = make(backend, tmp_path)
    w.start()
    wait_for(lambda: camera.step > 14)
    assert backend.sent == []
    w.stop()
    assert len(backend.sent) + len(w.outbox.waiting()) == 1


def test_a_silent_or_refusing_camera_is_reported(tmp_path):
    backend = Backend()
    w, camera = make(backend, tmp_path)
    camera.status, camera.error = "offline", "The camera did not answer."
    w.start()
    wait_for(lambda: any(r["stream"] == "offline" for r in backend.reports))
    assert backend.reports[-1]["detail"] == "The camera did not answer."
    camera.status = "login_refused"
    wait_for(lambda: backend.reports[-1]["stream"] == "login_refused")
    w.stop()
    assert "hidden" not in json.dumps(backend.reports)


def test_with_the_camera_switched_off_it_only_reports_and_sends(tmp_path):
    backend = Backend()
    outbox.Outbox(tmp_path).add({"key": "a", "at": "2026-01-01T00:00:00+00:00"})
    w, camera = make(backend, tmp_path, None)
    w.start()
    wait_for(lambda: backend.sent and backend.reports)
    w.stop()
    assert backend.reports[-1]["stream"] == "not_used" and camera.step == 0


def test_one_bad_frame_does_not_stop_the_worker_but_a_full_disk_does(tmp_path, monkeypatch):
    backend = Backend()
    w, camera = make(backend, tmp_path)
    real, calls = main.Pipeline.process, []

    def sometimes(self, image, at):
        calls.append(1)
        if len(calls) == 3:
            raise ValueError("odd frame")
        return real(self, image, at)
    monkeypatch.setattr(main.Pipeline, "process", sometimes)

    def full(_):
        raise OSError("No space left on device")
    w.start()
    wait_for(lambda: sum(r["frames_bad"] for r in backend.reports) == 1 and backend.sent)
    monkeypatch.setattr(w.outbox, "add", full)
    camera.step = 0
    wait_for(lambda: w.failure is not None)
    w.stop()


def test_a_recording_is_played_in_real_time_and_then_ends(tmp_path):
    path = tmp_path / "drawn.mp4"
    video = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 25, (320, 180))
    for _ in range(25):
        video.write(PICTURE)
    video.release()
    backend = Backend()
    w, _ = make(backend, tmp_path / "outbox", Source(str(path)))
    begun = time.monotonic()
    w.start()
    wait_for(lambda: backend.reports and backend.reports[-1]["stream"] == "finished")
    assert time.monotonic() - begun >= 0.9
    w.stop()


def test_people_seen_together_are_named_in_the_message():
    people = People()
    pipe = main.Pipeline(config()["settings"], worker.GateLine.from_settings(config()["settings"]["movement"]), people,
                         type("None_", (), {"find": lambda *_: []})(), Embed())
    found = []
    for i in range(12):
        people.now = [person(80, 40 + 10 * i, 60), person(240, 45 + 10 * i, 60)]
        found += pipe.process(PICTURE, datetime.fromtimestamp(1.7e9 + i / 5, timezone.utc))
    a, b = found + pipe.finished(0, everything=True)
    assert a.together_with == (b.track_id,) and b.together_with == (a.track_id,)


@pytest.mark.parametrize("value, on", [("", False), ("false", False), ("TRUE", True)])
def test_the_camera_is_read_only_when_switched_on(tmp_path, monkeypatch, value, on):
    for key, text in {"CAMERA_LIVE": value, "CAMERA_SOURCE": "rtsp://192.0.2.1:554/", "WORKER_SECRET": "s" * 32, "OUTBOX_DIR": str(tmp_path)}.items():
        monkeypatch.setenv(key, text)
    assert (worker.from_environment(None).source is not None) == on
    assert threading.active_count() < 20

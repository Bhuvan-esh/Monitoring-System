"""The running worker: camera -> crossings -> outbox -> backend, with a report every few seconds (spec 5.1 and 17).

Separate threads, so that a slow backend never holds up the camera and a silent camera never holds up sending:
  watch    reads the camera, analyses frames and puts finished crossings in the outbox
  send     sends the outbox, oldest first
  report   tells the backend how the camera and the outbox are doing, and fetches changed settings
  name     looks up names for the live view, only while somebody is watching
"""
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from services.capture.capture import Live, frames, recorded
from services.capture.source import CameraError, LoginRefused, Source, open_video, probe, source_from

from .live import LiveView
from .main import Pipeline
from .movement import GateLine
from .outbox import Outbox, to_backend

log = logging.getLogger("vision.worker")
REPORT_EVERY = 10.0
WAITING = "Waiting for the backend."
FIRST_PAUSE, LONGEST_PAUSE = 1.0, 60.0


class Backend:
    def __init__(self, url: str, secret: str):
        self.url, self.secret = url.rstrip("/") + "/internal", secret
        self._open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
        self.send = to_backend(self.url + "/crossings", secret)

    def _ask(self, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(
            self.url + path, data=None if body is None else json.dumps(body).encode(),
            headers={"X-Worker-Secret": self.secret, "Content-Type": "application/json"})
        with self._open(request, timeout=10) as reply:
            return json.load(reply)

    def config(self) -> dict:
        return self._ask("/config")

    def heartbeat(self, report: dict) -> dict:
        return self._ask("/heartbeat", report)

    def identify(self, embedding: list[float], model_version: str) -> dict:
        return self._ask("/identify", {"embedding": embedding, "model_version": model_version})


class Worker:
    """`source` is None when the camera is not switched on: then it only reports and sends what is left."""

    def __init__(self, backend, folder: Path, source: Source | None, build: Callable[[dict, GateLine | None], Pipeline],
                 live=Live, report_every: float = REPORT_EVERY):
        self.backend, self.source, self.build, self.live, self.report_every = backend, source, build, live, report_every
        self.outbox, self.saved_config = Outbox(folder), Path(folder) / "config.saved"
        self.config: dict | None = None
        self.stream, self.detail, self.light = ("connecting" if source else "not_used"), None, None
        self.frames_ok = self.frames_bad = 0
        self.failure: BaseException | None = None
        self.live_view = LiveView(lambda *face: backend.identify(*face))
        self.refused, self._testing = False, threading.Lock()
        self._embedder = None
        self._count = threading.Lock()
        self._stop, self._something = threading.Event(), threading.Event()
        self._threads = [threading.Thread(target=self._guard, args=(job,), name=job.__name__, daemon=True)
                         for job in (self._send, self._report, *([self._watch, self._name] if source else []))]

    def start(self) -> None:
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        """Finish the crossings in progress and save them. What is not sent yet waits for the next start."""
        self._stop.set()
        self._something.set()
        for thread in self._threads:
            thread.join(timeout=20)

    def on_failure(self) -> None:
        os._exit(1)      # Docker starts the worker again; the outbox is on disk

    def _guard(self, job) -> None:
        try:
            job()
        except BaseException as err:
            self.failure = err
            log.exception("The worker cannot go on")
            self.on_failure()

    # --- settings

    def _load_config(self) -> None:
        config = self.backend.config()
        part = self.saved_config.with_suffix(".new")
        part.write_text(json.dumps(config), encoding="utf-8")
        part.replace(self.saved_config)
        self.config = config
        if self.detail == WAITING:
            self.detail = None
        log.info("Settings %s loaded. Gate line: %s", config["version"], "set" if config["settings"]["movement"]["door_line"] else "not drawn yet")

    def _wait_for_config(self) -> bool:
        """The settings from the backend, or the last known ones if it cannot be reached, so that no crossing is
        missed because the camera program happened to start first."""
        pause = FIRST_PAUSE
        while self.config is None and not self._stop.is_set():
            try:
                self._load_config()
            except (OSError, ValueError, KeyError) as err:
                if self.saved_config.is_file():
                    self.config = json.loads(self.saved_config.read_text(encoding="utf-8"))
                    log.warning("The backend does not answer (%s). Using the settings from last time.", type(err).__name__)
                    break
                self.detail = WAITING
                self._stop.wait(pause)
                pause = min(pause * 2, LONGEST_PAUSE)
        return self.config is not None

    # --- camera to outbox

    def _pictures(self, fps: float):
        if self.source.is_rtsp:
            with self.live(self.source) as live:
                for frame in frames(live, fps):
                    self.stream, self.detail = live.status, live.error or None
                    if live.status == "login_refused":
                        log.error("The camera refused the login. Correct it in .env, then start the worker again.")
                        yield None
                        self._stop.wait()
                    if self._stop.is_set():
                        return
                    yield frame
        else:
            for frame in recorded(self.source, fps, datetime.now(timezone.utc)):
                if self._stop.wait(max(0.0, frame.at.timestamp() - time.time())):
                    return
                self.stream, self.detail = "online", "Playing a recording"
                yield frame
            self.stream, self.detail = "finished", "The recording has ended"

    def _watch(self) -> None:
        if not self._wait_for_config():
            return
        used = self.config
        pipeline = self._pipeline(used)
        self._embedder = pipeline.embedder
        moment = time.time()
        try:
            for frame in self._pictures(used["settings"]["capture"]["process_fps"]):
                if self.config is not used:
                    self._store(pipeline.finished(moment, everything=True))
                    used = self.config
                    pipeline.change(used["settings"], GateLine.from_settings(used["settings"]["movement"]))
                if frame is None:
                    # The camera is silent. A crossing must not wait for a face that will never come.
                    self._store(pipeline.finished(time.time()))
                    continue
                moment = frame.at.timestamp()
                pipeline.watched = self.live_view.watchers > 0
                try:
                    self._store(pipeline.process(frame.image, frame.at))
                    ok = True
                except OSError:
                    raise                # the outbox cannot be written: never go on without saving
                except Exception:
                    log.exception("One frame could not be analysed")
                    ok = False
                with self._count:
                    self.frames_ok, self.frames_bad = self.frames_ok + ok, self.frames_bad + (not ok)
                self.light = pipeline.light
                if ok:
                    self.live_view.show(frame.image, pipeline.light, pipeline.visible)
        except CameraError as err:
            self.stream, self.detail = "offline", str(err)
            log.error("%s", err)
        finally:
            self._store(pipeline.finished(moment, everything=True))

    def _pipeline(self, config: dict) -> Pipeline:
        return self.build(config["settings"], GateLine.from_settings(config["settings"]["movement"]))

    def _store(self, crossings) -> None:
        for crossing in crossings:
            self.outbox.add(crossing.message(self.config["camera_id"]))
            log.info("Crossing %s at %s, %d faces", crossing.direction, crossing.at.isoformat(timespec="seconds"), len(crossing.faces))
        if crossings:
            self._something.set()

    # --- live view and camera test

    def _name(self) -> None:
        self.live_view.name_people(lambda: self._embedder, self._stop)

    def why_no_picture(self) -> str:
        return {"not_used": "The camera is switched off. It is switched on in the settings file on the server.",
                "login_refused": "The camera refused the login.", "finished": "The recording has ended.",
                "online": "The camera stopped sending pictures.", "offline": "The camera gives no picture."}.get(
                    self.stream, "The camera is being connected. Try again in a moment.")

    def test_camera(self, env: dict[str, str]) -> dict:
        """Is there a picture? Looks at the running stream if there is one, instead of opening a second. After a
        refused login it does not sign in again until the worker is restarted: the camera can lock the account."""
        if self.stream == "login_refused" or self.refused:
            return {"ok": False, "reason": "The camera refused the username or password. Correct them in the settings file and restart"
                                           " the vision worker. It is not tried again before that, because the camera can lock the account."}
        if self.source:
            if shown := self.live_view.fresh():
                height, width = shown.image.shape[:2]
                return {"ok": True, "width": width, "height": height, "note": "The camera is running."}
            return {"ok": False, "reason": self.detail or self.why_no_picture()}
        if not self._testing.acquire(blocking=False):
            return {"ok": False, "reason": "A test is already running."}
        try:
            source = source_from(env)
            codec = probe(source) if source.is_rtsp else None
            cv2, video = open_video(source)
            try:
                ok, image = video.read()
                if not ok:
                    raise CameraError("The connection works, but no picture came.")
                return {"ok": True, "width": image.shape[1], "height": image.shape[0], "fps": round(video.get(cv2.CAP_PROP_FPS)) or None,
                        "codec": codec, "note": "The camera answers. It is still switched off for monitoring."}
            finally:
                video.release()
        except LoginRefused as err:
            self.refused = True
            return {"ok": False, "reason": str(err)}
        except CameraError as err:
            return {"ok": False, "reason": str(err)}
        finally:
            self._testing.release()

    # --- outbox to backend

    def _send(self) -> None:
        pause = FIRST_PAUSE
        while not self._stop.is_set():
            self._something.clear()
            self.outbox.send_all(self.backend.send)
            if self.outbox.waiting():
                self._stop.wait(pause)
                pause = min(pause * 2, LONGEST_PAUSE)
            else:
                pause = FIRST_PAUSE
                self._something.wait()

    # --- reports

    def _report(self) -> None:
        if not self._wait_for_config():
            return
        while not self._stop.is_set():
            with self._count:
                ok, bad = self.frames_ok, self.frames_bad
                self.frames_ok = self.frames_bad = 0
            shown = self.live_view.shown
            height, width = shown.image.shape[:2] if shown else (None, None)
            try:
                reply = self.backend.heartbeat({
                    "width": width, "height": height,
                    "camera_id": self.config["camera_id"], "stream": self.stream, "detail": self.detail and self.detail[:300],
                    "light": self.light, "frames_ok": ok, "frames_bad": bad, "outbox_waiting": len(self.outbox.waiting()),
                    "outbox_failed": len(list(self.outbox.failed.glob("*.json")))})
                if reply["config_version"] != self.config["version"]:
                    self._load_config()
            except (OSError, ValueError, KeyError) as err:
                log.warning("The backend did not take the report (%s)", type(err).__name__)
                with self._count:
                    self.frames_ok, self.frames_bad = self.frames_ok + ok, self.frames_bad + bad
            self._stop.wait(self.report_every)


def from_environment(build) -> Worker:
    on = os.environ.get("CAMERA_LIVE", "false").strip().lower() == "true"
    return Worker(Backend(os.environ.get("BACKEND_URL", "http://api:8000"), os.environ["WORKER_SECRET"]),
                  Path(os.environ.get("OUTBOX_DIR", "/outbox")), source_from(dict(os.environ)) if on else None, build)

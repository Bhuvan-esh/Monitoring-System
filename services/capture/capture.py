"""[1] CAPTURE: frames from the camera or a recorded file, each with the time it was taken.

A recording gives every frame at the analysed rate, so results can be repeated. The live camera gives only the
newest frame: when the computer cannot keep up, old frames are dropped and the times stay right (spec 17.5).
A dropped connection is tried again with longer and longer pauses (spec 17.1), except after a refused login,
because the camera would lock the account.
"""
import logging
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .source import CameraError, LoginRefused, Source, open_video, probe

log = logging.getLogger("vision.capture")
FIRST_PAUSE, LONGEST_PAUSE = 1.0, 30.0       # so that the picture is back within a minute (spec 18.8)


@dataclass(frozen=True)
class Frame:
    image: object      # BGR picture
    at: datetime       # UTC


def recorded(source: Source, fps: float, started_at: datetime) -> Iterator[Frame]:
    """Frames of a recording at about `fps` per second. `started_at` is when the recording began."""
    cv2, video = open_video(source)
    try:
        file_fps = video.get(cv2.CAP_PROP_FPS)
        if not 1 <= file_fps <= 240:
            raise CameraError("The recording does not say how many frames per second it has.")
        number, due = 0, 0.0
        while video.grab():
            seconds = number / file_fps
            number += 1
            if seconds + 1e-6 < due:
                continue
            due = max(due + 1 / fps, seconds)
            ok, image = video.retrieve()
            if ok:
                yield Frame(image, started_at + timedelta(seconds=seconds))
        if not number:
            raise CameraError("The recording has no picture.")
    finally:
        video.release()


class Live:
    """The camera's newest frame, read by a background thread."""

    def __init__(self, source: Source, open_=open_video, probe_=probe, sleep=None):
        self.source, self._open, self._probe = source, open_, probe_
        self._stop = threading.Event()
        self._sleep = sleep or self._stop.wait
        self._new = threading.Condition()
        self._frame: Frame | None = None
        self.status = "connecting"       # connecting | online | offline | login_refused
        self.error = ""
        self.read = self.used = 0        # frames received, and frames handed out
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *_):
        self._stop.set()
        self._thread.join(timeout=15)

    def next(self, timeout: float) -> Frame | None:
        """The newest frame that was not handed out yet, or None if none came in time."""
        with self._new:
            self._new.wait_for(lambda: self._frame is not None, timeout)
            frame, self._frame = self._frame, None
            self.used += frame is not None
            return frame

    def _run(self):
        pause = FIRST_PAUSE
        while not self._stop.is_set():
            before = self.read
            try:
                self._read_until_it_stops()
                self.error = "The camera stopped sending pictures."
            except LoginRefused as err:
                self.status, self.error = "login_refused", str(err)
                log.error("%s Not trying again until the worker is restarted.", err)
                return
            except CameraError as err:
                self.error = str(err)
            except Exception as err:     # its text could contain the address with the password
                self.error = f"The picture could not be read ({type(err).__name__})."
            if self._stop.is_set():
                return
            self.status = "offline"
            if self.read > before:
                pause = FIRST_PAUSE      # it worked for a while, so start with short pauses again
            log.warning("%s Trying again in %.0f s.", self.error, pause)
            self._sleep(pause)
            pause = min(pause * 2, LONGEST_PAUSE)

    def _read_until_it_stops(self):
        if self.source.is_rtsp:
            self._probe(self.source)
        _, video = self._open(self.source)
        try:
            while not self._stop.is_set():
                ok, image = video.read()
                at = datetime.now(timezone.utc)
                if not ok:
                    return
                with self._new:
                    self.read += 1
                    self.status, self.error = "online", ""
                    self._frame = Frame(image, at)
                    self._new.notify_all()
        finally:
            video.release()


def frames(live: Live, fps: float, timeout: float = 5.0) -> Iterator[Frame | None]:
    """At most `fps` frames per second from the camera, and None whenever it has been silent for `timeout`."""
    due = 0.0
    while True:
        time.sleep(max(0.0, due - time.monotonic()))
        due = time.monotonic() + 1 / fps
        yield live.next(timeout)

"""The live reader's rules, with a stand-in for the camera connection."""
import threading
import time

from services.capture.capture import Live, frames
from services.capture.source import CameraError, LoginRefused, Source

CAMERA = Source("rtsp://192.0.2.1/", "admin", "hidden")


class Video:
    """Gives `count` numbered pictures, then stops, or stays silent until released if `hold` is set."""
    def __init__(self, count, pause=0.0, hold=None):
        self.count, self.pause, self.hold, self.n, self.released = count, pause, hold, 0, False

    def read(self):
        time.sleep(self.pause)
        if self.n >= self.count:
            if self.hold:
                self.hold.wait(5)
            return False, None
        self.n += 1
        return True, self.n

    def release(self):
        self.released = True


def wait_for(check):
    end = time.monotonic() + 5
    while not check():
        assert time.monotonic() < end
        time.sleep(.005)


def test_only_the_newest_picture_is_kept():
    done = threading.Event()
    with Live(CAMERA, lambda _: (None, Video(50, hold=done)), lambda _: None) as live:
        wait_for(lambda: live.read == 50)
        assert live.next(1).image == 50 and live.next(.01) is None
        assert (live.read, live.used, live.status) == (50, 1, "online")
        done.set()


def test_a_slow_computer_gets_recent_pictures_at_the_wanted_rate():
    with Live(CAMERA, lambda _: (None, Video(1000, .005)), lambda _: None) as live:
        numbers, start = [], time.monotonic()
        for frame in frames(live, 20):
            numbers.append(frame.image)
            if len(numbers) == 10:
                break
        assert time.monotonic() - start >= .4 and numbers == sorted(set(numbers)) and numbers[-1] > 30


def test_it_reconnects_with_growing_pauses_and_starts_over_after_success():
    pauses, tries, over = [], [], threading.Event()

    def open_(_):
        tries.append(1)
        if len(tries) == 5:
            return None, Video(3)            # works for a moment, then drops
        if len(tries) == 7:
            over.set()
        raise CameraError("The camera did not answer.")

    def sleep(seconds):
        pauses.append(seconds)
        if over.is_set():
            live._stop.wait(5)
    live = Live(CAMERA, open_, lambda _: None, sleep)
    with live:
        wait_for(lambda: len(pauses) == 7)
        assert live.status == "offline" and live.error == "The camera did not answer."
    assert pauses == [1, 2, 4, 8, 1, 2, 4]


def test_the_pause_stops_growing_at_a_minute():
    pauses = []

    def refuse(_):
        raise CameraError("x")

    def sleep(seconds):
        pauses.append(seconds)
        if len(pauses) >= 9:
            live._stop.wait(5)
    live = Live(CAMERA, refuse, lambda _: None, sleep)
    with live:
        wait_for(lambda: len(pauses) == 9)
    assert pauses == [1, 2, 4, 8, 16, 32, 60, 60, 60]


def test_a_refused_login_is_never_repeated():
    tries = []

    def probe(_):
        tries.append(1)
        raise LoginRefused("The camera refused the login.")
    with Live(CAMERA, lambda _: None, probe, lambda _: None) as live:
        wait_for(lambda: live.status == "login_refused")
        live._thread.join(2)
        assert tries == [1] and not live._thread.is_alive()


def test_an_unexpected_error_does_not_show_its_text():
    def broken(_):
        raise RuntimeError("rtsp://admin:hidden@192.0.2.1/")
    with Live(CAMERA, broken, lambda _: None) as live:
        wait_for(lambda: live.status == "offline")
        assert "hidden" not in live.error


def test_a_silent_camera_gives_none():
    done = threading.Event()
    with Live(CAMERA, lambda _: (None, Video(0, hold=done)), lambda _: None) as live:
        assert next(frames(live, 5, timeout=.05)) is None
        done.set()

"""The dashboard in a browser with everything behind it running; used by the tests in this folder."""
import os
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from playwright.sync_api import expect, sync_playwright

from api import worker as api_worker
from api.main import app
from services.capture.capture import Frame
from services.vision import main, models, server, worker
from tests.api.test_dashboard import serve
from tests.api.test_faces import ASHA
from tests.api.test_movement import JPEG
from tests.conftest import PASSWORD
from tests.vision.test_movement import Faces, People, noise, person
from tests.vision.test_worker import CAMERA

SECRET = "s" * 32


class Gate:
    """A camera in front of which somebody walks in and out again and again."""
    status, error = "online", ""

    def __init__(self, people):
        self.people, self.step, self.walking = people, 0, False

    def __call__(self, _source):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def next(self, timeout):
        if self.status != "online":
            time.sleep(0.05)
            return None
        way = [*range(240, 680, 40)] + [None] * 12
        way += [None if y is None else 880 - y for y in way]
        feet = way[self.step % len(way)] if self.walking else None
        self.step += 1
        self.people.now = [] if feet is None else [person(640, feet)]
        return Frame(noise, datetime.now(timezone.utc))


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))      # empty: the one Playwright installed
        yield b
        b.close()


@pytest.fixture
def site(client, sign_in, conn, monkeypatch, tmp_path):
    """Everything running: site.open("admin") gives a signed-in page."""
    monkeypatch.setenv("WORKER_SECRET", SECRET)
    monkeypatch.setenv("IMAGE_DIR", str(tmp_path / "images"))
    monkeypatch.setattr(api_worker, "check_photo", lambda _: {
        "problems": [], "faces": 1, "face_px": 200, "sharpness": 150.0, "light": "BRIGHT", "model_version": models.VERSION, "embedding": photos.pop(0)})
    photos = []
    url, stop_api = serve(app)
    vision_url, stop_vision = serve(server.app)
    monkeypatch.setenv("WORKER_URL", vision_url)
    people = People()
    gate = Gate(people)
    embedder = SimpleNamespace(embed=lambda _aligned: np.array(ASHA))
    w = worker.Worker(worker.Backend(url, SECRET), tmp_path / "outbox", CAMERA,
                      lambda settings, line: main.Pipeline(settings, line, people, Faces(people), embedder), gate, report_every=1)
    w.on_failure = lambda: None
    server.app.state.worker = w
    admin = sign_in("admin")

    def enrol(faculty_id, name, face):
        made = admin.post("/api/people", json={"faculty_id": faculty_id, "name": name, "department": "Physics", "designation": "Professor", "consent": True}).json()["id"]
        photos.append(face)
        admin.post(f"/api/people/{made}/faces", files=[("photos", ("1.jpg", b"x", "image/jpeg"))])
        return made

    def cross(when, way, face=ASHA):
        faces = [] if face is None else [{"embedding": face, "face_px": 90, "sharpness": 100, "light": "BRIGHT", "crop": JPEG}]
        cross.n += 1
        r = client.post("/internal/crossings", headers={"X-Worker-Secret": SECRET}, json={
            "key": f"{cross.n:032x}", "camera_id": 1, "at": when.isoformat(), "direction": way, "rule": "door_line", "track_id": cross.n,
            "light": "BRIGHT", "model_version": models.VERSION, "faces": faces, "snapshot": JPEG})
        assert r.status_code == 200, r.text
        return r.json()["event_id"]
    cross.n = 0
    yield SimpleNamespace(url=url, worker=w, gate=gate, admin=admin, enrol=enrol, cross=cross, photos=photos, sign_in=sign_in, embedder=embedder)
    if w._threads[0].ident:
        w.stop()
    stop_vision(), stop_api()


@pytest.fixture
def visit(site, browser):
    """visit("viewer") signs in through the page. Fails the test for errors in the page or a request to the internet."""
    contexts, problems = [], []

    def go(role="admin", make=True):
        if make and role != "admin":
            site.sign_in(role)
        context = browser.new_context(viewport={"width": 1440, "height": 1000}, timezone_id="America/New_York", locale="en-IN")
        contexts.append(context)

        def outside(route):
            problems.append("outside: " + route.request.url)
            route.abort()
        context.route(lambda u: not u.startswith((site.url, "blob:", "data:")), outside)
        page = context.new_page()
        page.on("pageerror", lambda e: problems.append(f"error: {e}"))
        page.on("console", lambda m: problems.append(f"console: {m.text}") if m.type == "error" and "the server responded with a status" not in m.text
                and "Failed to load resource" not in m.text and "WebSocket" not in m.text else None)
        page.goto(site.url)
        page.get_by_label("Username").fill(role)
        page.get_by_label("Password").fill(PASSWORD)
        page.get_by_role("button", name="Sign in").click()
        expect(page.locator("#app")).to_be_visible()
        return page
    go.problems = problems
    yield go
    for c in contexts:
        c.close()
    assert problems == []

"""The dashboard in a real browser, with the real backend and the real vision worker's code. The camera, the person
finder and the face model are stand-ins: noise pictures, a made-up walking box and made-up embeddings, no pictures of people.

Not part of the Docker tests, because it needs a browser. With a PostgreSQL to use:
  pip install -r api/requirements-dev.txt -r services/vision/requirements.txt playwright && playwright install chromium
  POSTGRES_HOST=127.0.0.1 POSTGRES_USER=... POSTGRES_PASSWORD=... POSTGRES_DB=... python -m pytest tests/web
"""
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

pytest.importorskip("playwright")
from playwright.sync_api import expect, sync_playwright  # noqa: E402

from api import sessions, worker as api_worker  # noqa: E402
from api.main import app  # noqa: E402
from services.capture.capture import Frame  # noqa: E402
from services.vision import main, models, server, worker  # noqa: E402
from tests.api.test_dashboard import serve  # noqa: E402
from tests.api.test_faces import ASHA, RAVI, near  # noqa: E402
from tests.api.test_movement import JPEG  # noqa: E402
from tests.conftest import PASSWORD  # noqa: E402
from tests.vision.test_movement import Faces, People, noise, person  # noqa: E402
from tests.vision.test_worker import CAMERA  # noqa: E402

SECRET = "s" * 32
HOURS = {"is_working_day": True, "start": "00:01", "end": "23:59"}
PAGES = ["overview", "live", "movement", "sessions", "alerts", "people", "sightings", "unrecognised", "permissions", "cameras", "health", "settings"]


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
        made = admin.post("/api/people", json={"faculty_id": faculty_id, "name": name, "department": "Physics", "consent": True}).json()["id"]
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
    yield SimpleNamespace(url=url, worker=w, gate=gate, admin=admin, enrol=enrol, cross=cross, photos=photos, sign_in=sign_in)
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


def show(page, name):
    page.evaluate(f"location.hash = '#/{name}'")
    expect(page.locator("#view")).not_to_contain_text("Loading…")
    expect(page.locator("#view")).not_to_contain_text("Could not load")


def hours_ago(h):
    """A moment earlier today in the college, or the first minutes of the day when it is too early for that."""
    now = datetime.now(timezone.utc)
    return max(now - timedelta(hours=h), sessions.bounds(sessions.local(now).date())[0] + timedelta(minutes=2 + (5 - h)))


def filled(site):
    site.enrol("FAC001", "Asha Rao", ASHA), site.enrol("FAC002", "Ravi <b>Menon</b>", RAVI)
    site.admin.put("/api/schedule", json={"days": [HOURS | {"day_of_week": d} for d in range(7)]})
    site.cross(hours_ago(4), "IN"), site.cross(hours_ago(3.5), "IN", RAVI), site.cross(hours_ago(2), "OUT", RAVI)
    site.cross(hours_ago(1), "IN", near(ASHA, .36)), site.cross(hours_ago(.5), "IN", None)
    site.cross(hours_ago(.2), "IN", near(ASHA, .05))


def test_every_page_opens_for_every_role_without_the_internet(site, visit):
    filled(site)
    for role, hidden in (("viewer", {"alerts", "permissions"}), ("approver", set()), ("admin", set())):
        page = visit(role)
        for name in PAGES:
            link = page.locator(f"#nav a[data-route={name}]")
            if name in hidden:
                expect(link).to_be_hidden()
                page.evaluate(f"location.hash = '#/{name}'")
                expect(page.locator("#view")).to_contain_text("needs the approver role")
            else:
                link.click()
                expect(page.locator("#page-title")).to_have_text(re.sub(r"\s+\d+$", "", link.inner_text().strip()))
                show(page, name)
        assert page.locator("#view b", has_text="Menon").count() == 0
    fonts = page.evaluate("document.fonts.ready.then(() => [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family))")
    assert any("Inter" in f for f in fonts)


def test_wrong_password_sign_out_and_a_session_that_ends(site, visit, conn):
    page = visit()
    page.locator("#account summary").click()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_label("Password")).to_be_visible()
    assert page.locator("#view").inner_html() == ""
    page.get_by_label("Username").fill("admin")
    page.get_by_label("Password").fill("not the password")
    page.get_by_role("button", name="Sign in").click()
    expect(page.locator("#login-msg")).to_have_text("Wrong username or password")
    page.get_by_label("Password").fill(PASSWORD)
    page.get_by_role("button", name="Sign in").click()
    expect(page.locator("#app")).to_be_visible()
    conn.execute("delete from user_session")
    expect(page.get_by_label("Password")).to_be_visible(timeout=10000)


def test_the_overview_shows_the_real_figures(site, visit):
    filled(site)
    page = visit("viewer")
    cards = page.locator("#view .kpi-value")
    expect(cards.nth(0)).to_have_text("1")            # Asha is inside
    expect(cards.nth(1)).to_have_text("1")            # Ravi has left
    expect(cards.nth(2)).to_have_text("3")
    expect(cards.nth(3)).to_have_text("1")            # the exit in restricted hours
    expect(page.locator("#view")).to_contain_text("2 crossings to review")
    row = page.locator("dt", has_text="Unrecognised faces").locator("..")
    expect(row).to_contain_text("1")
    show(page, "movement")                            # and not among the events
    expect(page.locator("#ev-body tr")).to_have_count(5)
    expect(page.locator("#view")).not_to_contain_text("Not recognised")


def test_unrecognised_faces_are_kept_apart(site, visit, conn):
    filled(site)
    site.cross(hours_ago(.1), "OUT", near(ASHA, .05))
    page = visit("viewer")
    show(page, "unrecognised")
    cards = page.locator("#u-grid .card")
    expect(cards).to_have_count(2)
    expect(page.locator("#view")).to_contain_text("deleted after 7 days")
    expect(page.locator("#view")).to_contain_text("approvers only")
    assert page.locator("#u-grid img").count() == 0 and page.locator("#u-grid button").count() == 0

    page = visit("approver")
    show(page, "unrecognised")
    expect(page.locator("#u-grid img")).to_have_count(2)
    page.get_by_role("button", name="Went out", exact=True).click()
    cards = page.locator("#u-grid .card")
    expect(cards).to_have_count(1)
    page.get_by_role("button", name="All", exact=True).click()
    cards.nth(1).get_by_role("button", name="Details").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("img")).to_have_attribute("src", re.compile("/face$"))
    dialog.get_by_label("Who was it?").select_option(label="Ravi <b>Menon</b> (FAC002)")
    dialog.get_by_role("button", name="Save correction").click()
    expect(cards).to_have_count(1)
    assert conn.execute("select count(*) as n from movement_event where person_id is null and identity_result = 'not_registered'").fetchone()["n"] == 1


def test_drawing_the_line_starts_the_counting_and_the_event_appears_in_time(site, visit):
    site.enrol("FAC001", "Asha Rao", ASHA)
    site.worker.start()
    page = visit()
    show(page, "live")
    expect(page.locator("#live-pill")).to_have_text("LIVE", timeout=15000)
    expect(page.locator("#line-state")).to_have_text("Not drawn")
    assert site.admin.get("/api/events").json() == []
    page.get_by_role("button", name="Draw line").click()
    box = page.locator("#live-canvas").bounding_box()
    page.mouse.move(box["x"] + .1 * box["width"], box["y"] + .6 * box["height"])
    page.mouse.down()
    page.mouse.move(box["x"] + .9 * box["width"], box["y"] + .6 * box["height"], steps=4)
    page.mouse.up()
    expect(page.locator("#line-state")).to_have_text("Not saved yet")
    page.get_by_role("button", name="Save line").click()
    expect(page.locator("#line-state")).to_have_text("In use")
    line = site.admin.get("/api/settings").json()["movement"]["door_line"]
    assert line["inward"] == 1 and [line[k] for k in ("x1", "y1", "x2", "y2")] == pytest.approx([.1, .6, .9, .6], abs=.01)

    end = time.monotonic() + 10
    while not site.worker.config["settings"]["movement"]["door_line"]:          # the worker uses the line
        assert time.monotonic() < end
        page.wait_for_timeout(50)
    site.gate.step, site.gate.walking = 0, True
    expect(page.locator("#live-events")).to_contain_text("Asha Rao", timeout=30000)
    first = site.admin.get("/api/events").json()[-1]
    delay = time.time() - datetime.fromisoformat(first["ts"]).timestamp()
    print(f"from crossing to dashboard: {delay:.1f} s")
    assert first["direction"] == "IN" and first["event_type"] == "CHECK_IN" and delay < 10
    expect(page.locator("#st-known")).to_have_text("1", timeout=15000)                    # the name in the live picture
    show(page, "overview")                       # leaving and coming back while the picture runs
    expect(page.locator("#view .kpi-value").first).to_be_visible()
    show(page, "live")
    page.get_by_role("button", name="Remove").click()
    page.get_by_role("dialog").get_by_role("button", name="Remove").click()
    expect(page.locator("#line-state")).to_have_text("Not drawn")
    # The camera stops: no old picture may look live.
    site.gate.status, site.gate.error = "offline", "The camera stopped sending pictures."
    expect(page.locator("#live-pill")).to_have_text("OFFLINE", timeout=20000)
    expect(page.locator("#st-people")).to_have_text("–")


def test_a_viewer_cannot_draw_and_sees_why_there_is_no_picture(site, visit):
    site.worker.source, site.worker.stream = None, "not_used"
    site.worker._threads = site.worker._threads[:2]
    site.worker.start()
    page = visit("viewer")
    show(page, "live")
    expect(page.locator("#conn-detail")).to_contain_text("switched off")
    assert page.get_by_role("button", name="Draw line").count() == 0
    expect(page.locator("#status-text")).to_have_text("Camera switched off", timeout=12000)


def test_reviewing_an_unidentified_crossing_and_closing_an_alert(site, visit, conn):
    filled(site)
    page = visit("approver")
    expect(page.locator("#alert-count")).to_have_text("3")
    show(page, "alerts")
    page.get_by_role("button", name="Crossings to review (2)").click()
    page.locator("#a-list li", has_text="Uncertain match").get_by_role("button", name="Review").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("button", name="Confirm: not identified")).to_be_visible()
    dialog.get_by_label("Who was it?").select_option(label="Ravi <b>Menon</b> (FAC002)")
    dialog.get_by_label("Note").fill("Seen by the guard")
    dialog.get_by_role("button", name="Save correction").click()
    expect(page.get_by_role("button", name="Crossings to review (1)")).to_be_visible()
    row = conn.execute("select person_id, event_type, verification_status from movement_event where id = 4").fetchone()
    assert row == {"person_id": 2, "event_type": "CHECK_IN", "verification_status": "corrected"}
    page.get_by_role("button", name="Open alerts (1)").click()
    page.get_by_role("button", name="Close alert").click()
    page.get_by_role("dialog").get_by_role("button", name="Mark as resolved").click()
    expect(page.locator("#a-list")).to_contain_text("No open alerts")
    assert conn.execute("select actor from audit_log where action = 'alert_resolved'").fetchone()["actor"] == "approver"


def test_a_permission_in_college_time_turns_the_exit_into_an_authorised_one(site, visit, conn):
    filled(site)
    page = visit("approver")                     # this browser runs in New York time
    show(page, "permissions")
    day = sessions.local(datetime.now(timezone.utc)).date().isoformat()
    page.get_by_label("Faculty member").select_option("2")
    page.get_by_label("From").fill(day + "T00:00")
    page.get_by_label("Until").fill(day + "T23:59")
    page.get_by_label("Reason").fill("Bank visit")
    page.get_by_role("button", name="Save and approve").click()
    expect(page.locator("#p-list")).to_contain_text("Approved")
    made = conn.execute("select starts_at from movement_permission").fetchone()["starts_at"]
    assert sessions.local(made).isoformat().startswith(day + "T00:00:00+05:30")
    assert conn.execute("select event_type from movement_event where id = 3").fetchone()["event_type"] == "AUTHORISED_EXIT"
    page.get_by_role("button", name="Cancel").click()
    page.get_by_role("dialog").get_by_role("button", name="Cancel permission").click()
    expect(page.locator("#p-list")).to_contain_text("Cancelled")


def test_registering_changing_and_deleting_face_data(site, visit, conn):
    page = visit()
    show(page, "people")
    page.get_by_label("Faculty ID").fill("fac007")
    page.get_by_label("Full name").fill("Meera Nair")
    page.get_by_label("Department").fill("Chemistry")
    site.photos.extend([ASHA, ASHA])             # once for the check, once for the enrolment
    picture = cv2.imencode(".jpg", noise[:200, :200])[1].tobytes()
    page.locator("#enrol-form [data-photos]").set_input_files({"name": "a.jpg", "mimeType": "image/jpeg", "buffer": picture})
    expect(page.locator("#enrol-form [data-previews] .pill-green")).to_have_count(3)
    page.get_by_label("This person has given written consent").check()
    page.get_by_role("button", name="Add person").click()
    expect(page.locator("#enrol-msg")).to_contain_text("Added Meera Nair with 1 photo.")
    row = page.locator("#p-body tr", has_text="FAC007")
    expect(row).to_contain_text("Registered")
    row.get_by_role("button", name="Edit").click()
    page.get_by_role("dialog").get_by_label("Designation").fill("Professor")
    page.get_by_role("dialog").get_by_role("button", name="Save", exact=True).click()
    expect(row).to_contain_text("Professor")
    row.get_by_role("button", name="Edit").click()
    page.get_by_role("button", name="Delete all face data").click()
    page.get_by_role("button", name="Delete face data").click()
    expect(row).to_contain_text("Needs photos")
    assert conn.execute("select count(*) as n from face_template").fetchone()["n"] == 0


def test_the_timetable_and_accounts(site, visit, conn):
    page = visit()
    show(page, "settings")
    expect(page.locator("#schedule")).to_contain_text("Not entered yet")
    for day in ("Monday", "Tuesday"):
        page.get_by_label(f"{day} is a working day").check()
    page.get_by_label("Monday from").fill("09:00")
    page.get_by_label("Monday until").fill("17:00")
    page.locator("#schedule tr", has_text="Monday").get_by_role("button", name="+ Break").click()
    page.get_by_label("Break from").fill("13:00")
    page.get_by_label("Break until").fill("14:00")
    page.get_by_role("button", name="Copy Monday").click()
    page.get_by_role("button", name="Add special day").click()
    page.get_by_label("Special day", exact=True).fill("2027-01-26")
    page.get_by_label("Name", exact=True).fill("Republic Day")
    page.get_by_role("button", name="Save timetable").click()
    expect(page.locator("#sc-msg")).to_contain_text("Saved")
    now = site.admin.get("/api/schedule").json()
    assert [d["is_working_day"] for d in now["days"]] == [True, True] + [False] * 5
    assert now["days"][1]["breaks"] == [{"start": "13:00:00", "end": "14:00:00"}] and now["special_days"][0]["note"] == "Republic Day"

    page.get_by_role("button", name="Add account").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Username").fill("office")
    dialog.get_by_label("Password").fill("a long enough one")
    dialog.get_by_role("button", name="Add account").click()
    expect(page.locator("#accounts")).to_contain_text("office")
    page.get_by_label("Role of admin").select_option("viewer")
    expect(page.locator("#u-msg")).to_contain_text("last active administrator")
    expect(page.get_by_label("Role of admin")).to_have_value("admin")


def test_the_settings_page_shows_the_last_backup(site, visit, conn):
    conn.execute("insert into backup_run (at, ok, name, bytes) values (now() - interval '1 hour', true, 'fpf-x', 2500000)")
    page = visit("admin")
    show(page, "settings")
    expect(page.locator("#backups")).to_contain_text("Up to date")
    expect(page.locator("#backups")).to_contain_text("2.5 MB")
    conn.execute("insert into backup_run (ok, detail) values (false, 'The disk is <b>full</b>')")
    page.reload()
    expect(page.locator("#backups")).to_contain_text("Last one failed")
    expect(page.locator("#backups")).to_contain_text("The disk is <b>full</b>")


def test_a_lost_connection_is_shown(site, visit):
    page = visit("viewer")
    expect(page.locator("#offline-pill")).to_be_hidden()
    page.route("**/api/**", lambda r: r.abort())
    expect(page.locator("#offline-pill")).to_be_visible(timeout=12000)
    page.unroute("**/api/**")
    expect(page.locator("#offline-pill")).to_be_hidden(timeout=12000)

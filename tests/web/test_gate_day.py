"""One college day through the whole system: a person walks over the gate line, the worker's real code finds the crossing
and its direction, the backend names the person and decides what it means, and the dashboard shows it (spec 19, Phase 8).

The camera, the person finder and the face model are stand-ins, so this proves the workflow and not the recognition.
The day is played in minutes: the timetable is changed before each crossing instead of waiting for the hour."""
import re
import time
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from playwright.sync_api import expect

from api import jobs, sessions
from api.config import settings
from services.capture.capture import Frame
from tests.api.test_faces import ASHA, RAVI, direction
from tests.vision.test_movement import noise, person
from tests.web.test_pages import show

INWARD, OUTWARD = range(240, 680, 40), range(640, 200, -40)


@pytest.fixture
def day(site, conn):
    """day.walk("IN", face) sends somebody over the line. day.hours(...) sets the timetable around the present time."""
    walk, who = [], {"face": ASHA}

    def next_frame(_timeout):
        if site.gate.status != "online":
            time.sleep(0.05)
            return None
        feet = walk.pop(0) if walk else None
        site.gate.people.now = [] if feet is None else [person(640, feet)]
        return Frame(noise, datetime.now(timezone.utc))
    site.gate.next = next_frame
    site.enrol("FAC001", "Asha Rao", ASHA), site.enrol("FAC002", "Ravi Menon", RAVI)
    site.admin.put("/api/settings/movement", json={"mode": "door_line", "door_line": {"x1": .1, "y1": .6, "x2": .9, "y2": .6, "inward": 1}})

    site.embedder.embed = lambda _aligned: np.array(who["face"])
    site.worker.start()
    end = time.monotonic() + 10
    while not site.worker.config or not site.worker.config["settings"]["movement"]["door_line"]:
        assert time.monotonic() < end
        time.sleep(0.05)

    class Day:
        def walk(self, way, face=ASHA):
            before = conn.execute("select coalesce(max(id), 0) as n from movement_event").fetchone()["n"]
            who["face"] = face
            walk.extend([None] * 12 + list(INWARD if way == "IN" else OUTWARD) + [None])
            end = time.monotonic() + 25
            while True:
                row = conn.execute("select * from movement_event where id > %s", (before,)).fetchone()
                if row:
                    assert row["direction"] == way
                    return row
                assert time.monotonic() < end, "no crossing was recorded"
                time.sleep(0.05)

        def hours(self, start="00:00", end="23:59", breaks=()):
            days = [{"day_of_week": d, "is_working_day": True, "start": start, "end": end, "breaks": list(breaks)} for d in range(7)]
            assert site.admin.put("/api/schedule", json={"days": days}).status_code == 200
    return Day()


def test_a_whole_day_at_the_gate(site, day, visit, conn, monkeypatch):
    now = sessions.local(datetime.now(timezone.utc))
    if not 5 <= now.hour * 60 + now.minute <= 23 * 60 + 45:
        pytest.skip("too close to midnight in the college")
    page = visit()
    all_day = [{"start": "00:01", "end": "23:58"}]
    kinds = lambda: [r["event_type"] for r in conn.execute("select event_type from movement_event order by id")]  # noqa: E731

    day.hours()
    day.walk("IN"), day.walk("IN", RAVI)
    show(page, "overview")
    expect(page.locator("#view .kpi-value").nth(0)).to_have_text("2", timeout=12000)

    # An exit in working hours, and a permission that is approved afterwards.
    out = day.walk("OUT")
    assert out["event_type"] == "RESTRICTED_EXIT"
    show(page, "alerts")
    expect(page.get_by_role("button", name="Open alerts (1)")).to_be_visible()
    show(page, "permissions")
    today = now.date().isoformat()
    page.get_by_label("Faculty member").select_option("1")
    page.get_by_label("From").fill(today + "T00:00")
    page.get_by_label("Until").fill(sessions.local(datetime.now(timezone.utc) + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M"))
    page.get_by_label("Reason").fill("Bank visit")
    page.get_by_role("button", name="Save and approve").click()
    expect(page.locator("#p-list")).to_contain_text("Approved")
    show(page, "alerts")
    expect(page.locator("#a-list")).to_contain_text("No open alerts")
    assert kinds() == ["CHECK_IN", "CHECK_IN", "AUTHORISED_EXIT"]
    page.evaluate("location.hash = '#/permissions'")
    page.get_by_role("button", name="Cancel").click()
    page.get_by_role("dialog").get_by_role("button", name="Cancel permission").click()
    expect(page.locator("#p-list")).to_contain_text("Cancelled")

    # Back again, linked to that exit. Then out and in during a break.
    back = day.walk("IN")
    assert back["event_type"] == "CHECK_IN" and back["returns_from_event_id"] == out["id"]
    day.hours(breaks=all_day)
    day.walk("OUT")
    show(page, "sessions")
    expect(page.locator("#view")).to_contain_text(re.compile("on break", re.I))
    day.walk("IN")

    # Somebody who is not registered, and somebody whose face cannot be matched with certainty.
    day.walk("IN", direction())
    show(page, "unrecognised")
    expect(page.locator("#u-grid .card")).to_have_count(1)
    assert page.locator("#u-grid img").first.evaluate("i => i.complete && i.naturalWidth > 0")       # a real picture, of noise

    # The camera is away: one alert for it and one for each person inside, then everything goes on.
    monkeypatch.setitem(settings()["camera"], "offline_after_s", 2)
    site.gate.status, site.gate.error = "offline", "The camera stopped sending pictures."
    time.sleep(3.5)
    jobs.run_once(datetime.now(timezone.utc) - timedelta(hours=1))
    show(page, "alerts")
    expect(page.locator("#a-list")).to_contain_text("Camera fault")
    expect(page.locator("#a-list li", has_text="Exit may have been missed")).to_have_count(2)
    expect(page.locator("#status-text")).to_have_text("No camera picture", timeout=12000)
    site.gate.status, site.gate.error = "online", ""
    time.sleep(1.5)
    jobs.run_once(datetime.now(timezone.utc) - timedelta(hours=1))
    show(page, "alerts")
    expect(page.locator("#a-list")).not_to_contain_text("Camera fault")
    assert conn.execute("select count(*) as n from movement_session where status = 'open'").fetchone()["n"] == 2      # no exit was made up

    # Work is over, and both go home.
    day.hours("00:00", "00:01")
    day.walk("OUT"), day.walk("OUT", RAVI)
    assert kinds() == ["CHECK_IN", "CHECK_IN", "AUTHORISED_EXIT", "CHECK_IN", "BREAK_EXIT", "BREAK_RETURN", None, "CHECK_OUT", "CHECK_OUT"]
    show(page, "overview")
    expect(page.locator("#view .kpi-value").nth(0)).to_have_text("0", timeout=12000)
    show(page, "movement")
    expect(page.locator("#ev-body tr")).to_have_count(8)
    delays = [r["s"] for r in conn.execute("select extract(epoch from received_at - ts)::float8 as s from movement_event")]
    print(f"gate to database: {max(delays):.1f} s at most")
    assert max(delays) < 7                       # the page refreshes within 3 to 10 seconds after that

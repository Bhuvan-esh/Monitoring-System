"""What the dashboard says about backups. The backups themselves are checked by tests/end_to_end/production.py."""
import json
import logging
from datetime import datetime, timedelta, timezone

import pytest

from api import jobs
from services import logs

NOW = datetime.now(timezone.utc)
LONG_AGO = NOW - timedelta(days=30)


def run(conn, hours_ago, ok=True, detail=None):
    conn.execute("insert into backup_run (at, ok, name, bytes, detail) values (%s, %s, 'fpf-x', 5, %s)", (NOW - timedelta(hours=hours_ago), ok, detail))


def alerts(conn):
    return conn.execute("select status, note from alert where alert_type = 'backup_fault' order by id").fetchall()


@pytest.fixture
def expected(monkeypatch):
    monkeypatch.setenv("BACKUPS_EXPECTED", "true")


def test_no_alert_in_development(conn):
    jobs.watch_backups(conn, NOW, LONG_AGO)
    assert alerts(conn) == []


def test_a_missing_backup_raises_one_alert_that_closes_by_itself(conn, expected):
    run(conn, 30)
    jobs.watch_backups(conn, NOW, LONG_AGO)
    assert alerts(conn) == []
    run(conn, 1, ok=False, detail="The disk is full")
    later = NOW + timedelta(hours=7)
    jobs.watch_backups(conn, later, LONG_AGO)
    jobs.watch_backups(conn, later, LONG_AGO)
    assert alerts(conn) == [{"status": "open", "note": "The disk is full"}]
    conn.execute("insert into backup_run (at, ok) values (now() + interval '1 second', true)")
    jobs.watch_backups(conn, later, LONG_AGO)
    assert [a["status"] for a in alerts(conn)] == ["resolved"]


def test_a_new_installation_gets_time_for_its_first_backup(conn, expected):
    jobs.watch_backups(conn, NOW, NOW - timedelta(hours=1))
    assert alerts(conn) == []
    jobs.watch_backups(conn, NOW, LONG_AGO)
    assert alerts(conn) == [{"status": "open", "note": "The backup service has not reported."}]


def test_the_newest_run_comes_first(sign_in, conn):
    run(conn, 20)
    run(conn, 1, ok=False, detail="The disk is full")
    assert [r["ok"] for r in sign_in("admin").get("/api/backups").json()] == [False, True]


def test_a_json_log_line_can_be_read_back():
    record = logging.LogRecord("x", logging.WARNING, "", 0, 'two\nlines and "%s"', ("quotes",), None)
    line = logs.Json("api").format(record)
    assert "\n" not in line and json.loads(line)["message"] == 'two\nlines and "quotes"'

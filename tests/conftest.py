"""Every test run gets a new database named <POSTGRES_DB>_test; the real one is never touched."""
import os

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.rows import dict_row

os.environ["COOKIE_SECURE"] = "false"  # the test client speaks plain http
REAL_DB = os.environ["POSTGRES_DB"]
TEST_DB = REAL_DB + "_test"

from api.config import database_conninfo  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session", autouse=True)
def test_database():
    admin_conninfo = database_conninfo()
    os.environ["POSTGRES_DB"] = TEST_DB
    with psycopg.connect(admin_conninfo, autocommit=True) as conn:
        conn.execute(sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(TEST_DB)))
        conn.execute(sql.SQL("create database {}").format(sql.Identifier(TEST_DB)))
    from api.migrate import migrate
    assert migrate() == ["0001_movement_monitoring.sql", "0002_events_and_camera_state.sql", "0003_backups.sql", "0004_received_at.sql"]
    yield


@pytest.fixture
def conn(test_database):
    """A connection that sees committed rows, on empty tables."""
    with psycopg.connect(database_conninfo(), autocommit=True, row_factory=dict_row) as c:
        tables = [r["tablename"] for r in c.execute(
            "select tablename from pg_tables where schemaname = 'public' and tablename <> 'schema_migration'")]
        c.execute(sql.SQL("truncate {} restart identity cascade").format(sql.SQL(", ").join(map(sql.Identifier, tables))))
        yield c


@pytest.fixture
def client(conn):
    from api.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def sign_in(client, conn):
    """sign_in('viewer') makes that account and returns a client signed in as it."""
    from api.auth import hash_password
    from api.main import app
    hashed = hash_password(PASSWORD)

    def make(role, username=None):
        username = username or role
        conn.execute("insert into admin_user (username, password_hash, role) values (%s, %s, %s)", (username, hashed, role))
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
        return c
    return make


@pytest.fixture
def admin(sign_in):
    return sign_in("admin")

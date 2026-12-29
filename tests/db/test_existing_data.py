"""The migration also has to work on a database that already holds rows from the original schema."""
import os

import psycopg
from psycopg import sql

from api.config import ROOT, database_conninfo
from api.migrate import migrate


def test_existing_people_and_faces_survive(test_database):
    name = os.environ["POSTGRES_DB"] + "_old"
    with psycopg.connect(database_conninfo(), autocommit=True) as admin:
        admin.execute(sql.SQL("drop database if exists {} with (force)").format(sql.Identifier(name)))
        admin.execute(sql.SQL("create database {}").format(sql.Identifier(name)))
        try:
            old = psycopg.conninfo.make_conninfo(database_conninfo(), dbname=name)
            with psycopg.connect(old, autocommit=True) as conn:
                conn.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
                conn.execute("insert into person (name, role) values ('Old teacher', 'teacher')")
                conn.execute("insert into face_template (person_id, embedding, source) values"
                             " (1, array_fill(0.1::real, array[512])::vector, 'upload')")
            assert migrate(old) == ["0001_movement_monitoring.sql", "0002_events_and_camera_state.sql", "0003_backups.sql", "0004_received_at.sql"]
            with psycopg.connect(old) as conn:
                assert conn.execute("select p.name, t.model_version from person p join face_template t on t.person_id = p.id"
                                    ).fetchall() == [("Old teacher", "unset")]
        finally:
            admin.execute(sql.SQL("drop database {} with (force)").format(sql.Identifier(name)))

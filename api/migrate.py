"""Apply db/schema.sql (on an empty database) and then every new file in db/migrations, in name order.

Runs when the API starts. By hand: python -m api.migrate
"""
import hashlib
import logging
from pathlib import Path

import psycopg

from .config import ROOT, database_conninfo

log = logging.getLogger("fpf.migrate")
LOCK = 7203115  # any fixed number: stops two processes migrating at once


def migrate(conninfo: str | None = None, folder: Path = ROOT / "db" / "migrations") -> list[str]:
    applied = []
    with psycopg.connect(conninfo or database_conninfo(), autocommit=True) as conn:
        conn.execute("select pg_advisory_lock(%s)", (LOCK,))
        with conn.transaction():
            if conn.execute("select to_regclass('public.person')").fetchone()[0] is None:
                conn.execute((ROOT / "db" / "schema.sql").read_text(encoding="utf-8"))
            conn.execute(
                "create table if not exists schema_migration"
                " (name text primary key, checksum text not null, applied_at timestamptz not null default now())")
        done = dict(conn.execute("select name, checksum from schema_migration").fetchall())
        for path in sorted(folder.glob("*.sql")):
            # read_text turns Windows line endings into \n, so a Windows checkout has the same checksum
            sql = path.read_text(encoding="utf-8")
            checksum = hashlib.sha256(sql.encode()).hexdigest()
            if path.name in done:
                if done[path.name] != checksum:
                    raise RuntimeError(f"{path.name} was changed after it was applied. Add a new migration instead.")
                continue
            with conn.transaction():
                conn.execute(sql)
                conn.execute("insert into schema_migration (name, checksum) values (%s, %s)", (path.name, checksum))
            log.info("applied migration %s", path.name)
            applied.append(path.name)
    return applied


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print("applied:", ", ".join(migrate()) or "nothing new")

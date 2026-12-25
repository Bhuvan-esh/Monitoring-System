"""Database access. `with db.transaction() as conn:` commits on success and rolls back on any error."""
from contextlib import contextmanager

from fastapi.encoders import jsonable_encoder
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import database_conninfo

_pool: ConnectionPool | None = None


def open_pool() -> None:
    global _pool
    _pool = ConnectionPool(
        database_conninfo(), min_size=1, max_size=10, open=False,
        kwargs={"row_factory": dict_row, "options": "-c timezone=UTC"},
    )
    _pool.open(wait=True, timeout=30)


def close_pool() -> None:
    global _pool
    if _pool:
        _pool.close()
        _pool = None


@contextmanager
def transaction():
    with _pool.connection() as conn:
        yield conn


def audit(conn, user: dict | None, action: str, entity: str, entity_id: int | None = None, **detail) -> None:
    """Write an audit row in the caller's transaction, so an action and its record stand or fall together."""
    conn.execute(
        "insert into audit_log (actor, admin_user_id, action, entity, entity_id, detail) values (%s, %s, %s, %s, %s, %s)",
        (user["username"] if user else "system", user["id"] if user else None, action, entity, entity_id, Jsonb(jsonable_encoder(detail))),
    )

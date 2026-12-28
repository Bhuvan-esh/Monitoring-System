"""What the backup service did last. Making and restoring backups happens on the server only (services/backup)."""
from fastapi import APIRouter

from .. import db
from ..auth import Admin

router = APIRouter(prefix="/backups", tags=["system"])


@router.get("")
def list_backups(_: Admin):
    """The newest 30 runs, newest first."""
    with db.transaction() as conn:
        return conn.execute("select at, ok, name, bytes, detail from backup_run order by at desc, id desc limit 30").fetchall()

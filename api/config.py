"""Settings: config/settings.yaml for defaults, environment variables for secrets (spec section 15)."""
import os
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parent.parent


@lru_cache
def settings() -> dict:
    with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        loaded = yaml.safe_load(f)
    ZoneInfo(loaded["college"]["timezone"])  # fail at startup, not on the first crossing
    return loaded


def database_conninfo() -> str:
    """Built from the POSTGRES_* values, so the password is written in one place only."""
    return make_conninfo(
        host=os.environ.get("POSTGRES_HOST", "db"),
        port=os.environ.get("POSTGRES_PORT", "5432"),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )


def cookie_secure() -> bool:
    """The sign-in cookie needs HTTPS unless COOKIE_SECURE=false, for development on one computer."""
    return os.environ.get("COOKIE_SECURE", "true").strip().lower() != "false"

"""Create the first administrator. Run it on the server computer:

    docker compose exec api python -m api.create_admin

It refuses once an active administrator exists; further accounts are made by that administrator.
"""
import getpass
import sys

import psycopg
from psycopg.rows import dict_row

from . import db
from .auth import check_new_password, hash_password
from .config import database_conninfo
from .migrate import migrate


def create_first_admin(username: str, password: str) -> int:
    username = username.strip().lower()
    if not username:
        raise ValueError("The username is empty")
    check_new_password(password)
    with psycopg.connect(database_conninfo(), row_factory=dict_row) as conn:
        conn.execute("lock table admin_user in share row exclusive mode")
        if conn.execute("select 1 from admin_user where role = 'admin' and active").fetchone():
            raise ValueError("An administrator already exists. Ask them to create your account.")
        try:
            user = conn.execute(
                "insert into admin_user (username, password_hash, role) values (%s, %s, 'admin') returning id, username",
                (username, hash_password(password))).fetchone()
        except psycopg.errors.UniqueViolation:
            raise ValueError("That username is taken") from None
        db.audit(conn, None, "user_created", "admin_user", user["id"], username=username, role="admin", first_admin=True)
    return user["id"]


def main() -> int:
    migrate()
    username = input("Username: ")
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat the password: "):
        print("The passwords do not match.", file=sys.stderr)
        return 1
    try:
        create_first_admin(username, password)
    except ValueError as err:
        print(err, file=sys.stderr)
        return 1
    print("Administrator created. You can sign in now.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

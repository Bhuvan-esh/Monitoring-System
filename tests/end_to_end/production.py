"""Checks the production setup as a whole: access, isolation, restarts, sudden stops, backup and restore.

    python tests/end_to_end/production.py

It builds the images and starts them as a separate project, "fpf-check", with its own empty data, passwords and port
(8444). The real system may keep running and is not touched. At the end the project and its data are deleted. The
pictures it sends are noise. Needs Docker and Python 3.11 or newer, nothing else. Takes a few minutes.

A sudden stop here means that Docker kills the containers without warning. A real power cut can only be tried by
pulling the plug.
"""
import http.cookiejar
import json
import os
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT, PORT = "fpf-check", 8444
URL = f"https://127.0.0.1:{PORT}"
SERVICES = ("db", "api", "vision", "web", "backup")
# The face models are used from the real system if it has downloaded them; they are only read.
MODELS = os.environ.get("MODELS_VOLUME", "fpf_models")
WORK = Path(tempfile.mkdtemp(prefix="fpf-check-"))
PASSWORD = secrets.token_hex(12)
MANY = 1500             # enough that a sudden stop falls in the middle of sending
done = 0


def compose(*args, stdin: str | None = None, ok: bool = True) -> str:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("COMPOSE_", "POSTGRES_", "WORKER_", "CAMERA_", "BACKUP_", "WEB_", "TLS_"))}
    run = subprocess.run(["docker", "compose", "-p", PROJECT, "--env-file", str(WORK / ".env"), "-f", "docker-compose.yml",
                          "-f", "docker-compose.prod.yml", "-f", str(WORK / "check.yml"), *args],
                         cwd=ROOT, env=env, input=(stdin or "").encode(), capture_output=True)      # bytes: no Windows line endings
    out, err = (part.decode("utf-8", "replace").replace("\r\n", "\n") for part in (run.stdout, run.stderr))
    if ok and run.returncode:
        raise AssertionError(f"docker compose {' '.join(args)[:80]} failed:\n{(out + err)[-1500:]}")
    return out + ("" if ok else err)


def check(what: str, fine) -> None:
    global done
    if not fine:
        raise AssertionError(what)
    done += 1
    print(f"  ok  {what}", flush=True)


def wait_for(what: str, test, seconds: int = 90) -> None:
    end = time.monotonic() + seconds
    while True:
        try:
            if test():
                return check(what, True)
        except (OSError, AssertionError, ValueError):
            pass
        if time.monotonic() > end:
            raise AssertionError(f"Not within {seconds} s: {what}")
        time.sleep(1)


class Browser:
    def __init__(self):
        trust = ssl.create_default_context()
        trust.check_hostname, trust.verify_mode = False, ssl.CERT_NONE      # its own certificate; checked separately
        self.cookies = http.cookiejar.CookieJar()
        self.open = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=trust),
                                                urllib.request.HTTPCookieProcessor(self.cookies)).open

    def ask(self, path: str, body=None, method: str | None = None):
        request = urllib.request.Request(URL + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json"})
        try:
            with self.open(request, timeout=30) as reply:
                return reply.status, reply.read(), reply.headers
        except urllib.error.HTTPError as err:
            return err.code, err.read(), err.headers

    def sign_in(self) -> int:
        return self.ask("/api/auth/login", {"username": "check", "password": PASSWORD})[0]


def python(service: str, code: str, *args) -> str:
    return compose("exec", "-T", service, "python", "-", *map(str, args), stdin=code)


def sql(query: str) -> str:
    return compose("exec", "-T", "db", "psql", "-XAtq", "-U", "attendance", "attendance", "-c", query).strip()


def reach(service: str, host: str, port: int) -> bool:
    """Can this container open a connection there?"""
    script = f"timeout 4 bash -c 'exec 3<>/dev/tcp/{host}/{port}' 2>/dev/null && echo yes || echo no"
    return "yes" in compose("exec", "-T", service, "bash", "-c", script)


FILL = """
import base64, os, sys, time, uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from services.vision.models import VERSION
from services.vision.outbox import Outbox
box, start = Outbox(Path("/outbox")), datetime.now(timezone.utc) - timedelta(seconds=int(sys.argv[2]))
for n in range(int(sys.argv[1])):
    picture = base64.b64encode(b"\\xff\\xd8\\xff" + os.urandom(4000)).decode()
    box.add({"key": uuid.uuid4().hex, "camera_id": 1, "at": (start + timedelta(seconds=n / 10)).isoformat(), "direction": "IN",
             "rule": "door_line", "track_id": n, "together_with": [], "light": "BRIGHT", "model_version": VERSION,
             "snapshot": picture, "faces": []})
"""
PICTURES = """
import hashlib
from pathlib import Path
print("\\n".join(sorted(f"{p.name} {hashlib.sha256(p.read_bytes()).hexdigest()}" for p in Path("/images").iterdir())))
"""


def state() -> tuple[str, str]:
    return sql("select event_key, ts, snapshot_path from movement_event order by id"), python("api", PICTURES)


def events() -> int:
    return int(sql("select count(*) from movement_event"))


def every_picture_is_there() -> bool:
    named = set(sql("select unnest(array[snapshot_path, crop_path]) from movement_event").split())
    return bool(named) and named <= {line.split()[0] for line in python("api", PICTURES).splitlines()}


def up(*services) -> None:
    compose("up", "-d", "--no-build", "--wait", *services)


def access(browser: Browser) -> None:
    print("Access")
    published = [line for line in compose("ps", "--format", "{{.Service}} {{.Ports}}").splitlines() if "->" in line]
    check(f"only the web server opens a port, on this computer only: {published}",
          len(published) == 1 and published[0].startswith("web ") and published[0].count("->") == 1 and "127.0.0.1:" in published[0])
    code, page, headers = browser.ask("/")
    check("the dashboard opens over HTTPS", code == 200 and b"Faculty Movement" in page)
    check("the page may load nothing from elsewhere", "default-src 'self'" in headers["Content-Security-Policy"] and "127.0.0.1" not in headers["Content-Security-Policy"])
    names = compose("exec", "-T", "web", "openssl", "x509", "-in", "/tls/fpf.crt", "-noout", "-ext", "subjectAltName")
    check("the certificate names the addresses in WEB_NAMES", "192.0.2.10" in names and "gate.example" in names)
    for path in ("/internal/config", "/internal/crossings", "/api/../internal/config", "/api/..%2finternal/config", "/api//..//internal/config",
                 "/%69nternal/config", "/api/docs", "/api/openapi.json", "/.env", "/certificate.sh"):
        check(f"closed: {path}", browser.ask(path)[0] in (400, 404))
    check("records need a sign-in", browser.ask("/api/stats/today")[0] == 401)
    compose("exec", "-T", "api", "python", "-m", "api.create_admin", stdin=f"check\n{PASSWORD}\n{PASSWORD}\n")
    check("the administrator can sign in", browser.sign_in() == 200)
    check("the sign-in cookie is sent over HTTPS only", all(c.secure for c in browser.cookies) and len(browser.cookies) == 1)
    check("records open after the sign-in", browser.ask("/api/stats/today")[0] == 200)
    code, body, _ = browser.ask("/api/live/1.mjpg")
    check("live view says that the camera is off", code == 503 and b"switched off" in body)

    print("Isolation")
    for service, host, port, allowed in (
            ("api", "db", 5432, True), ("api", "vision", 8100, True), ("vision", "api", 8000, True), ("web", "api", 8000, True),
            ("backup", "db", 5432, True), ("vision", "db", 5432, False), ("web", "db", 5432, False), ("web", "vision", 8100, False),
            ("backup", "vision", 8100, False), ("api", "1.1.1.1", 443, False), ("db", "1.1.1.1", 443, False), ("backup", "1.1.1.1", 443, False)):
        check(f"{service} {'reaches' if allowed else 'cannot reach'} {host}", reach(service, host, port) == allowed)
    for service in ("api", "vision", "web", "backup"):
        check(f"{service} does not run with a writable system",
              "no" in compose("exec", "-T", service, "sh", "-c", "touch /usr/check 2>/dev/null && echo yes || echo no"))
    logs = compose("logs", "--no-log-prefix", "api", "vision", "web", "backup")
    secret = [v for v in re.findall(r"(?:PASSWORD|SECRET)=(\S+)", (WORK / ".env").read_text()) + [PASSWORD]]
    check("no password appears in the logs", not any(s in logs for s in secret))
    lines = [line for line in compose("logs", "--no-log-prefix", "api", "vision").splitlines() if line.strip()]
    check("backend and vision worker log one JSON object per line", lines and all(json.loads(line)["service"] for line in lines))


def sudden_stops(browser: Browser) -> None:
    print("Restarts and sudden stops")
    compose("stop", "api")
    python("vision", FILL, 5, 9900)
    compose("kill", "-s", "KILL", "vision")
    up("vision")
    check("crossings wait on disk while the backend is away", python("vision", "from pathlib import Path; print(len(list(Path('/outbox').glob('*.json'))))").strip() == "5")
    up("api")
    wait_for("all 5 arrive after the restart", lambda: events() == 5)
    wait_for("the web server finds the restarted backend, and the sign-in still holds", lambda: browser.ask("/api/stats/today")[0] == 200)

    expected = 5
    for victims in (("api",), ("db",), ("vision",), SERVICES):
        compose("stop", "api")
        python("vision", FILL, MANY, 9000 - expected)
        expected += MANY
        compose("restart", "vision")          # the worker looks for waiting crossings when it starts
        compose("start", "api")
        before = expected - MANY
        end = time.monotonic() + 60
        while (stored := events()) <= before and time.monotonic() < end:
            pass
        compose("kill", "-s", "KILL", *victims)
        up()
        print(f"      killed {' and '.join(victims)} soon after {stored - before} of {MANY} crossings were stored")
        wait_for("nothing is lost and nothing is stored twice", lambda: events() == expected)
        time.sleep(1)
        check("no crossing was stored twice or refused", events() == expected
              and python("vision", "from pathlib import Path; print(len(list(Path('/outbox').rglob('*.json'))))").strip() == "0")
        check("every picture an event names is there", every_picture_is_there())

    def starts(service: str) -> str:
        box = compose("ps", "-q", service).strip()
        return subprocess.run(["docker", "inspect", "-f", "{{.RestartCount}}", box], capture_output=True, text=True).stdout.strip()
    for service in SERVICES:
        before = starts(service)
        compose("exec", "-T", *(("-u", "postgres") if service == "db" else ()), service, "bash", "-c", "kill -INT 1", ok=False)
        wait_for(f"{service} starts again by itself after it ended", lambda: starts(service) != before)
    up()
    wait_for("the dashboard works again", lambda: browser.ask("/api/stats/today")[0] == 200)


def backup_and_restore(browser: Browser) -> None:
    print("Backup and restore")
    compose("exec", "-T", "backup", "backup", "now")
    names = compose("exec", "-T", "backup", "backup", "list").split()
    code, body, _ = browser.ask("/api/backups")
    check("the backup is listed on the dashboard", code == 200 and json.loads(body)[0]["name"] == names[-1] and json.loads(body)[0]["ok"])
    folder = WORK / "backups" / names[-1]
    check("the backup is encrypted", not (folder / "database.gpg").read_bytes().startswith(b"PGDMP") and b"movement_event" not in (folder / "database.gpg").read_bytes())
    before = state()

    check("a restore is refused while the system runs", "in use" in compose("run", "--rm", "--no-deps", "-T", "restore", names[-1], ok=False))
    compose("down")
    for volume in ("pgdata", "images"):         # only this check's own data
        subprocess.run(["docker", "volume", "rm", f"{PROJECT}_{volume}"], check=True, capture_output=True)
    up("db")
    check("the database and pictures are really gone", sql("select count(*) from movement_event") == "0")
    wrong = compose("run", "--rm", "--no-deps", "-T", "-e", f"BACKUP_PASSWORD={'x' * 24}", "restore", names[-1], ok=False)
    check("without the password it cannot be opened", "decryption failed" in wrong or "Bad session key" in wrong)
    print("      " + compose("run", "--rm", "-T", "restore", names[-1]).strip()[-160:])
    up()
    check("every event and picture is back, unchanged", state() == before)
    check("old sign-ins no longer work", browser.ask("/api/stats/today")[0] == 401)
    check("the account and its password are back", browser.sign_in() == 200)
    compose("stop", "api")
    python("vision", FILL, 5, 1000)
    compose("restart", "vision")
    count = events()
    up("api")
    wait_for("new crossings are recorded after the restore", lambda: events() == count + 5)

    print("Backup trouble")
    good = compose("exec", "-T", "backup", "backup", "list")
    broken = compose("exec", "-T", "-e", "PGPASSWORD=wrong", "backup", "backup", "now", ok=False)
    check("a backup that fails says why, and does not count as one", "password authentication failed" in broken
          and compose("exec", "-T", "backup", "backup", "list") == good)
    compose("exec", "-T", "backup", "sh", "-c", "for d in /backups/fpf-*Z; do mv $d $d.away; done")     # as if none had been made
    wait_for("a missed backup is made up for by itself", lambda: compose("exec", "-T", "backup", "backup", "list").strip(), 120)


def main() -> int:
    (WORK / "backups").mkdir()
    (WORK / ".env").write_text("\n".join((
        f"POSTGRES_PASSWORD={secrets.token_hex(16)}", f"WORKER_SECRET={secrets.token_hex(24)}", f"BACKUP_PASSWORD={secrets.token_hex(16)}",
        f"BACKUP_DIR={(WORK / 'backups').as_posix()}", f"WEB_PORT={PORT}", "WEB_NAMES=192.0.2.10,gate.example", "CAMERA_LIVE=false", "COOKIE_SECURE=false")))
    (WORK / "check.yml").write_text(os.environ.get("CHECK_EXTRA", "services: {}\n") + f"volumes:\n  models: {{ external: true, name: {MODELS} }}\n")
    if subprocess.run(["docker", "volume", "inspect", MODELS], capture_output=True).returncode:
        print(f"Start the vision worker once first: there is no volume {MODELS} with the face models.")
        return 1
    started, problem = time.monotonic(), None
    try:
        if os.environ.get("NO_BUILD") != "1":
            print("Building the images...", flush=True)
            compose("build", *(s for s in SERVICES if s != "db"))
        up()
        check("everything starts healthy, including the first checked backup", True)
        browser = Browser()
        access(browser)
        sudden_stops(browser)
        backup_and_restore(browser)
    except (AssertionError, OSError, subprocess.SubprocessError) as err:
        problem = err
        print(f"FAILED: {err}\n" + compose("ps", "-a", ok=False)[-1500:] + compose("logs", "--tail", "15", ok=False)[-5000:])
    finally:
        if problem and "--keep" in sys.argv:
            print(f"Left running for a look. Its settings are in {WORK}")
        else:
            compose("--profile", "restore", "down", "-v", "--remove-orphans", ok=False)
            shutil.rmtree(WORK, ignore_errors=True)
    print(f"{done} checks passed{', then one FAILED' if problem else ''} in {time.monotonic() - started:.0f} s")
    return 1 if problem else 0


if __name__ == "__main__":
    sys.exit(main())

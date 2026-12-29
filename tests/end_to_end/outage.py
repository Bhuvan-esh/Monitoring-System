"""Checks what happens when the camera goes away, with a real video stream over RTSP (spec 17.1 and 18.8).

    python tests/end_to_end/outage.py

It starts a stand-in camera that shows a moving test pattern (H.265, with a login, like the real one), and the database,
backend and vision worker as a separate project, "fpf-outage", with its own empty data. The real system and the real camera
are not touched. Needs Docker and Python 3.11 or newer; downloads the video server "mediamtx" once. Takes about 6 minutes.
"""
import re
import secrets
import shutil
import subprocess
import sys
import time

import production as p
from production import check, compose, sql, wait_for

p.PROJECT = "fpf-outage"
SERVICES = ("db", "api", "vision")
USER, LOGIN = "gate", "Aa1&" + secrets.token_hex(6) + "$x#"         # characters that a settings file could spoil
MOST = 60                       # seconds until the picture is back (proposed target)
GATE = """
logLevel: info
rtspTransports: [tcp]
rtspAuthMethods: [digest]
rtmp: no
hls: no
webrtc: no
srt: no
moq: no
authInternalUsers:
  - {{ user: {user}, pass: '{login}', permissions: [{{ action: read }}] }}
  - {{ user: any, ips: ['127.0.0.1', '::1'], permissions: [{{ action: publish }}] }}
paths:
  cam:
    runOnInit: ffmpeg -loglevel error -re -f lavfi -i testsrc2=size=1280x720:rate=10 -c:v libx265 -preset ultrafast -x265-params keyint=20:log-level=error -pix_fmt yuv420p -f rtsp rtsp://127.0.0.1:8554/cam
    runOnInitRestart: yes
"""


def camera(column: str) -> str:
    return sql(f"select {column} from camera")


def status() -> str:
    return camera("stream_status")


def alerts(kind: str, state: str = "open") -> int:
    return int(sql(f"select count(*) from alert where alert_type = '{kind}' and status = '{state}'"))


def seen_since(moment: str) -> bool:
    return status() == "online" and camera(f"last_connected_at > '{moment}'") == "t"


def back_within(what: str, begun: float) -> None:
    now = sql("select now()")
    wait_for(f"{what}: the picture is back", lambda: seen_since(now), MOST + 30)
    took = time.monotonic() - begun
    print(f"      after {took:.0f} s")
    check(f"{what}: that took at most {MOST} s", took <= MOST)


def attempts() -> int:
    """How often the vision worker has connected to the stand-in camera."""
    return len(re.findall(r"\[conn (?!127\.)[^\]]+\] opened", compose("logs", "gate")))


def settings(login: str) -> None:
    (p.WORK / ".env").write_text("\n".join((
        f"POSTGRES_PASSWORD={secrets_[0]}", f"WORKER_SECRET={secrets_[1]}", "BACKUP_PASSWORD=not-used", f"BACKUP_DIR={p.WORK.as_posix()}",
        "CAMERA_LIVE=true", "CAMERA_SOURCE=rtsp://gate:8554/cam", f"CAMERA_USERNAME={USER}", f"CAMERA_PASSWORD='{login}'")))


def run() -> None:
    compose("up", "-d", "--no-build", "--wait", *SERVICES, "gate")
    wait_for("the video arrives, with a login that contains &, $ and #", lambda: status() == "online")
    check("its size is known", camera("width || 'x' || height") == "1280x720")
    sql("insert into person (faculty_id, name, role) values ('TEST1', 'Made-up Person', 'faculty');"
        " insert into movement_session (person_id, check_in_at, status) select id, now(), 'open' from person")

    print("The camera loses power")
    compose("kill", "gate")
    wait_for("the dashboard learns that there is no picture", lambda: status() == "offline", 40)
    wait_for("one alert for the camera", lambda: alerts("camera_fault") == 1, 130)
    check("one alert for the person who was inside", alerts("camera_gap") == 1)
    time.sleep(35)
    check("a longer outage raises no further alerts", (alerts("camera_fault"), alerts("camera_gap")) == (1, 1))
    begun = time.monotonic()
    compose("start", "gate")
    back_within("after the power cut", begun)
    wait_for("the camera alert closes by itself", lambda: alerts("camera_fault") == 0 and alerts("camera_fault", "resolved") == 1, 60)
    check("the person is still recorded inside, and the other alert waits for a decision",
          sql("select status from movement_session") == "open" and alerts("camera_gap") == 1)

    print("The picture freezes")
    compose("pause", "gate")
    wait_for("a frozen picture counts as no picture", lambda: status() == "offline", 60)
    begun = time.monotonic()
    compose("unpause", "gate")
    back_within("after the freeze", begun)

    print("The network is cut")
    worker = compose("ps", "-q", "vision").strip()
    subprocess.run(["docker", "network", "disconnect", f"{p.PROJECT}_camera", worker], check=True, capture_output=True)
    wait_for("without the network there is no picture", lambda: status() == "offline", 60)
    begun = time.monotonic()
    subprocess.run(["docker", "network", "connect", f"{p.PROJECT}_camera", worker], check=True, capture_output=True)
    back_within("after the network cut", begun)

    print("The login is wrong")
    settings("wrong" + LOGIN)
    before = attempts()
    compose("up", "-d", "--no-build", "--wait", "vision")
    wait_for("the refused login is shown", lambda: status() == "login_refused", 60)
    time.sleep(40)
    check(f"it was tried once only, so the camera does not lock the account ({attempts() - before} connection)", attempts() - before == 1)
    settings(LOGIN)
    compose("up", "-d", "--no-build", "--wait", "vision")
    wait_for("with the right login the picture is back", lambda: status() == "online")
    logs = compose("logs", "vision", "api")
    check("the camera's password is in no log", LOGIN not in logs and LOGIN[4:16] not in logs)


def main() -> int:
    (p.WORK / "gate.yml").write_text(GATE.format(user=USER, login=LOGIN))
    settings(LOGIN)
    (p.WORK / "check.yml").write_text(p.os.environ.get("CHECK_EXTRA", "services:\n") + f"""  gate:
    image: bluenviron/mediamtx:1-ffmpeg
    networks: [camera]
    volumes: ["{(p.WORK / 'gate.yml').as_posix()}:/mediamtx.yml:ro"]
volumes:
  models: {{ external: true, name: {p.MODELS} }}
""")
    if subprocess.run(["docker", "volume", "inspect", p.MODELS], capture_output=True).returncode:
        print(f"Start the vision worker once first: there is no volume {p.MODELS} with the face models.")
        return 1
    started, problem = time.monotonic(), None
    try:
        if p.os.environ.get("NO_BUILD") != "1":
            print("Building the images...", flush=True)
            compose("build", "api", "vision")
        run()
    except (AssertionError, OSError, subprocess.SubprocessError) as err:
        problem = err
        print(f"FAILED: {err}\n" + compose("ps", "-a", ok=False)[-1500:] + compose("logs", "--tail", "15", ok=False)[-5000:].replace(LOGIN, "***"))
    finally:
        compose("unpause", ok=False)
        compose("down", "-v", "--remove-orphans", ok=False)         # only this check's own data
        shutil.rmtree(p.WORK, ignore_errors=True)
    print(f"{p.done} checks passed{', then one FAILED' if problem else ''} in {time.monotonic() - started:.0f} s")
    return 1 if problem else 0


secrets_ = secrets.token_hex(16), secrets.token_hex(24)
if __name__ == "__main__":
    sys.exit(main())

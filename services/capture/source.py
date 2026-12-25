"""Where the video comes from: CAMERA_SOURCE is a recorded file or an rtsp:// address (spec 15.2).

The login is kept in CAMERA_USERNAME and CAMERA_PASSWORD, so a password may contain any character and
the address can be shown without it. Used by scripts/test_stream.py and live_view.py, and later by the vision worker.
Only open_video needs OpenCV.
"""
import hashlib
import os
import re
import secrets
import socket
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, urlsplit


class CameraError(Exception):
    """A problem described in words that can be shown to the person. Never contains the password."""


class LoginRefused(CameraError):
    """Wrong username or password. Do not retry by itself: the camera may lock the account."""


def default_env_file() -> Path:
    return Path(os.environ.get("COMPOSE_ENV_FILES", "").split(",")[0] or Path.home() / "fpf-private" / ".env")


def read_env_file(path: Path) -> dict[str, str]:
    """The simple KEY=value form of .env. Quotes around a value are optional."""
    values = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        else:
            value = re.split(r"\s+#", value, maxsplit=1)[0]
        values[key.strip()] = value
    return values


@dataclass(frozen=True, repr=False)
class Source:
    address: str
    username: str = ""
    password: str = ""

    def __repr__(self):  # a dataclass would print the password
        return f"Source({self.address!r})"

    @property
    def is_rtsp(self) -> bool:
        return self.address.lower().startswith(("rtsp://", "rtsps://"))

    @property
    def open_url(self) -> str:
        """What OpenCV opens. Contains the password: never print or log it."""
        if not self.is_rtsp or not self.username:
            return self.address
        scheme, rest = self.address.split("://", 1)
        return f"{scheme}://{quote(self.username, safe='')}:{quote(self.password, safe='')}@{rest}"


def source_from(env: dict[str, str]) -> Source:
    address = env.get("CAMERA_SOURCE", "").strip()
    if not address:
        raise CameraError("CAMERA_SOURCE is empty. Set it to rtsp://<camera IP>:554/ or to a video file.")
    source = Source(address, env.get("CAMERA_USERNAME", ""), env.get("CAMERA_PASSWORD", ""))
    if source.is_rtsp:
        parts = urlsplit(address)
        if "@" in parts.netloc:
            raise CameraError("Take the username and password out of CAMERA_SOURCE. Put them in CAMERA_USERNAME and CAMERA_PASSWORD.")
        try:
            valid = bool(parts.hostname) and "<" not in address and (parts.port or 554)
        except ValueError:
            valid = False
        if not valid:
            raise CameraError("CAMERA_SOURCE is not a complete address. It should look like rtsp://192.168.1.50:554/")
    return source


def load_source(env_file: Path) -> Source:
    if not env_file.is_file():
        raise CameraError(f"There is no settings file at {env_file}")
    source = source_from(read_env_file(env_file))
    if not source.is_rtsp and not Path(source.address).is_file():
        raise CameraError(f"The video file {source.address} does not exist.")
    return source


def open_video(source: Source):
    """Open the video. Returns the OpenCV module and the open video, which the caller must release."""
    # Set before OpenCV loads: TCP transport, and no library messages, which could show the password.
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "rtsp_transport;tcp"
    os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"
    os.environ["OPENCV_LOG_LEVEL"] = "SILENT"
    try:
        import cv2
    except ImportError:
        raise CameraError("Reading the video needs OpenCV:  python -m pip install opencv-python-headless") from None
    options = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 10000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 10000]
    video = cv2.VideoCapture(source.open_url, cv2.CAP_FFMPEG, options)
    if not video.isOpened():
        video.release()
        raise CameraError("The video did not open.")
    return cv2, video


def _challenge(headers: list[tuple[str, str]]) -> tuple[str, dict]:
    offers = [v for k, v in headers if k == "www-authenticate"]
    for scheme in ("digest", "basic"):
        for offer in offers:
            if offer.lower().startswith(scheme):
                fields = {k.lower(): a or b for k, a, b in re.findall(r'(\w+)=(?:"([^"]*)"|([^\s,]+))', offer)}
                if scheme == "basic" or fields.get("algorithm", "MD5").upper() in ("MD5", "SHA-256"):
                    return scheme, fields
    raise CameraError("The camera asks for a sign-in method this test does not know.")


def _authorization(source: Source, url: str, scheme: str, f: dict) -> str:
    if scheme == "basic":
        import base64
        return "Basic " + base64.b64encode(f"{source.username}:{source.password}".encode()).decode()
    algorithm = f.get("algorithm", "MD5").upper()

    def h(text):
        return hashlib.new("sha256" if algorithm == "SHA-256" else "md5", text.encode()).hexdigest()
    a1, a2 = h(f"{source.username}:{f.get('realm', '')}:{source.password}"), h(f"DESCRIBE:{url}")
    parts = {"username": source.username, "realm": f.get("realm", ""), "nonce": f.get("nonce", ""), "uri": url}
    extra = ""
    if "auth" in f.get("qop", ""):
        cnonce = secrets.token_hex(8)
        parts |= {"response": h(f"{a1}:{parts['nonce']}:00000001:{cnonce}:auth:{a2}"), "cnonce": cnonce}
        extra = ", qop=auth, nc=00000001"
    else:
        parts["response"] = h(f"{a1}:{parts['nonce']}:{a2}")
    if "opaque" in f:
        parts["opaque"] = f["opaque"]
    if "algorithm" in f:
        extra += f", algorithm={algorithm}"
    return "Digest " + ", ".join(f'{k}="{v}"' for k, v in parts.items()) + extra


def probe(source: Source, timeout: float = 6) -> str:
    """Ask the camera to describe its stream and return the video codec.

    Signs in at most once: these cameras lock an account after a few wrong passwords.
    """
    parts = urlsplit(source.address)
    host, port = parts.hostname, parts.port or 554
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except socket.gaierror:
        raise CameraError(f"The name {host} is not known on this network. Use the camera's IP address.") from None
    except ConnectionRefusedError:
        raise CameraError(f"{host} answers, but not on port {port}. Check the RTSP port in the camera's network settings.") from None
    except OSError:
        raise CameraError(f"No answer from {host}. Check that this computer is on the college network and the camera is on.") from None

    with sock, sock.makefile("rb") as reply:
        def describe(cseq: int, authorization: str | None = None):
            lines = [f"DESCRIBE {source.address} RTSP/1.0", f"CSeq: {cseq}", "Accept: application/sdp", "User-Agent: fpf"]
            if authorization:
                lines.append(f"Authorization: {authorization}")
            sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
            status = reply.readline(4096).decode(errors="replace").split(None, 2)
            if len(status) < 2 or not status[0].startswith("RTSP/") or not status[1].isdigit():
                raise CameraError(f"Port {port} on {host} is open, but it is not a video stream (RTSP) port.")
            headers = []
            while (line := reply.readline(8192).decode(errors="replace").strip()):
                name, _, value = line.partition(":")
                headers.append((name.strip().lower(), value.strip()))
            length = dict(headers).get("content-length", "0")
            body = reply.read(min(int(length), 65536)) if length.isdigit() else b""
            return int(status[1]), headers, body.decode(errors="replace")
        try:
            code, headers, body = describe(1)
            if code == 401:
                if not source.username:
                    raise CameraError("The camera needs a login. Set CAMERA_USERNAME and CAMERA_PASSWORD.")
                code, headers, body = describe(2, _authorization(source, source.address, *_challenge(headers)))
        except OSError:
            raise CameraError(f"{host} accepted the connection and then stopped answering.") from None
    if code in (401, 403):
        raise LoginRefused("The camera refused the username or password. Correct it before trying again: "
                          "several wrong attempts can lock the account.")
    if code == 404:
        raise CameraError("The login works or is not needed, but there is no stream at this address. "
                          "Try the other address in the README (the part after the port).")
    if code != 200:
        raise CameraError(f"The camera answered with error {code}.")
    video = body[body.find("m=video"):] if "m=video" in body else ""
    codec = re.search(r"a=rtpmap:\d+ ([\w.-]+)/", video)
    if not codec:
        raise CameraError("The camera answered, but this address has no video.")
    return codec.group(1).upper()

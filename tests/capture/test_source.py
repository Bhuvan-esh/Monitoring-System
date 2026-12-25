"""Camera sign-in rules, checked against a small stand-in for the camera."""
import hashlib
import re
import socketserver
import threading

import pytest

from services.capture.source import CameraError, LoginRefused, Source, probe, read_env_file, source_from

PASSWORD = "p@ss:w/rd #1$x"
SDP = "v=0\r\nm=video 0 RTP/AVP 96\r\na=rtpmap:96 H264/90000\r\n"


def md5(text):
    return hashlib.md5(text.encode()).hexdigest()


@pytest.fixture
def camera():
    """Accepts admin / PASSWORD on / with Digest sign-in, and records every request."""
    requests = []

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            while line := self.rfile.readline().decode():
                headers = ""
                while (header := self.rfile.readline().decode()).strip():
                    headers += header
                requests.append(headers)
                url = line.split()[1]
                sent = dict(re.findall(r'(\w+)="([^"]*)"', headers))
                good = md5(f"{md5(f'admin:cam:{PASSWORD}')}:n1:{md5(f'DESCRIBE:{url}')}")
                if sent.get("response") != good:
                    reply = '401 Unauthorized\r\nWWW-Authenticate: Digest realm="cam", nonce="n1"\r\n\r\n'
                elif not url.endswith(":%d/" % self.server.server_address[1]):
                    reply = "404 Not Found\r\n\r\n"
                else:
                    reply = f"200 OK\r\nContent-Length: {len(SDP)}\r\n\r\n{SDP}"
                self.wfile.write(f"RTSP/1.0 {reply}".encode())

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        server.requests, server.address = requests, f"rtsp://127.0.0.1:{server.server_address[1]}/"
        yield server
        server.shutdown()


def test_password_with_special_characters_is_accepted(camera):
    assert probe(Source(camera.address, "admin", PASSWORD)) == "H264"


def test_wrong_password_is_sent_only_once(camera):
    with pytest.raises(LoginRefused):
        probe(Source(camera.address, "admin", "wrong"))
    assert sum("Authorization" in r for r in camera.requests) == 1


def test_missing_login_and_wrong_path_are_named(camera):
    with pytest.raises(CameraError, match="needs a login"):
        probe(Source(camera.address))
    with pytest.raises(CameraError, match="no stream at this address"):
        probe(Source(camera.address + "other", "admin", PASSWORD))


def test_settings_file_keeps_special_characters(tmp_path):
    env = tmp_path / ".env"
    env.write_text(f"CAMERA_SOURCE=rtsp://192.0.2.1:554/\nCAMERA_USERNAME=admin  # note\nCAMERA_PASSWORD='{PASSWORD}'\n")
    source = source_from(read_env_file(env))
    assert (source.username, source.password) == ("admin", PASSWORD)


def test_password_is_not_shown_and_not_allowed_in_the_address():
    assert PASSWORD not in repr(Source("rtsp://192.0.2.1/", "admin", PASSWORD))
    with pytest.raises(CameraError) as err:
        source_from({"CAMERA_SOURCE": "rtsp://admin:hidden@192.0.2.1/"})
    assert "hidden" not in str(err.value)

"""Show the camera (or a recorded video) from .env on the dashboard's Live view:

    python scripts/live_view.py

Browsers cannot play RTSP, so this sends the picture as MJPEG to this computer only. The camera login
stays here and never reaches the page. It connects to the camera only while someone is watching.
Stop it with Ctrl+C. For development, until the vision worker provides the picture.
"""
import argparse
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from services.capture.source import (  # noqa: E402
    CameraError, LoginRefused, default_env_file, load_source, open_video, probe)

PATH = "/cam1.mjpg"
MAX_WIDTH = 1280
FPS = 10
STALE_AFTER = 5  # seconds without a new picture before viewers are told


class Camera:
    """One connection to the camera, shared by every viewer."""

    def __init__(self, source):
        self.source = source
        self.changed = threading.Condition()
        self.viewers = 0
        self.running = False
        self.number, self.jpeg = 0, b""
        self.error = ""
        self.login_refused = False

    def join(self):
        with self.changed:
            self.viewers += 1
            # A refused login is never tried again by itself: the camera would lock the account.
            if not self.running and not self.login_refused:
                self.running, self.error = True, ""
                threading.Thread(target=self._read, daemon=True).start()

    def leave(self):
        with self.changed:
            self.viewers -= 1

    def next(self, after: int, wait: float):
        """The next picture after number `after`. Raises CameraError if there is none."""
        with self.changed:
            self.changed.wait_for(lambda: self.number > after or not self.running, wait)
            if self.number > after:
                return self.number, self.jpeg
            raise CameraError(self.error or "The camera has stopped sending pictures.")

    def _read(self):
        video, error = None, ""
        try:
            if self.source.is_rtsp:
                probe(self.source)
            cv2, video = open_video(self.source)
            print("Camera connected.")
            file_fps = 0 if self.source.is_rtsp else (video.get(cv2.CAP_PROP_FPS) or 25)
            due = 0.0
            while self.viewers > 0:
                ok, frame = video.read()
                if not ok:
                    if self.source.is_rtsp:
                        raise CameraError("The camera stopped sending pictures.")
                    if not video.set(cv2.CAP_PROP_POS_FRAMES, 0) or not video.read()[0]:
                        raise CameraError("The video file cannot be read again from the start.")
                    continue
                if file_fps:
                    time.sleep(1 / file_fps)
                if time.monotonic() < due:
                    continue
                due = time.monotonic() + 1 / FPS
                height, width = frame.shape[:2]
                if width > MAX_WIDTH:
                    frame = cv2.resize(frame, (MAX_WIDTH, round(height * MAX_WIDTH / width)), interpolation=cv2.INTER_AREA)
                ok, data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    with self.changed:
                        self.number, self.jpeg = self.number + 1, data.tobytes()
                        self.changed.notify_all()
        except LoginRefused as err:
            self.login_refused = True
            error = f"{err} Then restart live_view.py."
        except CameraError as err:
            error = str(err)
        except Exception as err:  # the message could contain the address with the password
            error = f"The picture could not be read ({type(err).__name__})."
        finally:
            if video is not None:
                video.release()
            print(error or "Nobody is watching. Camera disconnected.")
            with self.changed:
                self.running, self.error = False, error
                self.changed.notify_all()


def handler(camera: Camera, pages: set[str]):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _refuse(self, code: int, text: str):
            body = text.encode()
            self.send_response(code)
            self._common("text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _common(self, content_type: str):
            origin = self.headers.get("Origin")
            if origin in pages:
                self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Cross-Origin-Resource-Policy", "same-site")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Type", content_type)

        def do_GET(self):
            # Only the dashboard may watch. Any other website open in this browser is turned away.
            if self.headers.get("Origin") not in pages:
                return self._refuse(403, "Open the camera from the dashboard.")
            if self.path.split("?")[0] != PATH:
                return self._refuse(404, "Not found")
            camera.join()
            try:
                self._send_pictures()
            except OSError:
                pass  # the viewer left
            finally:
                camera.leave()

        def _send_pictures(self):
            try:
                number, jpeg = camera.next(camera.number, 25)
            except CameraError as err:
                return self._refuse(503, str(err))
            self.connection.settimeout(10)
            self.send_response(200)
            self._common("multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            while True:
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpeg) + jpeg + b"\r\n")
                try:
                    number, jpeg = camera.next(number, STALE_AFTER)
                except CameraError:
                    return  # closing the stream tells the dashboard, which asks again and gets the reason
    return Handler


def main() -> int:
    options = argparse.ArgumentParser(description="Show the camera from .env on the dashboard")
    options.add_argument("--env", type=Path, default=default_env_file(), help="the .env file (default: %(default)s)")
    options.add_argument("--port", type=int, default=8890)
    options.add_argument("--dashboard-port", type=int, default=8000)
    args = options.parse_args()
    try:
        source = load_source(args.env)
    except CameraError as err:
        print(f"[failed] {err}", file=sys.stderr)
        return 1
    pages = {f"http://{host}:{args.dashboard_port}" for host in ("127.0.0.1", "localhost")}
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(Camera(source), pages))
    server.daemon_threads = True
    print(f"Ready for {source.address}\nIn the dashboard, open Cameras, choose MJPEG and save this stream URL:\n"
          f"  http://127.0.0.1:{args.port}{PATH}\nStop with Ctrl+C.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    sys.exit(main())

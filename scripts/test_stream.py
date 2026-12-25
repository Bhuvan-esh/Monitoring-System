"""Test the camera (or a recorded video) named in .env. Run it on the college network:

    python scripts/test_stream.py

Reads CAMERA_SOURCE, CAMERA_USERNAME and CAMERA_PASSWORD, says which step fails, and measures the
stream. Saves one picture beside the .env file, so it stays out of Git and OneDrive.
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from services.capture.source import CameraError, default_env_file, load_source, open_video, probe  # noqa: E402


def measure(source, seconds: float, picture: Path) -> None:
    cv2, video = open_video(source)
    try:
        ok, frame = video.read()
        if not ok:
            raise CameraError("The video opened but sent no picture.")
        height, width = frame.shape[:2]
        # The first frames can arrive in a burst, so let the stream settle before measuring.
        settle = time.monotonic() + (1 if source.is_rtsp else 0)
        while time.monotonic() < settle and ok:
            ok, frame = video.read()
        frames, start = 0, time.monotonic()
        last = frame
        while time.monotonic() - start < seconds:
            ok, frame = video.read()
            if not ok:
                break
            frames, last = frames + 1, frame
        elapsed = time.monotonic() - start
        if source.is_rtsp and not ok:
            raise CameraError(f"The stream stopped after {elapsed:.0f} seconds.")
        print(f"[ok] Picture size: {width} x {height}")
        if source.is_rtsp:
            print(f"[ok] Frame rate: {frames / elapsed:.1f} per second, measured over {elapsed:.0f} seconds")
        else:
            print(f"[ok] Frame rate written in the file: {video.get(cv2.CAP_PROP_FPS):.1f} per second")
        print(f"[ok] Brightness: {last.mean():.0f} of 255")
        encoded, data = cv2.imencode(".jpg", last)  # imwrite fails on some Windows paths
        if not encoded:
            raise CameraError("The picture could not be saved.")
        picture.write_bytes(data.tobytes())
        print(f"[ok] Picture saved: {picture}")
    finally:
        video.release()


def main() -> int:
    options = argparse.ArgumentParser(description="Test the camera named in .env")
    options.add_argument("--env", type=Path, default=default_env_file(), help="the .env file (default: %(default)s)")
    options.add_argument("--seconds", type=float, default=10, help="how long to measure")
    args = options.parse_args()
    try:
        source = load_source(args.env)
        print(f"Testing {source.address}")
        if source.is_rtsp:
            print(f"[ok] Camera reached and login accepted. Video format: {probe(source)}")
        measure(source, args.seconds, args.env.resolve().parent / "camera-test.jpg")
    except CameraError as err:
        print(f"[failed] {err}", file=sys.stderr)
        return 1
    print("The video source works.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

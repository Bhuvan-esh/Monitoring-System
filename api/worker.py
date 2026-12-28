"""Calls from the backend to the vision worker, over the private network (spec 11.9)."""
import json
import os
import urllib.error
import urllib.request

from fastapi import HTTPException

# No proxy: photos must go straight to the worker.
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
NOT_RUNNING = "The vision worker is not running or still starting. Try again in a few minutes."


def address(path: str) -> str:
    return os.environ.get("WORKER_URL", "http://vision:8100") + path


def secret() -> dict[str, str]:
    return {"X-Worker-Secret": os.environ.get("WORKER_SECRET", "")}


def reason(body: bytes) -> str:
    try:
        return str(json.loads(body)["detail"])
    except (ValueError, KeyError, TypeError):
        return "The vision worker refused the request"


def _ask(path: str, body: bytes = b"") -> bytes:
    request = urllib.request.Request(address(path), data=body, method="POST",
                                     headers=secret() | {"Content-Type": "application/octet-stream"})
    try:
        with _open(request, timeout=60) as reply:
            return reply.read()
    except urllib.error.HTTPError as err:
        if err.code == 409:
            raise HTTPException(409, reason(err.read())) from None
        raise HTTPException(502, f"The vision worker refused the request ({err.code})") from None
    except OSError:
        raise HTTPException(503, NOT_RUNNING) from None


def check_photo(photo: bytes) -> dict:
    """Quality checks for one photo and, if it passes, its embedding. Keep the embedding inside the backend."""
    return json.loads(_ask("/embed", photo))


def test_camera() -> dict:
    return json.loads(_ask("/camera/test"))


def snapshot() -> bytes:
    return _ask("/camera/snapshot")

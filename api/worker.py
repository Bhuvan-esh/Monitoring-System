"""Calls from the backend to the vision worker, over the private network (spec 11.9)."""
import json
import os
import urllib.error
import urllib.request

from fastapi import HTTPException

# No proxy: photos must go straight to the worker.
_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


def check_photo(photo: bytes) -> dict:
    """Quality checks for one photo and, if it passes, its embedding. Keep the embedding inside the backend."""
    request = urllib.request.Request(
        os.environ.get("WORKER_URL", "http://vision:8100") + "/embed", data=photo, method="POST",
        headers={"X-Worker-Secret": os.environ.get("WORKER_SECRET", ""), "Content-Type": "application/octet-stream"})
    try:
        with _open(request, timeout=60) as reply:
            return json.load(reply)
    except urllib.error.HTTPError as err:
        raise HTTPException(502, f"The face service refused the request ({err.code})") from None
    except (OSError, ValueError):
        raise HTTPException(503, "The face service is not running or still starting. Try again in a few minutes.") from None

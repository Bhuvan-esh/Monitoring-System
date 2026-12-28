"""Crossings wait here, on disk, until the backend confirms that it stored them (spec 17.2 and 5.4).

One file per crossing, named by crossing time, so sending in name order is sending in time order. A file is
complete or absent, also after a power cut. The folder holds pictures and embeddings and must be on an
encrypted disk. Each entry is deleted once the backend has it.
"""
import json
import logging
import os
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

log = logging.getLogger("vision.outbox")


class Refused(Exception):
    """The backend says this crossing itself is invalid. Sending it again cannot help."""


class Unavailable(Exception):
    """The backend could not take it now. Try again later."""


def _sync(folder: Path) -> None:
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Outbox:
    def __init__(self, folder: Path):
        self.folder, self.failed = Path(folder), Path(folder) / "failed"
        self.failed.mkdir(parents=True, exist_ok=True)
        for part in self.folder.glob("*.part"):      # left by a power cut while writing
            part.unlink()

    def add(self, message: dict) -> None:
        """Returns only when the crossing is safely on disk."""
        moment = round(datetime.fromisoformat(message["at"]).timestamp() * 1000)
        path = self.folder / f"{moment:015d}-{message['key']}.json"
        part = path.with_suffix(".part")
        with open(part, "w", encoding="utf-8") as f:
            json.dump(message, f)
            f.flush()
            os.fsync(f.fileno())
        part.replace(path)
        _sync(self.folder)

    def waiting(self) -> list[Path]:
        return sorted(self.folder.glob("*.json"))

    def send_all(self, send) -> int:
        """Send oldest first, one at a time, until the box is empty or the backend is unavailable.
        A refused crossing moves to the failed list, so it cannot block the ones behind it."""
        sent = 0
        for path in self.waiting():
            try:
                message = json.loads(path.read_text(encoding="utf-8"))
                send(message)
            except Unavailable:
                break
            except (Refused, ValueError) as err:
                log.error("Crossing %s was refused: %s", path.stem, err)
                path.replace(self.failed / path.name)
                _sync(self.failed)
            else:
                path.unlink()
                sent += 1
            _sync(self.folder)
        return sent


def to_backend(url: str, secret: str):
    """A `send` for Outbox.send_all that posts to the backend's /internal/crossings."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def send(message: dict) -> None:
        request = urllib.request.Request(url, data=json.dumps(message).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "X-Worker-Secret": secret})
        try:
            opener.open(request, timeout=30).close()
        except urllib.error.HTTPError as err:
            if err.code in (400, 413, 422):
                raise Refused(f"error {err.code}") from None
            raise Unavailable(f"error {err.code}") from None
        except OSError as err:
            raise Unavailable(type(err).__name__) from None
    return send

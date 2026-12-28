"""Snapshots and face crops, kept as files outside the project folder (spec 5.4). The database holds only their
names. Anything here that no event names any more is deleted by the clean-up job."""
import os
from pathlib import Path


def folder() -> Path:
    return Path(os.environ.get("IMAGE_DIR", "/images"))


def save(name: str, picture: bytes | None) -> str | None:
    if picture is None:
        return None
    folder().mkdir(parents=True, exist_ok=True)
    with open(folder() / name, "wb") as f:
        f.write(picture)
        f.flush()
        os.fsync(f.fileno())
    if os.name == "posix":      # the name too, or a power cut could lose the file after the event was stored
        entry = os.open(folder(), os.O_RDONLY)
        try:
            os.fsync(entry)
        finally:
            os.close(entry)
    return name


def remove(*names: str | None) -> None:
    for name in filter(None, names):
        (folder() / Path(name).name).unlink(missing_ok=True)

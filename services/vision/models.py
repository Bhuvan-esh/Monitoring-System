"""The face models: InsightFace buffalo_l (non-commercial research licence, see spec 20.8).

Downloaded once into MODEL_DIR and checked against known SHA-256 values before use:
    python -m services.vision.models
"""
import hashlib
import logging
import os
import tempfile
import urllib.request
import zipfile
from pathlib import Path

URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
FILES = {
    "det_10g.onnx": "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91",
    "w600k_r50.onnx": "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43",
}
# Stored with every embedding. Embeddings from different versions must never be compared. Change it when
# the models, the face alignment or the way pixels are prepared changes.
VERSION = "buffalo_l-v0.7/det_10g+w600k_r50/1"

log = logging.getLogger("vision.models")


def folder() -> Path:
    return Path(os.environ.get("MODEL_DIR", "/models"))


def _is_good(path: Path, sha256: str) -> bool:
    if not path.is_file():
        return False
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == sha256


def ensure() -> dict[str, Path]:
    """The model files by name, downloading them (276 MB) if they are missing or damaged."""
    target = folder()
    paths = {name: target / name for name in FILES}
    if all(_is_good(paths[name], sha) for name, sha in FILES.items()):
        return paths
    target.mkdir(parents=True, exist_ok=True)
    log.info("Downloading the face models. This happens once.")
    with tempfile.TemporaryDirectory(dir=target) as temp:
        archive = Path(temp) / "buffalo_l.zip"
        with urllib.request.urlopen(URL, timeout=60) as reply, open(archive, "wb") as out:
            while block := reply.read(1 << 20):
                out.write(block)
        with zipfile.ZipFile(archive) as z:
            for entry in z.namelist():
                name = entry.rsplit("/", 1)[-1]
                if name in FILES:
                    part = Path(temp) / name
                    part.write_bytes(z.read(entry))
                    if not _is_good(part, FILES[name]):
                        raise RuntimeError(f"The downloaded {name} is not the expected file")
                    part.replace(paths[name])
    missing = [name for name, path in paths.items() if not path.is_file()]
    if missing:
        raise RuntimeError(f"The download did not contain {', '.join(missing)}")
    log.info("Face models ready.")
    return paths


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ensure()

"""The models. Faces: InsightFace buffalo_l (non-commercial research licence). People: Ultralytics YOLO11n
(AGPL-3.0). Both licences must be reviewed before deployment (spec 20.8).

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

FACES_URL = "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip"
FILES = {
    "det_10g.onnx": "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91",
    "w600k_r50.onnx": "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43",
}
# Stored with every embedding. Embeddings from different versions must never be compared. Change it when
# the models, the face alignment or the way pixels are prepared changes.
VERSION = "buffalo_l-v0.7/det_10g+w600k_r50/1"

PEOPLE_URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n.onnx"
PEOPLE_FILE = "yolo11n.onnx"
PEOPLE_SHA256 = "634279b40c07c6391472c51ad45b81ebc48706a9a1fe72dd3396322acd0c053b"

log = logging.getLogger("vision.models")


def folder() -> Path:
    return Path(os.environ.get("MODEL_DIR", "/models"))


def _is_good(path: Path, sha256: str) -> bool:
    if not path.is_file():
        return False
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == sha256


def _download(url: str, to: Path) -> None:
    with urllib.request.urlopen(url, timeout=60) as reply, open(to, "wb") as out:
        while block := reply.read(1 << 20):
            out.write(block)


def ensure_people() -> Path:
    """The person-detection model, downloading it (11 MB) if it is missing or damaged."""
    path = folder() / PEOPLE_FILE
    if not _is_good(path, PEOPLE_SHA256):
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as temp:
            part = Path(temp) / PEOPLE_FILE
            _download(PEOPLE_URL, part)
            if not _is_good(part, PEOPLE_SHA256):
                raise RuntimeError(f"The downloaded {PEOPLE_FILE} is not the expected file")
            part.replace(path)
    return path


def ensure() -> dict[str, Path]:
    """The face model files by name, downloading them (276 MB) if they are missing or damaged."""
    target = folder()
    paths = {name: target / name for name in FILES}
    if all(_is_good(paths[name], sha) for name, sha in FILES.items()):
        return paths
    target.mkdir(parents=True, exist_ok=True)
    log.info("Downloading the face models. This happens once.")
    with tempfile.TemporaryDirectory(dir=target) as temp:
        archive = Path(temp) / "buffalo_l.zip"
        _download(FACES_URL, archive)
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


def open_model(path: Path):
    """The model, ready to run on the CPU."""
    os.environ["ORT_DISABLE_TELEMETRY"] = "1"      # before the import: it reports usage to Microsoft otherwise
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.log_severity_level = 3     # errors only: it warns for every picture that is not 640 x 640
    return onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ensure()
    ensure_people()

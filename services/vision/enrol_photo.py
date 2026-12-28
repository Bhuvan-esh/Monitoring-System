"""One photo in, one checked face out. The photo is never written to disk or logged.

`problems` says why a photo must not be enrolled. A face that is good enough for the gate still gets an
embedding, so that matching can be tried with pictures like the ones the camera will give."""
import os

os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", str(60_000_000))  # refuse pictures that unpack to a huge size

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from . import gates, models  # noqa: E402
from .embed import Embedder, align  # noqa: E402
from .faces import FaceFinder  # noqa: E402
from .light import light_level  # noqa: E402


def load(settings: dict) -> tuple[FaceFinder, Embedder]:
    import onnxruntime
    paths = models.ensure()

    def session(name):
        return onnxruntime.InferenceSession(str(paths[name]), providers=["CPUExecutionProvider"])
    return FaceFinder(session("det_10g.onnx"), settings["faces"]["min_detection_score"]), Embedder(session("w600k_r50.onnx"))


def read_photo(photo: bytes):
    """The picture, turned the way the phone held it. None if this is not a JPG, PNG or WebP picture."""
    if not photo:
        return None
    try:
        return cv2.imdecode(np.frombuffer(photo, np.uint8), cv2.IMREAD_COLOR)
    except cv2.error:
        return None


def check(photo: bytes, finder: FaceFinder, embedder: Embedder, settings: dict) -> dict:
    result = {"model_version": models.VERSION, "faces": 0, "face_px": None, "sharpness": None, "light": None,
              "problems": [], "embedding": None}
    image = read_photo(photo)
    if image is None:
        return result | {"problems": ["This file is not a picture that can be read. Use JPG or PNG."]}
    faces = finder.find(image)
    if not faces:
        # A face that fills the whole picture is missed until it has some space around it.
        edge = max(image.shape[:2]) // 2
        image = cv2.copyMakeBorder(image, edge, edge, edge, edge, cv2.BORDER_CONSTANT)
        faces = finder.find(image)
        light = light_level(image[edge:-edge, edge:-edge], settings["light"]) if edge else "DARK"
    else:
        light = light_level(image, settings["light"])
    result |= {"faces": len(faces), "light": light}
    if not faces:
        return result | {"problems": ["No face was found."]}
    aligned = align(image, faces[0].landmarks)
    result |= {"face_px": faces[0].size, "sharpness": round(gates.sharpness(aligned), 1)}
    if len(faces) > 1:
        # Someone else's face must not be stored under this person's name.
        return result | {"problems": [f"{len(faces)} faces were found. Use a photo with only this person in it."]}
    result["problems"] = gates.problems(result["face_px"], result["sharpness"], light, settings["faces"],
                                        settings["faces"]["enrol_min_face_px"])
    if not gates.problems(result["face_px"], result["sharpness"], light, settings["faces"]):
        result["embedding"] = [round(float(v), 6) for v in embedder.embed(aligned)]
    return result

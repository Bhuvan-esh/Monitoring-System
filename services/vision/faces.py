"""[5] FACE FIND: SCRFD det_10g (InsightFace buffalo_l). Returns face boxes and five landmarks
(eyes, nose, mouth corners) in the pixels of the image it was given."""
from dataclasses import dataclass

import cv2
import numpy as np

STRIDES = (8, 16, 32)
SIZE = 640       # the model looks at a 640 x 640 picture; smaller squares are faster
OVERLAP = 0.4    # two boxes that share more than this are the same face


@dataclass(frozen=True)
class Face:
    box: np.ndarray        # x1, y1, x2, y2
    landmarks: np.ndarray  # 5 x 2
    score: float

    @property
    def size(self) -> int:
        """The shorter side of the box, in pixels."""
        return int(min(self.box[2] - self.box[0], self.box[3] - self.box[1]))


def decode(outputs: list[np.ndarray], min_score: float, size: int = SIZE) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Turn the model's raw output (scores, boxes, landmarks, each for three strides) into faces."""
    scores, boxes, points = [], [], []
    for i, stride in enumerate(STRIDES):
        cells = size // stride
        centre = np.stack(np.mgrid[:cells, :cells][::-1], axis=-1).reshape(-1, 2) * stride
        centre = np.repeat(centre, 2, axis=0).astype(np.float32)  # two candidates per cell
        s = outputs[i].reshape(-1)
        keep = s >= min_score
        c = centre[keep]
        distance = outputs[i + 3].reshape(-1, 4)[keep] * stride
        scores.append(s[keep])
        boxes.append(np.hstack([c - distance[:, :2], c + distance[:, 2:]]))
        points.append(outputs[i + 6].reshape(-1, 5, 2)[keep] * stride + c[:, None, :])
    return np.concatenate(scores), np.concatenate(boxes), np.concatenate(points)


def without_duplicates(scores: np.ndarray, boxes: np.ndarray) -> list[int]:
    """Indexes of the faces to keep, best score first."""
    size = boxes[:, 2:] - boxes[:, :2] + 1
    area = size[:, 0] * size[:, 1]
    order, keep = np.argsort(-scores, kind="stable"), []
    while order.size:
        best, rest = order[0], order[1:]
        keep.append(int(best))
        corner1 = np.maximum(boxes[best, :2], boxes[rest, :2])
        corner2 = np.minimum(boxes[best, 2:], boxes[rest, 2:])
        shared = np.prod(np.maximum(0, corner2 - corner1 + 1), axis=1)
        order = rest[shared / (area[best] + area[rest] - shared) <= OVERLAP]
    return keep


class FaceFinder:
    def __init__(self, session, min_score: float, size: int = SIZE):
        self.session, self.min_score, self.size = session, min_score, size

    def find(self, image) -> list[Face]:
        """Faces in a BGR image, largest first."""
        height, width = image.shape[:2]
        scale = self.size / max(height, width)
        small = cv2.resize(image, (max(1, int(width * scale)), max(1, int(height * scale))))
        canvas = np.zeros((self.size, self.size, 3), np.uint8)
        canvas[:small.shape[0], :small.shape[1]] = small
        blob = cv2.dnn.blobFromImage(canvas, 1 / 128, (self.size, self.size), (127.5, 127.5, 127.5), swapRB=True)
        scores, boxes, points = decode(self.session.run(None, {self.session.get_inputs()[0].name: blob}), self.min_score, self.size)
        if not scores.size:
            return []
        faces = [Face(boxes[i] / scale, points[i] / scale, float(scores[i])) for i in without_duplicates(scores, boxes)]
        return sorted(faces, key=lambda f: -f.size)

"""[7] SELECT: the best three faces of one passing person. Only these are turned into embeddings."""
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class SeenFace:
    aligned: np.ndarray      # 112 x 112
    face_px: int
    sharpness: float
    light: str
    quality: float
    at: float


def quality(landmarks: np.ndarray, face_px: int, sharpness: float, score: float) -> float:
    """Higher is better: large, sharp and turned to the camera."""
    left, right, nose = landmarks[0], landmarks[1], landmarks[2]
    eyes = max(float(np.linalg.norm(right - left)), 1e-6)
    turned = min(1.0, abs(float((nose - (left + right) / 2) @ (right - left))) / eyes ** 2 * 2)
    return min(face_px / 112, 1.0) * min(sharpness / 150, 1.0) * (1 - 0.8 * turned) * score


def best(faces: list[SeenFace], start: float, end: float, count: int) -> list[SeenFace]:
    return sorted((f for f in faces if start <= f.at <= end), key=lambda f: -f.quality)[:count]

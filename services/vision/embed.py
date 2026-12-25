"""[8] EMBED: ArcFace w600k_r50 on ONNX Runtime CPU, face -> 512 numbers used for comparison only.
Licence: non-commercial, fine for the prototype only."""
import cv2
import numpy as np

# Where ArcFace expects the eyes, nose and mouth corners in its 112 x 112 picture.
POSITIONS = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                      [41.5493, 92.3655], [70.7299, 92.2041]])


def alignment(landmarks: np.ndarray) -> np.ndarray:
    """The 2 x 3 matrix that turns, scales and moves (never stretches or mirrors) the landmarks onto POSITIONS."""
    source = np.asarray(landmarks, float)
    a, b = source - source.mean(0), POSITIONS - POSITIONS.mean(0)
    u, s, vt = np.linalg.svd(b.T @ a)
    sign = np.array([1.0, np.sign(np.linalg.det(u @ vt)) or 1.0])
    rotation = u @ np.diag(sign) @ vt
    scale = (s * sign).sum() / max((a ** 2).sum(), 1e-9)
    move = POSITIONS.mean(0) - scale * rotation @ source.mean(0)
    return np.column_stack([scale * rotation, move])


def align(image, landmarks: np.ndarray):
    return cv2.warpAffine(image, alignment(landmarks), (112, 112), borderValue=0.0)


class Embedder:
    def __init__(self, session):
        self.session = session

    def embed(self, aligned) -> np.ndarray:
        """A 512-number vector of length 1."""
        blob = cv2.dnn.blobFromImage(aligned, 1 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True)
        vector = self.session.run(None, {self.session.get_inputs()[0].name: blob})[0].reshape(-1)
        return vector / np.linalg.norm(vector)

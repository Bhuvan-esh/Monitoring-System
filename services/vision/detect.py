"""[3] PERSON DETECT: Ultralytics YOLO11n on ONNX Runtime CPU, class 'person' only -> boxes with a score."""
import cv2
import numpy as np

SIZE = 640        # the longer side of the picture given to the model
OVERLAP = 0.6     # higher than for faces: two people walking side by side overlap a lot
PERSON = 0


def decode(output: np.ndarray, min_score: float, wanted: int = PERSON) -> tuple[np.ndarray, np.ndarray]:
    """Boxes (x1, y1, x2, y2) and scores of one kind of object from the model's raw output."""
    rows = output[0].T
    scores = rows[:, 4 + wanted]
    keep = scores >= min_score
    centre, half = rows[keep, :2], rows[keep, 2:4] / 2
    return np.hstack([centre - half, centre + half]), scores[keep]


class PersonFinder:
    def __init__(self, session, min_score: float):
        self.session, self.min_score = session, min_score

    def find(self, image, wanted: int = PERSON) -> tuple[np.ndarray, np.ndarray]:
        height, width = image.shape[:2]
        scale = SIZE / max(height, width)
        w, h = round(width * scale), round(height * scale)
        # The model needs sides that are multiples of 32; fill up with grey.
        canvas = np.full((-(-h // 32) * 32, -(-w // 32) * 32, 3), 114, np.uint8)
        canvas[:h, :w] = cv2.resize(image, (w, h), interpolation=cv2.INTER_LINEAR)
        blob = cv2.dnn.blobFromImage(canvas, 1 / 255, swapRB=True)
        boxes, scores = decode(self.session.run(None, {self.session.get_inputs()[0].name: blob})[0], self.min_score, wanted)
        if not len(boxes):
            return np.zeros((0, 4)), np.zeros(0)
        wh = np.hstack([boxes[:, :2], boxes[:, 2:] - boxes[:, :2]])
        keep = np.asarray(cv2.dnn.NMSBoxes(wh.tolist(), scores.tolist(), self.min_score, OVERLAP)).reshape(-1)
        boxes = boxes[keep] / scale
        boxes[:, 0::2] = boxes[:, 0::2].clip(0, width)
        boxes[:, 1::2] = boxes[:, 1::2].clip(0, height)
        return boxes, scores[keep]

"""[4] TRACK: ByteTrack (Zhang et al., 2022) gives each person box a temporary number across frames.
The number is never an identity.

Clear detections are matched first. The weak ones are then used only to continue people who are already being
followed, which carries a track through a moment when someone is half hidden. Unlike the original, movement is
computed in seconds instead of frames, because frames are dropped when the computer is busy.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linear_sum_assignment

STRONG_OVERLAP, WEAK_OVERLAP = 0.2, 0.5
WIDEN = 0.3             # boxes are widened before the first match: at 5 frames per second people move far


def overlap(a: np.ndarray, b: np.ndarray, widen: float = 0.0) -> np.ndarray:
    """How much each box in `a` shares with each box in `b`, from 0 to 1."""
    def grow(boxes):
        by = (boxes[:, 2:3] - boxes[:, :1]) * widen
        return np.hstack([boxes[:, :2] - by, boxes[:, 2:] + by])
    a, b = grow(np.asarray(a, float).reshape(-1, 4)), grow(np.asarray(b, float).reshape(-1, 4))
    corner1 = np.maximum(a[:, None, :2], b[None, :, :2])
    corner2 = np.minimum(a[:, None, 2:], b[None, :, 2:])
    shared = np.prod(np.maximum(0, corner2 - corner1), axis=2)
    area = lambda x: np.prod(x[:, 2:] - x[:, :2], axis=1)  # noqa: E731
    return shared / np.maximum(area(a)[:, None] + area(b)[None] - shared, 1e-9)


class Motion:
    """A Kalman filter for the box centre and size, each with its speed. Uncertainty scales with box height."""

    def __init__(self, box: np.ndarray):
        z = self._measure(box)
        self.x = np.concatenate([z, np.zeros(4)])
        h = z[3]
        self.p = np.diag(np.square([.05 * h] * 4 + [1.0 * h] * 2 + [.3 * h] * 2))

    @staticmethod
    def _measure(box):
        return np.array([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2, box[2] - box[0], box[3] - box[1]], float)

    def predict(self, dt: float) -> None:
        f = np.eye(8)
        f[:4, 4:] = np.eye(4) * dt
        push = np.array([1.5, 1.5, .5, .5]) * max(self.x[3], 1.0)      # how fast speed may change, per second
        g = np.vstack([np.eye(4) * dt ** 2 / 2, np.eye(4) * dt]) * push
        self.x = f @ self.x
        self.p = f @ self.p @ f.T + g @ g.T

    def update(self, box: np.ndarray) -> None:
        z = self._measure(box)
        r = np.eye(4) * (.05 * z[3]) ** 2
        gain = self.p[:, :4] @ np.linalg.inv(self.p[:4, :4] + r)
        self.x = self.x + gain @ (z - self.x[:4])
        self.p = (np.eye(8) - np.hstack([gain, np.zeros((8, 4))])) @ self.p

    @property
    def box(self) -> np.ndarray:
        cx, cy = self.x[:2]
        w, h = np.maximum(self.x[2:4], 1.0)
        return np.array([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2])


@dataclass(eq=False)
class Track:
    id: int
    motion: Motion
    box: np.ndarray               # as last detected
    seen_at: float                # seconds
    hits: int = 1
    data: dict = field(default_factory=dict)


class ByteTracker:
    def __init__(self, lost_after_s: float):
        self.lost_after_s = lost_after_s
        self.tracks: list[Track] = []
        self.ended: list[Track] = []   # tracks that ended in the last update
        self._next_id, self._now = 1, None

    def update(self, boxes: np.ndarray, scores: np.ndarray, clear: float, now: float) -> list[Track]:
        """Match this frame's boxes. Returns the tracks seen in this frame, once seen at least twice."""
        dt = 0.0 if self._now is None else max(0.0, now - self._now)
        self._now = now
        for t in self.tracks:
            t.motion.predict(dt)
        strong, weak = boxes[scores >= clear], boxes[scores < clear]
        left, new = self._match(self.tracks, strong, STRONG_OVERLAP, WIDEN, now)
        # Only people seen in the previous frame, so a weak shadow cannot revive someone who left.
        recent = [t for t in left if t.hits > 1 and now - t.seen_at <= dt + 1e-6]
        self._match(recent, weak, WEAK_OVERLAP, 0.0, now)
        self.ended = [t for t in self.tracks if now - t.seen_at > (self.lost_after_s if t.hits > 1 else dt + 1e-6)]
        self.tracks = [t for t in self.tracks if t not in self.ended]
        for box in new:
            self.tracks.append(Track(self._next_id, Motion(box), box, now))
            self._next_id += 1
        return [t for t in self.tracks if t.seen_at == now and t.hits > 1]

    @staticmethod
    def _match(tracks, boxes, least, widen, now):
        """Pair tracks and boxes by greatest total overlap. Returns the tracks and boxes left over."""
        if not tracks or not len(boxes):
            return list(tracks), list(boxes)
        shared = overlap(np.array([t.motion.box for t in tracks]), boxes, widen)
        used_t, used_b = set(), set()
        for i, j in zip(*linear_sum_assignment(-np.where(shared >= least, shared, 0))):
            if shared[i, j] >= least:
                t = tracks[i]
                t.motion.update(boxes[j])
                t.box, t.seen_at, t.hits = boxes[j], now, t.hits + 1
                used_t.add(i), used_b.add(j)
        return [t for i, t in enumerate(tracks) if i not in used_t], [b for j, b in enumerate(boxes) if j not in used_b]

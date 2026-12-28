"""Gate line (spec 4 step 7, 5.2 and 8 level 1): a crossing counts only when a person's feet were clearly on one
side of the line and then clearly on the other, and passed between its two ends.

The line is stored as fractions of the picture, so it fits the main stream, the sub stream and the dashboard.
"""
from dataclasses import dataclass, field

import numpy as np

BEYOND_END = 0.05    # how far past an end of the line still counts, as a share of its length


@dataclass(frozen=True)
class GateLine:
    x1: float
    y1: float
    x2: float
    y2: float
    inward: int          # 1 or -1: which side of the line is inside
    clear_of_line: float
    clear_frames: int

    @classmethod
    def from_settings(cls, movement: dict) -> "GateLine | None":
        line = movement.get("door_line")
        if not line:
            return None
        return cls(*(float(line[k]) for k in ("x1", "y1", "x2", "y2")), int(line["inward"]),
                   movement["clear_of_line"], movement["clear_frames"])

    def ends(self, width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
        return np.array([self.x1 * width, self.y1 * height]), np.array([self.x2 * width, self.y2 * height])

    def distance(self, point: np.ndarray, width: int, height: int) -> float:
        """Pixels from the line; above 0 is inside."""
        a, b = self.ends(width, height)
        d = b - a
        return float((d[0] * (point[1] - a[1]) - d[1] * (point[0] - a[0])) / np.linalg.norm(d)) * self.inward


@dataclass
class Passage:
    """What one track has done near the line."""
    side: int = 0                        # the side it was last clearly on: 1 inside, -1 outside, 0 not known yet
    streak: int = 0                      # frames in a row clearly on the side of `streak_side`
    streak_side: int = 0
    last: tuple | None = None            # (time, feet, distance) in the previous frame
    touched: tuple | None = field(default=None)   # (time, feet) where the line was last passed


def step(passage: Passage, line: GateLine, box: np.ndarray, now: float, width: int, height: int) -> tuple[str, float] | None:
    """Follow one person for one frame. Returns (direction, moment) when a crossing is complete."""
    feet = np.array([(box[0] + box[2]) / 2, box[3]])
    d = line.distance(feet, width, height)
    if passage.last and (d > 0) != (passage.last[2] > 0):
        then, was_at, was = passage.last
        share = was / (was - d) if was != d else 0.0
        passage.touched = (then + share * (now - then), was_at + share * (feet - was_at))
    passage.last = (now, feet, d)

    side = 0 if abs(d) < line.clear_of_line * (box[3] - box[1]) else (1 if d > 0 else -1)
    passage.streak = passage.streak + 1 if side and side == passage.streak_side else int(bool(side))
    passage.streak_side = side
    if passage.streak < line.clear_frames or side == passage.side:
        return None
    before, passage.side = passage.side, side
    if not before or not passage.touched:
        return None
    moment, where = passage.touched
    a, b = line.ends(width, height)
    along = float((where - a) @ (b - a) / ((b - a) @ (b - a)))
    if not -BEYOND_END <= along <= 1 + BEYOND_END:
        return None                      # walked around the end of the line, not through the gate
    return ("IN" if side > 0 else "OUT"), moment

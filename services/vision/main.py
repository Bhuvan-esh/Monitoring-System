"""The vision pipeline: one frame in, finished crossings out.

light -> people -> tracks -> gate line -> faces near the line -> best three -> embeddings -> crossing message

It names nobody and knows no database: the backend decides who crossed. The command
`python -m services.vision.count_crossings` runs it on a recording, and worker.py on the live camera.
"""
import base64
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone

import cv2
import numpy as np

from . import gates, models
from .embed import align
from .faces import Face
from .light import light_level
from .movement import GateLine, Passage, step
from .select_best import SeenFace, best, quality
from .track import ByteTracker, Track

HEAD = 0.4                 # the top share of a person box where the face is looked for
NEAR_LINE = 3.0            # faces are looked for within this many body heights of the line
SEARCHES_PER_FRAME = 1     # finding a face takes about 70 ms on the laptop, so people near the line take turns


@dataclass
class Crossing:
    direction: str               # IN | OUT
    moment: float                # seconds since 1970, UTC
    track_id: int
    light: str
    snapshot: np.ndarray | None  # cropped to this person, with other faces hidden
    faces: list[tuple[SeenFace, np.ndarray]] = field(default_factory=list)   # best first, with embeddings
    together_with: tuple[int, ...] = ()           # tracks seen in the same frame, so certainly other people
    key: str = field(default_factory=lambda: uuid.uuid4().hex)

    @property
    def at(self) -> datetime:
        return datetime.fromtimestamp(self.moment, timezone.utc)

    def message(self, camera_id: int) -> dict:
        """What is sent to the backend (spec 4 step 9)."""
        return {
            "key": self.key, "camera_id": camera_id, "at": self.at.isoformat(), "direction": self.direction,
            "rule": "door_line", "track_id": self.track_id,
            "together_with": list(self.together_with)[:200], "light": self.light, "model_version": models.VERSION,
            "snapshot": _jpeg(self.snapshot),
            "faces": [{"embedding": [round(float(v), 6) for v in vector], "face_px": f.face_px,
                       "sharpness": round(f.sharpness, 1), "light": f.light, "crop": _jpeg(f.aligned)}
                      for f, vector in self.faces]}


def _jpeg(image) -> str | None:
    if image is None:
        return None
    return base64.b64encode(cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 85])[1]).decode()


def _head(box: np.ndarray) -> np.ndarray:
    return np.array([box[0], box[1], box[2], box[1] + HEAD * (box[3] - box[1])])


def _cut(image, box, margin: float):
    """The part of the picture inside `box`, with a margin, and where that part starts."""
    height, width = image.shape[:2]
    m = margin * (box[2] - box[0])
    x1, y1 = max(0, int(box[0] - m)), max(0, int(box[1] - m))
    x2, y2 = min(width, int(np.ceil(box[2] + m))), min(height, int(np.ceil(box[3] + m)))
    return image[y1:y2, x1:x2], np.array([x1, y1])


def _owner(point: np.ndarray, boxes: dict[int, np.ndarray]) -> int | None:
    """Whose face is at this point: the person whose head place is nearest, measured in their own width."""
    found = [(np.linalg.norm(point - [(b[0] + b[2]) / 2, b[1] + .12 * (b[3] - b[1])]) / max(b[2] - b[0], 1), i)
             for i, b in boxes.items() if b[0] <= point[0] <= b[2] and b[1] - 5 <= point[1] <= _head(b)[3]]
    return min(found)[1] if found else None


def snapshot(image, own: int, boxes: dict[int, np.ndarray], face_finder) -> np.ndarray:
    """The person who crossed. Everyone else's face is made unrecognisable: where a face is found, and also
    where other people's heads must be, in case a face was missed."""
    part, corner = _cut(image, boxes[own], 0.1)
    part = part.copy()
    shift = np.tile(corner, 2)
    mine, hide = None, [_head(b) - shift for i, b in boxes.items() if i != own]
    for face in face_finder.find(part):
        if mine is None and _owner(face.box.reshape(2, 2).mean(0) + corner, boxes) == own:
            mine = face.box
        else:
            hide.append(face.box)
    clear = part.copy()
    for box in hide:
        x1, y1 = np.maximum(0, np.floor(box[:2])).astype(int)
        x2, y2 = np.minimum(part.shape[1::-1], np.ceil(box[2:])).astype(int)
        if x2 > x1 and y2 > y1:
            area = part[y1:y2, x1:x2]
            part[y1:y2, x1:x2] = cv2.resize(cv2.resize(area, (4, 4), interpolation=cv2.INTER_AREA), (x2 - x1, y2 - y1))
    if mine is not None:
        x1, y1, x2, y2 = np.clip(mine, 0, np.tile(part.shape[1::-1], 2)).astype(int)
        part[y1:y2, x1:x2] = clear[y1:y2, x1:x2]
    return part


class Pipeline:
    def __init__(self, settings: dict, line: GateLine | None, person_finder, face_finder, embedder):
        self.settings, self.line = settings, line
        self.people, self.face_finder, self.embedder = person_finder, face_finder, embedder
        self.tracker = ByteTracker(settings["track"]["lost_after_s"])
        self.waiting: list[tuple[Crossing, Track]] = []
        self.visible: list[Track] = []
        self.light = "BRIGHT"
        self.watched = False       # somebody has the live view open: look for everybody's face, also without a gate line
        self.frames, self.spent = 0, defaultdict(float)    # for measuring speed

    def change(self, settings: dict, line: GateLine | None) -> None:
        """Use new settings from the next frame on. People keep their tracks, but a new line starts afresh."""
        moved = line != self.line
        self.settings, self.line = settings, line
        self.tracker.lost_after_s = settings["track"]["lost_after_s"]
        if moved:
            for t in self.tracker.tracks:
                t.data.pop("passage", None)

    def _timed(self, name: str, call, *args):
        start = time.perf_counter()
        try:
            return call(*args)
        finally:
            self.spent[name] += time.perf_counter() - start

    def process(self, image, at: datetime) -> list[Crossing]:
        """Analyse one frame. Returns the crossings that are finished, in crossing-time order."""
        now = at.timestamp()
        height, width = image.shape[:2]
        self.frames += 1
        self.light = light_level(image, self.settings["light"])
        # In the dark people are still followed and counted, but no face is trusted (spec 17.4).
        clear = self.settings["detect"]["person_conf" if self.light == "BRIGHT" else "person_conf_dim"]
        boxes, scores = self._timed("people", self.people.find, image)
        self.visible = self._timed("tracking", self.tracker.update, boxes, scores, clear, now)
        around = {t.id: t.box for t in self.visible}
        for t in self.visible:
            t.data.setdefault("others", set()).update(around.keys() - {t.id})
        if self.line:
            for t in self.visible:
                self._watch_line(t, image, around, now, width, height)
        if self.line or self.watched:
            self._timed("faces", self._look_for_faces, image, around, now, width, height)
        return self.finished(now)

    def _watch_line(self, t: Track, image, around, now, width, height) -> None:
        passage = t.data.setdefault("passage", Passage())
        before = passage.touched
        done = step(passage, self.line, t.box, now, width, height)
        if passage.touched is not before:
            t.data["snapshot"] = self._timed("faces", snapshot, image, t.id, around, self.face_finder)
        if done:
            direction, moment = done
            self.waiting.append((Crossing(direction, moment, t.id, self.light, t.data.pop("snapshot", None)), t))

    def _look_for_faces(self, image, around, now, width, height) -> None:
        if self.light == "DARK":
            for t in self.visible:
                t.data["no_face"] = "dark"
            return
        crossing = {id(t) for _, t in self.waiting}
        near = [t for t in self.visible if id(t) in crossing
                or "passage" in t.data and abs(t.data["passage"].last[2]) < NEAR_LINE * (t.box[3] - t.box[1])]
        # People at the line come first. Everybody else gets a turn only for the live view.
        for t in sorted(near or (self.visible if self.watched else []), key=lambda t: t.data.get("searched", 0))[:SEARCHES_PER_FRAME]:
            t.data["searched"] = now
            part, corner = _cut(image, _head(t.box), 0.15)
            if not part.size:
                continue
            t.data["no_face"] = "not_seen"
            for face in self.face_finder.find(part):
                placed = Face(face.box + np.tile(corner, 2), face.landmarks + corner, face.score)
                if _owner(placed.box.reshape(2, 2).mean(0), around) == t.id:
                    self._keep_face(t, placed, image, now)
                    break

    def _keep_face(self, t: Track, face: Face, image, now: float) -> None:
        aligned = align(image, face.landmarks)
        sharp = gates.sharpness(aligned)
        faults = gates.faults(face.size, sharp, self.light, self.settings["faces"])
        t.data["no_face"], t.data["face_px"] = faults[0] if faults else None, face.size
        if faults:
            return
        limits = self.settings["movement"]
        kept = [f for f in t.data.get("faces", []) if f.at >= now - 2 * (limits["faces_before_s"] + limits["faces_after_s"])]
        kept.append(SeenFace(aligned, face.size, sharp, self.light, quality(face.landmarks, face.size, sharp, face.score), now))
        t.data["faces"] = kept

    def finished(self, now: float, everything: bool = False) -> list[Crossing]:
        """Crossings that have waited long enough for a face after the line. An older one is never overtaken."""
        limits = self.settings["movement"]
        self.waiting.sort(key=lambda w: w[0].moment)
        done = []
        while self.waiting:
            crossing, t = self.waiting[0]
            if not everything and now < crossing.moment + limits["faces_after_s"]:
                break
            self.waiting.pop(0)
            chosen = best(t.data.get("faces", []), crossing.moment - limits["faces_before_s"],
                          crossing.moment + limits["faces_after_s"], limits["faces_kept"])
            crossing.faces = [(f, self._timed("embedding", self.embedder.embed, f.aligned)) for f in chosen]
            crossing.together_with = tuple(sorted(t.data.get("others", ())))
            done.append(crossing)
        return done

"""The live view: the newest analysed picture, the people in it, and names for them (spec 12.2).

Nothing here is counted, sent as a crossing or stored. Pictures are prepared and names are asked for only while
somebody is watching, so that the live view costs nothing the rest of the time.
"""
import asyncio
import logging
import threading
import time
from dataclasses import dataclass

import cv2

from . import models

log = logging.getLogger("vision.live")
WIDEST = 960               # pixels; the live view does not need the full picture
STALE_AFTER = 5.0          # seconds without a new picture
NAME_AGAIN_AFTER = 2.0     # seconds before the same nameless person is looked up again


@dataclass(frozen=True)
class Shown:
    number: int
    image: object
    at: float              # time.monotonic()
    light: str
    boxes: tuple[tuple[int, int, int, int, int], ...]     # track, left, top, width, height
    why: dict              # track -> (why its last face could not be used, face size), see Pipeline


class LiveView:
    def __init__(self, identify):
        """`identify(embedding, model_version)` asks the backend and returns {result, person_id, name, score}."""
        self._identify, self._lock = identify, threading.Lock()
        self.watchers = 0
        self.shown: Shown | None = None
        self._jpeg: tuple[int, bytes] | None = None
        self._faces: dict[int, object] = {}              # track -> its best recent face
        self._names: dict[int, tuple[str, float, int]] = {}      # track -> name, score, person
        self._results: dict[int, str] = {}               # track -> what the backend said about its newest face
        self._asked: dict[int, tuple[float, float]] = {}  # track -> when it was last asked about, and the face's time

    def show(self, image, light: str, tracks) -> None:
        """Called for every analysed frame."""
        boxes = tuple((t.id, *(int(round(v)) for v in (t.box[0], t.box[1], t.box[2] - t.box[0], t.box[3] - t.box[1]))) for t in tracks)
        faces = {t.id: max(t.data["faces"], key=lambda f: f.quality) for t in tracks if t.data.get("faces")}
        with self._lock:
            self.shown = Shown(self.shown.number + 1 if self.shown else 1, image, time.monotonic(), light, boxes,
                               {t.id: (t.data.get("no_face"), t.data.get("face_px")) for t in tracks})
            self._faces = faces

    def fresh(self) -> Shown | None:
        shown = self.shown
        return shown if shown and time.monotonic() - shown.at <= STALE_AFTER else None

    def jpeg(self, shown: Shown) -> bytes:
        with self._lock:
            if self._jpeg and self._jpeg[0] == shown.number:
                return self._jpeg[1]
        height, width = shown.image.shape[:2]
        small = shown.image if width <= WIDEST else cv2.resize(
            shown.image, (WIDEST, round(height * WIDEST / width)), interpolation=cv2.INTER_AREA)
        data = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
        with self._lock:
            self._jpeg = shown.number, data
        return data

    def people(self, shown: Shown) -> dict:
        height, width = shown.image.shape[:2]
        with self._lock:
            names, results = dict(self._names), dict(self._results)
        here = {track for track, *_ in shown.boxes}
        # Two people in one picture cannot be the same person: the weaker match loses the name.
        best: dict[int, int] = {}
        for track, (_, score, person) in names.items():
            if track in here and (person not in best or score > names[best[person]][1]):
                best[person] = track
        kept = set(best.values())
        return {"w": width, "h": height, "light": shown.light, "tracks": [
            {"id": track, "x": x, "y": y, "w": w, "h": h, "name": names[track][0] if track in kept else None,
             "person_id": names[track][2] if track in kept else None,
             "score": round(names[track][1], 3) if track in kept else None, "unrecognised": results.get(track) == "not_registered",
             "why": "uncertain" if results.get(track) == "low_confidence" else None if track in results else shown.why[track][0],
             "face_px": shown.why[track][1]} for track, x, y, w, h in shown.boxes]}

    async def new_pictures(self):
        """Every new picture while somebody watches. Ends when the camera falls silent."""
        self.watchers += 1
        try:
            last = 0
            while shown := self.fresh():
                if shown.number != last:
                    last = shown.number
                    yield shown
                await asyncio.sleep(0.04)
        finally:
            self.watchers -= 1

    # --- names

    def name_one(self, embedder) -> bool:
        """Look up one person who has no name yet. Returns whether there was anybody to look up."""
        now = time.monotonic()
        with self._lock:
            here = self._faces
            for kept in (self._names, self._asked, self._results):
                for track in kept.keys() - {t for t, *_ in (self.shown.boxes if self.shown else ())}:
                    del kept[track]
            waiting = [t for t, face in here.items() if t not in self._names
                       and (t not in self._asked or (now - self._asked[t][0] >= NAME_AGAIN_AFTER and face.at > self._asked[t][1]))]
            if not waiting:
                return False
            track = min(waiting, key=lambda t: self._asked.get(t, (0, 0))[0])
            face = here[track]
            self._asked[track] = now, face.at
        answer = self._identify([float(v) for v in embedder.embed(face.aligned)], models.VERSION)
        with self._lock:
            news = self._results.get(track) != answer["result"]
            self._results[track] = answer["result"]
            if answer["name"]:
                self._names[track] = answer["name"], answer["score"], answer["person_id"]
        if news:       # without the name: enough to see why somebody gets none
            log.info("Live view, person %s: %s, score %s, face %s px", track, answer["result"],
                     None if answer["score"] is None else round(answer["score"], 2), face.face_px)
        return True

    def name_people(self, embedder, stop: threading.Event) -> None:
        """Runs beside the pipeline. A failure here only means that a name is missing from the picture."""
        while not stop.wait(0.3):
            if not self.watchers or not self.fresh():
                continue
            try:
                self.name_one(embedder())
            except Exception as err:
                log.warning("A name for the live view could not be looked up (%s)", type(err).__name__)
                stop.wait(5)

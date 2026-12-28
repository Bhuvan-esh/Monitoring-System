"""Run the pipeline on a recording and list who crossed the gate line, and when. Names nobody, stores nothing.

First, a picture with a grid, to read the line's position from:
    python -m services.vision.count_crossings gate.mp4 --grid
Then, with the line's two ends and any point that is inside the college, as shares of width and height:
    python -m services.vision.count_crossings gate.mp4 --line 0.1,0.6 0.9,0.6 --inside 0.5,0.9
To measure it, write the crossings you count by eye in gate.csv, one "minutes:seconds,IN" or "...,OUT" per line,
and add --counted gate.csv. --review also saves a video with the boxes and the line drawn in.
"""
import argparse
import csv
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
import yaml

from services.capture.capture import recorded
from services.capture.source import CameraError, Source

from . import enrol_photo, models
from .detect import PersonFinder
from .faces import FaceFinder
from .main import Pipeline
from .movement import GateLine

ROOT = Path(__file__).resolve().parent.parent.parent
START = datetime(2000, 1, 1, tzinfo=timezone.utc)
SAME_CROSSING = 2.0     # a counted and a found crossing this close together are the same one


def clock(seconds: float) -> str:
    return f"{int(seconds // 60):02d}:{seconds % 60:04.1f}"


def pair(text: str) -> tuple[float, float]:
    x, y = (float(v) for v in text.split(","))
    if not (0 <= x <= 1 and 0 <= y <= 1):
        raise argparse.ArgumentTypeError("use shares between 0 and 1, such as 0.25,0.6")
    return x, y


def line_between(start, end, inside, movement: dict) -> GateLine:
    side = (end[0] - start[0]) * (inside[1] - start[1]) - (end[1] - start[1]) * (inside[0] - start[0])
    if abs(side) < 1e-6:
        raise CameraError("The --inside point lies on the line. Choose a point away from it.")
    return GateLine(*start, *end, 1 if side > 0 else -1, movement["clear_of_line"], movement["clear_frames"])


def read_counted(path: Path) -> list[tuple[float, str]]:
    rows = []
    for number, row in enumerate(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()), 1):
        if not row or not "".join(row).strip():
            continue
        match = re.fullmatch(r"\s*(\d+):(\d+(?:\.\d+)?)\s*", row[0])
        direction = row[1].strip().upper() if len(row) > 1 else ""
        if not match or direction not in ("IN", "OUT"):
            raise CameraError(f'{path.name}, line {number}: write it like "3:25,IN"')
        rows.append((int(match[1]) * 60 + float(match[2]), direction))
    return sorted(rows)


def compare(counted: list[tuple[float, str]], found: list[tuple[float, str]]) -> dict:
    """Pair counted and found crossings, nearest in time first, preferring the same direction."""
    near = sorted((abs(c[0] - f[0]) + (0 if c[1] == f[1] else SAME_CROSSING), i, j)
                  for i, c in enumerate(counted) for j, f in enumerate(found) if abs(c[0] - f[0]) <= SAME_CROSSING)
    pairs, used_i, used_j = [], set(), set()
    for _, i, j in near:
        if i not in used_i and j not in used_j:
            used_i.add(i), used_j.add(j), pairs.append((counted[i], found[j]))
    return {"counted": len(counted), "found": len(found),
            "missed": [c for i, c in enumerate(counted) if i not in used_i],
            "extra": [f for j, f in enumerate(found) if j not in used_j],
            "wrong_direction": [f for c, f in pairs if c[1] != f[1]],
            "largest_time_error": max((abs(c[0] - f[0]) for c, f in pairs), default=None)}


def report(result: dict) -> None:
    n = result["counted"]
    print(f"\nCounted by eye: {n}. Found: {result['found']}.")
    for name, label, of in (("missed", "Missed", n), ("extra", "Extra", result["found"]),
                            ("wrong_direction", "Wrong direction", result["found"])):
        rows = result[name]
        share = f" ({100 * len(rows) / of:.1f}%)" if of else ""
        print(f"{label}: {len(rows)}{share}" + "".join(f"  {clock(t)} {d}" for t, d in rows[:20]))
    if result["largest_time_error"] is not None:
        print(f"Largest time difference: {result['largest_time_error']:.1f} s")
    if n < 100:
        print(f"At least 100 counted crossings are needed to judge this (spec 18.8), and this has {n}.")


def draw(image, pipeline: Pipeline, count: dict, seconds: float):
    image = image.copy()
    height, width = image.shape[:2]
    a, b = pipeline.line.ends(width, height)
    cv2.line(image, a.astype(int).tolist(), b.astype(int).tolist(), (0, 255, 255), 3)
    middle, d = (a + b) / 2, b - a
    inward = np.array([-d[1], d[0]]) / np.linalg.norm(d) * pipeline.line.inward * height * .08
    cv2.arrowedLine(image, middle.astype(int).tolist(), (middle + inward).astype(int).tolist(), (0, 255, 0), 3)
    for t in pipeline.visible:
        x1, y1, x2, y2 = t.box.astype(int).tolist()
        cv2.rectangle(image, (x1, y1), (x2, y2), (80, 200, 80), 2)
        cv2.putText(image, str(t.id), (x1, max(20, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, .8, (80, 200, 80), 2)
    text = f"{clock(seconds)}  IN {count['IN']}  OUT {count['OUT']}  {pipeline.light}"
    cv2.rectangle(image, (0, 0), (520, 40), (0, 0, 0), -1)
    cv2.putText(image, text, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, .8, (255, 255, 255), 2)
    return image


def save_grid(video: Path) -> Path:
    image = next(recorded(Source(str(video)), 1, START)).image
    height, width = image.shape[:2]
    for i in range(1, 10):
        x, y = width * i // 10, height * i // 10
        cv2.line(image, (x, 0), (x, height), (0, 255, 255), 1)
        cv2.line(image, (0, y), (width, y), (0, 255, 255), 1)
        for text, at in ((f"{i / 10}", (x + 4, 22)), (f"{i / 10}", (4, y - 6))):
            cv2.putText(image, text, at, cv2.FONT_HERSHEY_SIMPLEX, .7, (0, 0, 0), 4)
            cv2.putText(image, text, at, cv2.FONT_HERSHEY_SIMPLEX, .7, (0, 255, 255), 2)
    path = video.with_name(video.stem + "-grid.jpg")
    path.write_bytes(cv2.imencode(".jpg", image)[1].tobytes())
    return path


def main() -> int:
    options = argparse.ArgumentParser(description="Count gate crossings in a recording")
    options.add_argument("video", type=Path)
    options.add_argument("--grid", action="store_true", help="only save a picture with a grid, to place the line")
    options.add_argument("--line", type=pair, nargs=2, metavar="X,Y")
    options.add_argument("--inside", type=pair, metavar="X,Y")
    options.add_argument("--counted", type=Path, help="crossings counted by eye, to compare with")
    options.add_argument("--review", action="store_true", help="save a video with the results drawn in")
    options.add_argument("--fps", type=float, help="frames analysed per second (default: capture.process_fps)")
    args = options.parse_args()
    writer = None
    try:
        if not args.video.is_file():
            raise CameraError(f"There is no video at {args.video}")
        if args.grid:
            print(f"Saved {save_grid(args.video)}")
            return 0
        if not args.line or not args.inside:
            raise CameraError("Give --line and --inside. Run it with --grid first to see where they are.")
        counted = read_counted(args.counted) if args.counted else None
        settings = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
        fps = args.fps or settings["capture"]["process_fps"]
        pipeline = build(settings, line_between(*args.line, args.inside, settings["movement"]))
        found, count, seconds = [], {"IN": 0, "OUT": 0}, 0.0

        def note(crossings):
            for c in crossings:
                t = c.moment - START.timestamp()
                found.append((t, c.direction))
                count[c.direction] += 1
                print(f"{clock(t)}  {c.direction:<3}  person {c.track_id}, {len(c.faces)} usable faces, {c.light}", flush=True)
        begun = time.perf_counter()
        for frame in recorded(Source(str(args.video)), fps, START):
            seconds = (frame.at - START).total_seconds()
            note(pipeline.process(frame.image, frame.at))
            if args.review:
                picture = draw(frame.image, pipeline, count, seconds)
                if writer is None:
                    review = args.video.with_name(args.video.stem + "-review.mp4")
                    writer = cv2.VideoWriter(str(review), cv2.VideoWriter_fourcc(*"mp4v"), fps, picture.shape[1::-1])
                writer.write(picture)
        note(pipeline.finished(0, everything=True))
        spent = sum(pipeline.spent.values())
        print(f"\n{count['IN']} in, {count['OUT']} out, in {clock(seconds)} of video.")
        print(f"Speed: {pipeline.frames / spent:.1f} analysed frames per second (target: at least 5). Milliseconds per frame: "
              + ", ".join(f"{name} {1000 * s / pipeline.frames:.0f}" for name, s in pipeline.spent.items())
              + f". Whole run: {time.perf_counter() - begun:.0f} s.")
        if args.review:
            print(f"Saved {review}")
        if counted is not None:
            report(compare(counted, found))
    except CameraError as err:
        print(f"[failed] {err}", file=sys.stderr)
        return 1
    finally:
        if writer is not None:
            writer.release()
    return 0


def build(settings: dict, line: GateLine | None, faces=None) -> Pipeline:
    """The pipeline with the real models. `faces` are the face models, if they are loaded already."""
    face_finder, embedder = faces or enrol_photo.load(settings)
    people = models.open_model(models.ensure_people())
    # People near the gate are searched one by one, so a small square is enough and much faster.
    near = FaceFinder(face_finder.session, settings["faces"]["min_detection_score"], 320)
    return Pipeline(settings, line, PersonFinder(people, settings["detect"]["person_conf_low"]), near, embedder)


if __name__ == "__main__":
    sys.exit(main())

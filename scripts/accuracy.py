"""Compare crossings counted by hand at the gate with what the system recorded, and show the figures of spec 18.8:

    python scripts/accuracy.py

The folder holds one file for each time somebody stood at the gate and counted, named with the day and the light:
"2027-01-12 daylight.csv" (or night, or sun; more words may follow). Each line is time, IN or OUT, and who it was:

    10:00:00,START
    10:02:15,IN,FAC001
    10:02:40,OUT,-
    11:00:00,END

"-" is somebody who is not registered. Use the clock on the dashboard's Live view. The names are not needed to pair a
line with a crossing, only time and direction are, so a wrong name cannot hide. Nothing is changed or stored.
"""
import argparse
import csv
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.enrol_batch import Refused, sign_in  # noqa: E402

LIGHTS = {"daylight": "Daylight", "night": "Night", "sun": "Direct sunlight"}
ENOUGH, ENOUGH_OTHERS = 100, 300        # counted crossings in each light, and crossings by people who must not be named


@dataclass
class Counted:
    at: datetime
    direction: str
    who: str                # a faculty ID, or "-"


@dataclass
class Session:
    name: str
    day: str
    light: str
    start: datetime
    end: datetime
    counted: list[Counted]


@dataclass
class Figures:
    counted: int = 0
    found: int = 0
    missed: list = field(default_factory=list)
    extra: list = field(default_factory=list)
    wrong_direction: list = field(default_factory=list)
    wrong_name: list = field(default_factory=list)
    others: int = 0         # recorded crossings by people who are not enrolled
    enrolled: int = 0       # recorded crossings by enrolled people with a usable face
    no_name: list = field(default_factory=list)
    no_face: int = 0        # recorded crossings without a usable face
    time_errors: list = field(default_factory=list)
    delays: list = field(default_factory=list)
    frames: list = field(default_factory=list)


def read_session(path: Path) -> Session:
    name = re.match(r"(\d{4}-\d{2}-\d{2})[ _-]+([a-z]+)", path.stem.lower())
    if not name or name[2] not in LIGHTS:
        raise Refused(f'{path.name}: name the file with the day and the light, such as "2027-01-12 daylight.csv" (or night, or sun)')
    marks, rows = {}, []
    for number, row in enumerate(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()), 1):
        cells = [c.strip() for c in row]
        if not any(cells):
            continue
        what = cells[1].upper() if len(cells) > 1 else ""
        try:
            at = datetime.strptime(f"{name[1]} {cells[0]}", "%Y-%m-%d %H:%M:%S")
        except ValueError:
            what = ""
        if what in ("START", "END") and what not in marks:
            marks[what] = at
        elif what in ("IN", "OUT") and len(cells) > 2 and cells[2]:
            rows.append(Counted(at, what, cells[2].upper()))
        else:
            raise Refused(f'{path.name}, line {number}: write it like "10:02:15,IN,FAC001", with "-" for somebody who is not registered')
    if len(marks) < 2 or marks["START"] >= marks["END"]:
        raise Refused(f'{path.name}: the first line must be like "10:00:00,START" and the last like "11:00:00,END"')
    if any(not marks["START"] <= r.at <= marks["END"] for r in rows):
        raise Refused(f"{path.name}: a crossing lies outside START and END")
    return Session(path.stem, name[1], name[2], marks["START"], marks["END"], sorted(rows, key=lambda r: r.at))


def pair(counted: list[Counted], found: list[dict], within: float) -> list[tuple[Counted, dict]]:
    """Nearest in time first. The same direction is preferred, so that two people passing each other are not mixed up."""
    near = sorted((abs((c.at - f["at"]).total_seconds()) + (0 if c.direction == f["direction"] else within), i, j)
                  for i, c in enumerate(counted) for j, f in enumerate(found) if abs((c.at - f["at"]).total_seconds()) <= within)
    pairs, used_i, used_j = [], set(), set()
    for _, i, j in near:
        if i not in used_i and j not in used_j:
            used_i.add(i), used_j.add(j), pairs.append((counted[i], found[j]))
    return pairs


def compare(session: Session, record: dict, enrolled: set[str], within: float, into: Figures) -> None:
    found = [c | {"at": datetime.fromisoformat(c["at"])} for c in record["crossings"]]
    slack = timedelta(seconds=within)
    found = [f for f in found if session.start - slack <= f["at"] <= session.end + slack]
    pairs = pair(session.counted, found, within)
    paired = {id(f) for _, f in pairs}
    # Just outside START and END a crossing may belong to a counted one, but on its own it is no extra one.
    extra = [f for f in found if id(f) not in paired and session.start <= f["at"] <= session.end]
    where = f"{session.name} "
    into.counted += len(session.counted)
    into.found += len(pairs) + len(extra)
    done = {id(c) for c, _ in pairs}
    into.missed += [f"{where}{c.at:%H:%M:%S} {c.direction} {c.who}" for c in session.counted if id(c) not in done]
    into.extra += [f"{where}{f['at']:%H:%M:%S} {f['direction']} {f['faculty_id'] or 'no name'}" for f in extra]
    for c, f in pairs:
        line = f"{where}{c.at:%H:%M:%S} {c.direction} {c.who}"
        named, result = f["faculty_id"], f["identity_result"]
        into.time_errors.append(abs((c.at - f["at"]).total_seconds()))
        if c.direction != f["direction"]:
            into.wrong_direction.append(line)
        if named and named != c.who:
            into.wrong_name.append(f"{line} was named {named}")
        into.no_face += result == "no_usable_face"
        if c.who not in enrolled:
            into.others += 1
        elif result != "no_usable_face":
            into.enrolled += 1
            if not named:
                into.no_name.append(line)
    into.delays += [f["delay_s"] for f in found if f["delay_s"] is not None]
    minutes = ((datetime.fromisoformat(m["at"]), m["frames_ok"] / 60) for m in record["minutes"])
    into.frames += [frames for at, frames in minutes if session.start <= at and at + timedelta(minutes=1) <= session.end]


def verdict(value: float, limit: float, enough: bool) -> str:
    return "not reached" if value > limit else "reached" if enough else "too few to say"


def report(light: str, f: Figures) -> bool:
    """Print one light condition. Returns whether every proposed target was reached with enough crossings."""
    enough, dim = f.counted >= ENOUGH, light != "daylight"
    print(f"\n{LIGHTS[light]}: {f.counted} crossings counted by hand, {f.found} recorded")
    fine = []

    def line(label: str, cases: list, of: int, limit: float, enough_=enough) -> None:
        share = 100 * len(cases) / of if of else 0
        said = verdict(share, limit, enough_ and of > 0)
        fine.append(said == "reached")
        print(f"  {label:<34}{len(cases):>4} of {of:<5}{share:5.1f} %   target {'none' if not limit else f'at most {limit} %':<14}{said}")
        for case in cases[:20]:
            print(f"      {case}")
        if len(cases) > 20:
            print(f"      and {len(cases) - 20} more")
    line("Wrong name", f.wrong_name, f.found - len(f.extra), 0, f.others >= ENOUGH_OTHERS)
    line("Enrolled, face visible, no name", f.no_name, f.enrolled, 20 if dim else 10)
    line("Missed crossing", f.missed, f.counted, 5 if dim else 2)
    line("Extra crossing", f.extra, f.found, 1)
    line("In and out swapped", f.wrong_direction, f.found - len(f.extra), 1)
    print(f"  No usable face: {f.no_face} (not counted as an error; many mean that the camera is badly placed)")
    if f.delays:
        slow = max(f.delays)
        fine.append(slow <= 10)
        print(f"  Gate to database: longest {slow:.1f} s, target at most 10 s   {verdict(slow, 10, True)}. The page shows it at its next refresh.")
    if f.frames:
        speed = sum(f.frames) / len(f.frames)
        # 5 frames are asked for, so 4.95 is 5 with a frame falling into the next minute.
        fine.append(speed >= 4.95 and len(f.frames) >= 60)
        said = "not reached" if speed < 4.95 else "reached" if len(f.frames) >= 60 else "less than one hour"
        print(f"  Speed: {speed:.1f} analysed frames per second over {len(f.frames)} minutes, target at least 5   {said}")
    if f.time_errors:
        print(f"  Largest time difference: {max(f.time_errors):.1f} s (the target of 1 s can only be judged with times read from a video)")
    if not enough:
        print(f"  At least {ENOUGH} counted crossings are needed in this light.")
    if f.others < ENOUGH_OTHERS:
        print(f"  Wrong names need at least {ENOUGH_OTHERS} crossings by people who are not enrolled; here there were {f.others}.")
    return all(fine)


def main() -> int:
    options = argparse.ArgumentParser(description="Measure the gate against crossings counted by hand")
    options.add_argument("folder", type=Path, nargs="?", default=Path.home() / "fpf-private" / "counts", help="default: %(default)s")
    options.add_argument("--within", type=float, default=10, help="seconds between a counted and a recorded crossing (default: 10)")
    options.add_argument("--backend", default="http://127.0.0.1:8000/api")
    args = options.parse_args()
    try:
        files = sorted(args.folder.glob("*.csv"))
        if not files:
            raise Refused(f"There are no .csv files in {args.folder}")
        counts = [read_session(f) for f in files]
        ordered = sorted(counts, key=lambda s: s.start)
        for a, b in zip(ordered, ordered[1:]):
            if b.start < a.end:
                raise Refused(f"{a.name} and {b.name} overlap, so crossings would be counted twice")
        backend = sign_in(args.backend)
        people = backend.call("GET", "/people")
        enrolled = {p["faculty_id"] for p in people if p["templates"]}
        known = {p["faculty_id"] for p in people}
        if unknown := sorted({c.who for s in counts for c in s.counted} - known - {"-"}):
            raise Refused(f"No faculty member has the ID {', '.join(unknown)}. Write - for somebody who is not registered.")
        records = {day: backend.call("GET", f"/camera-record?day={day}") for day in {s.day for s in counts}}
        backend.call("POST", "/auth/logout")
    except Refused as err:
        print(f"[failed] {err}", file=sys.stderr)
        return 1
    result = {}
    for s in counts:
        compare(s, records[s.day], enrolled, args.within, result.setdefault(s.light, Figures()))
    fine = [report(light, result[light]) for light in LIGHTS if light in result]
    if absent := [LIGHTS[light].lower() for light in LIGHTS if light not in result]:
        print(f"\nNot counted yet: {', '.join(absent)}.")
    print("\nThe targets are proposals until the college agrees to them. A reached target does not prove that errors cannot happen.")
    return 0 if all(fine) and len(fine) == len(LIGHTS) else 2


if __name__ == "__main__":
    sys.exit(main())

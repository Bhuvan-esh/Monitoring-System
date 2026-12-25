"""Try photos that were NOT used for enrolment and see who the system says they are:

    python scripts/try_matching.py

The folder holds one sub-folder per person: named by faculty ID (FAC001) for enrolled people, and "Unknown"
for people who are not registered and must stay without a name. Nothing is stored.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.enrol_batch import Refused, read_folder, sign_in  # noqa: E402


def main() -> int:
    options = argparse.ArgumentParser(description="Try face matching on photos kept out of enrolment")
    options.add_argument("folder", type=Path, nargs="?", default=Path.home() / "fpf-private" / "test-photos",
                         help="default: %(default)s")
    options.add_argument("--backend", default="http://127.0.0.1:8000/api")
    args = options.parse_args()
    count = {"right": 0, "no name": 0, "WRONG NAME": 0, "not usable": 0}
    try:
        people = read_folder(args.folder)
        backend = sign_in(args.backend)
        known = {p["faculty_id"]: p for p in backend.call("GET", "/people")}
        for folder, _, photos, _ in people:
            stranger = folder == "UNKNOWN"
            print(f"\n{'Not registered' if stranger else folder}")
            if not stranger and not known.get(folder, {}).get("templates"):
                print("    Not enrolled yet, so these photos were left out")
                continue
            for file in photos:
                found = backend.call("POST", "/enrol/check", files=[file], field="photo")
                who = found["identity"]
                if who["result"] == "no_usable_face":
                    outcome, said = "not usable", " ".join(found["problems"])
                elif who["result"] == "matched":
                    outcome, said = "right" if who["faculty_id"] == folder else "WRONG NAME", f"{who['name']} ({who['faculty_id']})"
                else:
                    outcome = "right" if stranger else "no name"
                    said = "unknown" if who["result"] == "not_registered" else "unsure, left for review"
                count[outcome] += 1
                score = f", similarity {who['score']:.2f}" if who["score"] is not None else ""
                print(f"    {file.name}: {said}{score}  [{outcome}]")
        backend.call("POST", "/auth/logout")
    except Refused as err:
        print(f"[failed] {err}", file=sys.stderr)
        return 1
    print("\n" + ", ".join(f"{n} {what}" for what, n in count.items()))
    return 1 if count["WRONG NAME"] else 0


if __name__ == "__main__":
    sys.exit(main())

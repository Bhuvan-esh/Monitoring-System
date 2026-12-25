"""Enrol a folder of photos through the backend, with the same checks as the dashboard:

    python scripts/enrol_batch.py

The folder holds one sub-folder per person, named "FAC001 - Full Name", with JPG or PNG photos in it.
People who are not registered yet are added. Running it again is safe: photos that are already enrolled
are skipped. The photos go only to the backend on this computer and are not changed or copied.
"""
import argparse
import getpass
import json
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

PICTURES = {".jpg", ".jpeg", ".png", ".webp"}


class Refused(Exception):
    pass


class Backend:
    def __init__(self, address: str):
        self.address, self.cookie = address, ""

    def call(self, method: str, path: str, body=None, files: list[Path] = (), field: str = "photos"):
        headers = {"Cookie": self.cookie}
        data = None
        if files:
            mark = uuid.uuid4().hex
            data = b"".join(
                f'--{mark}\r\nContent-Disposition: form-data; name="{field}"; filename="{i}"\r\n'
                "Content-Type: application/octet-stream\r\n\r\n".encode() + f.read_bytes() + b"\r\n"
                for i, f in enumerate(files)) + f"--{mark}--\r\n".encode()
            headers["Content-Type"] = f"multipart/form-data; boundary={mark}"
        elif body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        request = urllib.request.Request(self.address + path, data=data, method=method, headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=900) as reply:
                if cookie := reply.headers.get("Set-Cookie"):
                    self.cookie = cookie.split(";")[0]
                return json.load(reply) if reply.status != 204 else None
        except urllib.error.HTTPError as err:
            try:
                detail = json.load(err)["detail"]
            except (ValueError, KeyError, TypeError):
                detail = f"error {err.code}"
            raise Refused(detail if isinstance(detail, str) else "; ".join(d["msg"] for d in detail)) from None
        except OSError as err:
            raise Refused(f"The backend at {self.address} does not answer ({type(err).__name__}).") from None


def sign_in(address: str) -> Backend:
    backend = Backend(address)
    username = input("Administrator username: ").strip()
    backend.call("POST", "/auth/login", {"username": username, "password": getpass.getpass("Password (not shown): ")})
    return backend


def read_folder(folder: Path) -> list[tuple[str, str, list[Path], list[Path]]]:
    """(faculty ID, name, photos, other files) for each person."""
    if not folder.is_dir():
        raise Refused(f"There is no folder at {folder}")
    people = []
    for sub in sorted(p for p in folder.iterdir() if p.is_dir() and not p.name.startswith(".")):
        faculty_id, _, name = (part.strip() for part in sub.name.partition(" - "))
        files = sorted(f for f in sub.iterdir() if f.is_file() and not f.name.startswith(".") and f.name.lower() not in ("thumbs.db", "desktop.ini"))
        people.append((faculty_id.upper(), name, [f for f in files if f.suffix.lower() in PICTURES],
                       [f for f in files if f.suffix.lower() not in PICTURES]))
    if not people:
        raise Refused(f'{folder} has no person folders. Make one per person, named "FAC001 - Full Name".')
    ids = [p[0] for p in people]
    if twice := {i for i in ids if ids.count(i) > 1}:
        raise Refused(f"Two folders have the same faculty ID: {', '.join(sorted(twice))}")
    return people


def main() -> int:
    options = argparse.ArgumentParser(description="Enrol a folder of faculty photos")
    options.add_argument("folder", type=Path, nargs="?", default=Path.home() / "fpf-private" / "enrolment-photos",
                         help="default: %(default)s")
    options.add_argument("--backend", default="http://127.0.0.1:8000/api")
    args = options.parse_args()
    try:
        people = read_folder(args.folder)
        for faculty_id, name, photos, others in people:
            print(f"{faculty_id}  {name or '(no name in the folder name)'}  {len(photos)} photos")
            for f in others:
                print(f"    {f.name}: not a JPG or PNG, left out")
        print("\nFace recognition needs each person's written consent.")
        if input(f"Have all {len(people)} people agreed in writing? Type yes to continue: ").strip().lower() != "yes":
            print("Stopped. Nothing was enrolled.")
            return 1
        backend = sign_in(args.backend)
        known = {p["faculty_id"]: p for p in backend.call("GET", "/people")}
    except Refused as err:
        print(f"[failed] {err}", file=sys.stderr)
        return 1

    failed = False
    for faculty_id, name, photos, _ in people:
        print(f"\n{faculty_id}  {name}")
        try:
            person = known.get(faculty_id)
            if person and name and person["name"].casefold() != name.casefold():
                raise Refused(f"{faculty_id} is registered as {person['name']}. Correct the folder name or the record.")
            if not person:
                if not name:
                    raise Refused('Not registered yet, so the folder needs a name: "FAC001 - Full Name"')
                person = backend.call("POST", "/people", {"faculty_id": faculty_id, "name": name, "consent": True})
            elif not person["consent"]:
                person = backend.call("PATCH", f"/people/{person['id']}", {"consent": True})
            for start in range(0, len(photos), 10):
                batch = photos[start:start + 10]
                done = backend.call("POST", f"/people/{person['id']}/faces", files=batch)
                person = done["person"]
                for file, result in zip(batch, done["photos"]):
                    print(f"    {file.name}: {'added' if result['accepted'] else ' '.join(result['problems'])}")
            print(f"    {person['templates']} photos enrolled" + (", 3 or more work best" if person["templates"] < 3 else ""))
        except Refused as err:
            failed = True
            print(f"    [failed] {err}")
    try:
        backend.call("POST", "/auth/logout")
    except Refused:
        pass
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

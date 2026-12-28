"""Face enrolment (spec 11.3). Photos are checked in memory and never stored: only the embedding is kept,
and no address returns it."""
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from .. import db, worker
from ..auth import Admin
from ..config import settings
from ..identify import as_vector, identify, nearest_people, unit
from .people import fetch

router = APIRouter(tags=["face enrolment"])

MAX_PHOTO = 10 * 1024 * 1024
MAX_PHOTOS = 10
SAME_PHOTO = 0.995  # two photos this similar are copies, and a copy teaches the system nothing


def _checked(upload: UploadFile) -> dict:
    photo = upload.file.read(MAX_PHOTO + 1)
    if len(photo) > MAX_PHOTO:
        return {"problems": ["The photo is larger than 10 MB."], "faces": 0, "embedding": None}
    found = worker.check_photo(photo)
    if found["embedding"]:
        found["embedding"] = unit(found["embedding"])
    return found


def _look_alike(conn, found: dict, person_id: int | None) -> dict | None:
    if not found["embedding"]:
        return None
    nearest = nearest_people(conn, found["embedding"], found["model_version"], limit=1, not_person=person_id)
    if nearest and nearest[0]["score"] >= settings()["faces"]["match_threshold"]:
        return {"id": nearest[0]["id"], "name": nearest[0]["name"], "score": round(nearest[0]["score"], 3)}
    return None


def _answer(found: dict, look_alike: dict | None) -> dict:
    """What may leave the backend. Lists the fields one by one, so an embedding cannot slip through."""
    return {"face_found": found["faces"] > 0, "faces": found["faces"], "face_px": found.get("face_px"),
            "sharpness": found.get("sharpness"), "light": found.get("light"), "problems": found["problems"],
            "lookalike": look_alike}


@router.post("/enrol/check")
def check_photo(_: Admin, photo: Annotated[UploadFile, File()], person_id: Annotated[int | None, Form()] = None):
    """Check one photo without storing anything. `lookalike` is the enrolled person it resembles, leaving out
    `person_id`, the person being enrolled. `identity` is the answer the gate would give for this picture,
    which may be good enough for the gate and still have `problems` that prevent enrolling it."""
    found = _checked(photo)
    with db.transaction() as conn:
        who = identify(conn, [found["embedding"]] if found["embedding"] else [], found.get("model_version", ""))
        person = fetch(conn, who.person_id) if who.person_id else None
        return _answer(found, _look_alike(conn, found, person_id)) | {"identity": {
            "result": who.result, "faculty_id": person and person["faculty_id"], "name": person and person["name"],
            "score": who.score and round(who.score, 3)}}


def _may_enrol(person: dict) -> None:
    if not person["active"]:
        raise HTTPException(409, "This faculty member is not active")
    if not person["consent"]:
        raise HTTPException(409, "Record this person's consent before adding photos")


@router.post("/people/{person_id}/faces", status_code=201)
def add_faces(person_id: int, admin: Admin, photos: Annotated[list[UploadFile], File()],
              source: Annotated[Literal["upload", "camera"], Form()] = "upload"):
    """Enrol photos of one person. Each photo is accepted or refused by itself, with the reason."""
    if len(photos) > MAX_PHOTOS:
        raise HTTPException(422, f"Send at most {MAX_PHOTOS} photos at a time")
    with db.transaction() as conn:
        _may_enrol(fetch(conn, person_id))
    checked = [(upload.filename, _checked(upload)) for upload in photos]  # slow, so outside the transaction

    limits, results, added = settings()["faces"], [], 0
    with db.transaction() as conn:
        # One enrolment at a time, so two people enrolled at once are also compared with each other.
        conn.execute("select pg_advisory_xact_lock(hashtext('face_enrolment'))")
        conn.execute("select 1 from person where id = %s for update", (person_id,))
        person = fetch(conn, person_id)
        _may_enrol(person)
        count = person["templates"]
        for name, found in checked:
            look_alike = _look_alike(conn, found, person_id)
            problems = list(found["problems"])
            if look_alike:
                problems.append(f"This face looks like {look_alike['name']}, who is already enrolled.")
            if not problems:
                own = conn.execute(
                    "select max(1 - (embedding <=> %s::vector)) as best from face_template where person_id = %s and model_version = %s",
                    (as_vector(found["embedding"]), person_id, found["model_version"])).fetchone()["best"]
                if own is not None and own >= SAME_PHOTO:
                    problems.append("This photo is already enrolled.")
                elif own is not None and own < limits["same_person_min"]:
                    problems.append("This face does not look like the person's other photos.")
                elif count >= limits["max_templates"]:
                    problems.append(f"This person already has {count} photos, which is the most that is kept.")
            if not problems:
                conn.execute(
                    "insert into face_template (person_id, embedding, source, light, face_px, sharpness, model_version)"
                    " values (%s, %s::vector, %s, %s, %s, %s, %s)",
                    (person_id, as_vector(found["embedding"]), source, found["light"], found["face_px"],
                     found["sharpness"], found["model_version"]))
                count, added = count + 1, added + 1
            results.append({"file": name, "accepted": not problems}
                           | _answer(found | {"problems": problems}, look_alike))
        if added:
            db.audit(conn, admin, "faces_enrolled", "person", person_id, added=added, total=count, source=source)
        return {"person": fetch(conn, person_id), "added": added, "photos": results}


@router.delete("/people/{person_id}/faces")
def delete_faces(person_id: int, admin: Admin):
    """Delete all of this person's face data for good. The audit log keeps only that it happened."""
    with db.transaction() as conn:
        conn.execute("select 1 from person where id = %s for update", (person_id,))
        fetch(conn, person_id)
        deleted = conn.execute("delete from face_template where person_id = %s", (person_id,)).rowcount
        if deleted:
            db.audit(conn, admin, "faces_deleted", "person", person_id, deleted=deleted)
        return {"deleted": deleted, "person": fetch(conn, person_id)}

"""Who is this face? (spec sections 4 step 10, 5.3 and 20.10)

Compares embeddings with the enrolled faculty members' templates. Embeddings go into the database as query
values and never come out through the API. The limits in config/settings.yaml are starting values until they
have been measured with `python -m api.measure_matching`.
"""
import math
from dataclasses import dataclass

from .config import settings

DIMENSIONS = 512


@dataclass(frozen=True)
class Identity:
    result: str               # matched | low_confidence | not_registered | no_usable_face
    person_id: int | None     # set only when matched
    score: float | None       # the best similarity found, kept as evidence


def unit(vector: list[float]) -> list[float]:
    """The same direction with length 1. Refuses anything that is not a usable embedding."""
    if len(vector) != DIMENSIONS or not all(math.isfinite(v) for v in vector):
        raise ValueError("This is not a face embedding")
    length = math.sqrt(sum(v * v for v in vector))
    if length < 1e-6:
        raise ValueError("This is not a face embedding")
    return [v / length for v in vector]


def as_vector(vector: list[float]) -> str:
    return "[" + ",".join(f"{v:.7g}" for v in vector) + "]"


def average(embeddings: list[list[float]]) -> list[float]:
    """Several pictures of one crossing as one. If they show two people, the average is close to neither
    alone, so the lead over the second-best person becomes too small and nobody is named."""
    return unit([sum(values) for values in zip(*map(unit, embeddings))])


def nearest_people(conn, embedding: list[float], model_version: str, limit: int = 2, not_person: int | None = None) -> list[dict]:
    """The most similar enrolled people, by each person's best template. Only active faculty who gave
    consent are compared, and only with templates from the same model version."""
    return conn.execute(
        "select p.id, p.name, max(1 - (t.embedding <=> %(v)s::vector)) as score"
        " from face_template t join person p on p.id = t.person_id"
        " where p.role = 'faculty' and p.active and p.consent_given and t.model_version = %(m)s"
        " and (%(x)s::bigint is null or p.id <> %(x)s)"
        " group by p.id order by score desc, p.id limit %(n)s",
        {"v": as_vector(embedding), "m": model_version, "x": not_person, "n": limit}).fetchall()


def decide(scores: list[float]) -> str:
    """The result for the best and second-best person's scores, best first."""
    limits = settings()["faces"]
    if not scores or scores[0] < limits["possible_match"]:
        return "not_registered"
    second = scores[1] if len(scores) > 1 else -1.0
    if scores[0] >= limits["match_threshold"] and scores[0] - second >= limits["match_margin"]:
        return "matched"
    return "low_confidence"


def identify(conn, embeddings: list[list[float]], model_version: str) -> Identity:
    """Identify one crossing from its best face pictures (up to three)."""
    if not embeddings:
        return Identity("no_usable_face", None, None)
    people = nearest_people(conn, average(embeddings), model_version)
    if not people and conn.execute(
            "select 1 from face_template where model_version <> %s limit 1", (model_version,)).fetchone():
        raise RuntimeError(f"No face was enrolled with model {model_version}. Enrol the photos again.")
    result = decide([p["score"] for p in people])
    return Identity(result, people[0]["id"] if result == "matched" else None, people[0]["score"] if people else None)

"""How well does matching work on the enrolled photos?

    docker compose exec api python -m api.measure_matching

Takes each photo out in turn and identifies it with the ones that are left, once as an enrolled person and
once as if that person were not registered. Prints counts only, never embeddings. Enrolment photos are clearer
than gate pictures, so the results at the gate will be worse than these.
"""
from collections import defaultdict

from . import db
from .config import settings
from .identify import decide

PAIRS = """
with t as (select t.id, t.person_id, t.model_version, t.embedding from face_template t join person p on p.id = t.person_id
           where p.role = 'faculty' and p.active and p.consent_given)
select a.id, a.person_id as person, b.person_id as other, max(1 - (a.embedding <=> b.embedding)) as score
from t a join t b on b.id <> a.id and b.model_version = a.model_version group by a.id, a.person_id, b.person_id
"""


def measure(conn) -> dict:
    photos = defaultdict(dict)
    for row in conn.execute(PAIRS).fetchall():
        photos[row["id"], row["person"]][row["other"]] = row["score"]
    enrolled, stranger = defaultdict(int), defaultdict(int)
    same, different = [], []
    for (_, person), scores in photos.items():
        others = {p: s for p, s in scores.items() if p != person}
        if person in scores:  # needs a second photo of the same person
            same.append(scores[person])
            ranked = sorted(scores, key=lambda p: -scores[p])
            result = decide([scores[p] for p in ranked[:2]])
            enrolled["wrong_name" if result == "matched" and ranked[0] != person else
                     "right_name" if result == "matched" else "no_name"] += 1
        if others:
            different.append(max(others.values()))
            stranger["wrong_name" if decide(sorted(others.values(), reverse=True)[:2]) == "matched" else "no_name"] += 1
    return {"people": len({p for _, p in photos}), "photos": len(photos), "enrolled": dict(enrolled),
            "stranger": dict(stranger), "lowest_same_person": min(same, default=None),
            "highest_different_person": max(different, default=None)}


def main() -> None:
    db.open_pool()
    try:
        with db.transaction() as conn:
            m = measure(conn)
    finally:
        db.close_pool()
    limits = settings()["faces"]
    print(f"{m['people']} people, {m['photos']} photos. Threshold {limits['match_threshold']}, lead {limits['match_margin']}.")
    e, s = m["enrolled"], m["stranger"]
    print(f"Enrolled person:   {e.get('right_name', 0)} right name, {e.get('no_name', 0)} no name, {e.get('wrong_name', 0)} WRONG name")
    print(f"As if a stranger:  {s.get('no_name', 0)} no name, {s.get('wrong_name', 0)} WRONG name")
    if m["lowest_same_person"] is not None:
        print(f"Least similar photos of one person: {m['lowest_same_person']:.2f}")
    if m["highest_different_person"] is not None:
        print(f"Most similar photos of two people:  {m['highest_different_person']:.2f}")
    if sum(s.values()) < 300:
        print(f"Too few photos to prove the wrong-name target: {sum(s.values())} of at least 300 checks.")


if __name__ == "__main__":
    main()

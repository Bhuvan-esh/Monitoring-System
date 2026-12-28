# Camera Attendance Prototype: Architecture

Status: draft for review (2026-12-15). Based on `AttendancePRD.pdf` (the handover PRD) and the
decisions made in the project thread. Items marked **[my call]** were not decided by S and can be
changed.

---

## 1. Intent

Prove, on one real IP camera, that our own software can:

1. Pull the camera's live video into a browser.
2. Find **people** in the picture (not just "something moved"), whether they walk around or sit
   still for hours.
3. Recognise **who** each person is by their face, against a small enrolled gallery.
4. Turn those sightings into a per-session attendance mark, following the PRD's rules.

The camera's own built-in motion alerts are **not** used. Detection is done by our software.

### Goals (prototype)
- One camera, one room, a gallery of a few to a few dozen consenting people.
- Each processing stage is a separate step that can be seen, tested and swapped on its own.
- Works in bright, dim and dark rooms, and tells us which one it was in.
- Every mark can be explained from stored evidence (PRD P5).

### Non-goals (prototype)
- Many cameras, PTZ patrols, ERP, fees, exam-eligibility percentages, door access.
- Production hardening (HA, backups, HTTPS everywhere). Kept in mind, not built yet.

### Anti-goals (would make it a failure even if it "works")
- Marking someone ABSENT because the camera or software was down (PRD P3).
- Counting one glance as attendance (PRD P4).
- Embedding every frame, so the system is too slow to run on an ordinary machine.
- IPs, passwords, thresholds or times written into code (PRD P7).

---

## 2. Approaches considered

| Approach | Trade-off | Decision |
|---|---|---|
| Frame-difference motion spotting | Very light, but cannot tell a person from a door, shadow or light change | Rejected |
| **YOLO person detection + tracking** | Heavier, but answers "is that a person?" directly, and handles people who sit still | **Chosen by S** |
| Motion gate, then YOLO | Saves compute on an idle camera, more logic | Later optimisation if the machine struggles |

---

## 3. The pipeline, stage by stage

The work is **divided into stages**. Each stage does one job, hands a small result to the next,
and the expensive face-embedding step runs only on the few crops worth embedding.

```
 IP camera (RTSP, TCP)
   │  sub stream ──────────────────────────────► live view in browser (with boxes drawn)
   │  main stream
   ▼
 [1] CAPTURE        decode frames at N fps, stamp with server time,
   │                write per-minute camera health (frames ok / faulty)
   ▼
 [2] LIGHT CHECK    measure frame brightness → BRIGHT / DIM / DARK
   │                (picks which thresholds the next stages use)
   ▼
 [3] PERSON DETECT  YOLO finds people (class "person") → boxes
   ▼
 [4] TRACK          ByteTrack gives each person a track id across frames,
   │                so a seated person is one track for hours, a walking person
   │                keeps one id as they move
   ▼
 [5] FACE FIND      look for a face only inside each person box
   ▼
 [6] QUALITY GATES  face size ≥ min px, blur ≥ min sharpness, (anti-spoof later)
   │                thresholds depend on the light level from [2]
   ▼
 [7] SELECT         per track, keep only the BEST face crop per time window
   │                (e.g. one per 60 s). This is what stops us embedding everything.
   ▼
 [8] EMBED          face crop → 512-number vector
   ▼
 [9] MATCH          nearest enrolled person in the vector store; accept only above
   │                threshold, otherwise "unknown" (a valid answer, PRD P1)
   ▼
 [10] SIGHTING      (person or unknown, track id, camera, time, score, light level, crop)
                    saved to Postgres + crop to disk

 ───────── separately, after each session closes ─────────

 [11] MARKING       sightings + schedule + camera health + rule settings
                    → PRESENT / ABSENT / NOT_EVIDENCED / NEEDS_REVIEW
```

Stages 1 to 10 are the **capture side** and know nothing about attendance rules.
Stage 11 is the **marking side** and can be re-run over stored sightings at any time (PRD §4).

### Why "best crop per track per window" matters
A camera at 5 fps sees a seated student ~18,000 times an hour. We do not need 18,000 embeddings.
Tracking tells us those detections are the same person, so we embed one good crop per window.
That gives the marking rules several **independent observations separated in time** (PRD P4)
at a tiny fraction of the cost.

---

## 4. People who move vs people who stay still

The design does **not** assume a fixed seat.

- **Still person:** YOLO keeps detecting them every frame; the tracker keeps the same id. They
  produce one sighting per window for as long as their face is visible at least once in it.
- **Moving person:** the tracker follows them across the room; the id carries through a few
  frames where the face is turned away. If the track is lost and re-found, the new track is
  matched again by face, so the person is still the same person.
- **Face never visible** (back turned all session): they are seen as a person but not identified.
  That goes to NEEDS_REVIEW or NOT_EVIDENCED, never ABSENT.

Attendance is about **how many separate time windows of the session** the person was identified
in, not where they were.

---

## 5. Lighting: bright, dim, dark

Stage 2 measures average brightness (and contrast) of each frame and tags it:

| Level | Rough meaning | What changes |
|---|---|---|
| BRIGHT | Normal daylight / full room lights | Default thresholds |
| DIM | Lights partly off, cloudy, projector on | Lower blur threshold, slightly lower detector confidence, may need larger min face size |
| DARK | Too dark for faces | Person detection may still work; face recognition is not trusted. Minutes in DARK count as **not covered**, so they can never cause ABSENT |

- The brightness cut-offs are settings, calibrated on our own camera (PRD P7).
- The light level is stored on every sighting and every camera-health minute, so we can see
  later how accuracy differs by lighting.
- Enrol each person with photos from the real camera in more than one lighting condition if
  possible (PRD §6).

---

## 6. Storage: Postgres + vectors

### What is stored where

| Data | Store | Why |
|---|---|---|
| People, roles, consent, groups, rooms, cameras, sessions | Postgres tables | Ordinary related records with rules between them |
| Face embeddings (the gallery) | Postgres with **pgvector** | Nearest-neighbour search on 512-number vectors |
| Sightings, camera health, marks, corrections, audit log | Postgres tables | Must join to people, sessions and each other; must be queried and reported |
| Face crops (images) | Files on disk (`data/crops/`), path in Postgres | Images do not belong in a database row |
| In-flight counts during a session | Postgres (Redis later if needed) | Must survive a restart (PRD §8) |

### Why Postgres for the records
- Attendance is relational: a mark belongs to a person and a session; a session belongs to a group,
  a room and a teacher; a correction points at a mark. Postgres enforces these links so the data
  cannot drift into nonsense.
- Transactions: a correction and its audit-log row are written together or not at all (PRD P6).
- Reports (per person, per group, per teacher, CSV export) are plain SQL.
- Mature, free, well understood, easy to back up.

### Why a vector index for the faces
- Recognition is "which of these N enrolled faces is closest to this one?" (1:N, PRD P1). A vector
  index answers that directly with cosine distance.
- Ordinary columns cannot do "closest vector" efficiently; a vector index can, and returns the
  score we need to apply the threshold and to keep as evidence.

### Why pgvector inside Postgres, not a separate vector database **[my call]**
- At prototype scale (tens to a few thousand people) an **exact** search is fast enough, and
  pgvector does exact search with no approximation error (the PRD used exact search too).
- One database means a sighting, the person and their embedding live in the same transaction and
  the same backup. The PRD warns that the gallery and attendance data cannot be rebuilt; one
  backup is simpler than two that must stay in step.
- One less service to run, secure and monitor.
- If the gallery grows large or we need very fast approximate search, the embedding table can move
  to Milvus or Qdrant later; only the MATCH stage talks to it.

---

## 7. Components and tech **[my calls unless noted]**

| Component | Role | Tech |
|---|---|---|
| `services/capture` | RTSP → frames, health heartbeats | Python, OpenCV / FFmpeg, TCP transport |
| `services/vision` | Stages 2 to 10 | Python, **Ultralytics YOLO** (chosen by S) for people, ByteTrack, a face detector + embedder (see licence note), ONNX Runtime |
| `services/marking` | Stage 11, run after each session | Python, rules read from settings |
| `api` | Live view stream, people, enrolment, sessions, sightings, marks | Python FastAPI |
| `web` | Browser UI | HTML + **Tailwind CSS** (chosen by S) |
| `db` | Records + gallery | PostgreSQL 16 + pgvector, via Docker Compose |

### The web UI, step by step (Tailwind)
The UI shows the pipeline as separate steps, so each stage can be checked on its own:

1. **Live** – camera picture with person boxes, track ids, names, current light level.
2. **Camera health** – per-minute OK / fault / dark timeline.
3. **Enrol** – add a person, upload or capture photos, quality + look-alike check.
4. **Sightings** – list of sightings with crop, score, time, light level.
5. **Sessions & marks** – session list, each person's outcome and the evidence behind it.

### Licence note (must check before any real use)
- Ultralytics YOLO is AGPL-3.0: fine for a prototype; a deployed or sold system needs an
  Ultralytics licence or an alternative detector.
- Many face models (e.g. InsightFace `buffalo_l`) are non-commercial only (PRD §7). Pick the face
  embedder with its licence in mind.

---

## 8. Data model (first cut)

See `db/schema.sql`. Tables: `person`, `face_template` (with `embedding vector(512)`), `room`,
`camera`, `grp`, `grp_member`, `session`, `camera_health`, `sighting`, `mark`, `correction`,
`audit_log`, `setting`.

---

## 9. Configuration

Everything environmental lives in `.env` (secrets, camera URL) and `config/settings.yaml`
(thresholds, windows, light cut-offs). Nothing of that kind in code (PRD P7). Camera passwords
never go in the repository or in docs (PRD §12).

---

## 10. Build order for the prototype

1. Live view: camera → browser (sub stream). Proves the network path.
2. Person detection + tracking drawn on the live view. Proves "spot a person moving".
3. Light check shown on the live view and in camera health.
4. Postgres + pgvector up; enrol a few people.
5. Face find → gates → select → embed → match; sightings saved.
6. Marking for one test session; marks page.

Each step is usable and demonstrable on its own.

---

## 11a. Containerisation (decided by S, 2026-12-15)

Docker + Docker Compose for every service, one `docker-compose.yml`:

| Service | Image |
|---|---|
| `db` | `pgvector/pgvector:pg16` (Postgres 16 + pgvector), data in a named volume |
| `api` | our Python image: FastAPI dashboard, live view, camera control (ONVIF) |
| `vision` | our Python image: capture → YOLO → ByteTrack → faces → events/sightings |
| `marking` | our Python image, run after each session |

- Secrets come from `.env` (`env_file`), never baked into images.
- `data/` (crops, snapshots, clips) is a bind mount, so images stay on the host.
- Ports bound to `127.0.0.1` only. Containers reach the camera over the LAN (outbound RTSP/ONVIF).
- CPU-only images for now (no NVIDIA GPU on S's laptop).

## 11. Where it runs

The camera is on S's local network, so the prototype runs on a computer on that network (S's
machine). A GPU helps but is not required at one camera and a few fps.

## 12. Entry / exit events (decided by S, 2026-12-15)

> **Scope change (S, 2026-12-15): the system only records the time each person comes in and goes
> out.** No attendance percentage, no PRESENT/ABSENT marking rules. Stage 11 (MARKING) becomes a
> per-person IN/OUT log per day/session; the PRD marking rules in §3 and the `marking` settings are
> out of scope for now.

Only the moments a person **comes in** or **goes out** are recorded, not continuous footage.
Movement comes from YOLO person boxes + ByteTrack tracks, never from pixel motion.

- **Gate line:** an administrator draws a line on the ground across the gate. Someone whose feet were clearly on
  one side and then clearly on the other has crossed it, IN or OUT. Swaying on the line, turning back or walking
  around its end does not count. This replaced the earlier frame-edge idea (docs/build-specification.md, 5.2).
- **Per event:** time, direction, track id, light level, a picture cropped to the person with other faces hidden,
  and the best three faces of that person as embeddings for the backend.
- Settings are under `track` and `movement` in `config/settings.yaml`. The line itself is stored in the database.

Status: works on recordings with `python -m services.vision.count_crossings` (README). Not yet measured on the real
gate.

**What happens to a crossing** (build specification, sections 4 to 8 and 17):
1. `services/vision/worker.py` writes it to the outbox volume, then sends it to `POST /internal/crossings`, oldest first.
2. `api/sessions.py` stores it once, finds out who it was, applies `api/policy.py` with the schedule and permissions of
   that moment, and works out the session and the alerts. All of it in one transaction.
3. Pictures go to the `images` volume, but never for someone who is not registered.
4. A session is always worked out from the person's events of that day (`rebuild`). A review changes the event, and the
   session follows. A crossing that arrives after a later one changes nothing until it is reviewed.
5. `api/jobs.py` runs every 30 seconds: camera alerts, the end of the day, and deleting old pictures.

Choices the specification left open: an exit during a break that is not a break exit closes the session and asks for a
review; a special working day has the usual breaks of its weekday (`college.special_day_breaks`); cancelling a
permission does not change exits it already covered.

## 13. Left open

- Camera brand/model and its RTSP URL (needed for step 1). **Done:** CP Plus, 1920x1080 @ 15 fps,
  stream only at the RTSP root path.
- Is the door in the camera view? (decides door-line vs frame-edge for entry/exit)
- Snapshot only, or short clip too, per entry/exit event?
- Which dashboard camera controls are needed (ONVIF), and who may use them.
- The marking rules themselves (PRD §9): how many windows make PRESENT, how early/late a sighting
  counts, the coverage needed before ABSENT is allowed.
- ~~Which face embedding model to use~~ **Decided by S (2026-12-15): InsightFace `buffalo_l`**
  (SCRFD `det_10g` for face finding, ArcFace `w600k_r50` for 512-d embeddings, on ONNX Runtime CPU).
  Non-commercial licence: fine for the prototype, must be replaced or licensed before real use.
- Whether teacher attendance is in the prototype.

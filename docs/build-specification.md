# FPF – FACULTY MOVEMENT MONITORING SYSTEM

## Technical Build Specification

| | |
|---|---|
| **Project** | Faculty Movement Monitoring System (FPF) |
| **Version** | 1.2, 2026-12-29: unrecognised faces are kept in their own list (5.4) |
| **Architecture reference** | [Complete system architecture](https://claude.ai/artifact/FcwpmoaK9BW5zEivdSE2Hr) |
| **Deployment target** | One computer on the college local network |
| **Deployment model** | Docker Compose |
| **Primary objective** | Automated faculty gate-crossing detection, identity recognition and movement-event management |

Values marked **Proposed** are suggestions for S to confirm. They are not measured results or agreed targets.

# 1. PROJECT OVERVIEW

## 1.1 Objective

Build a CCTV-based Faculty Movement Monitoring System that identifies registered faculty members crossing the college's main entrance and maintains a structured record of their entry, exit, break movements and authorised exceptions.

The system uses a single IP camera positioned at the main gate.

The camera supplies video to a dedicated vision-processing service. The vision worker detects people, tracks their movement, collects their clearest face pictures and determines whether someone has crossed a configured virtual gate line.

The backend receives crossing observations, identifies enrolled faculty, evaluates working schedules and permissions, classifies the movement and stores the resulting records.

The existing dashboard displays the collected information and allows authorised administrators to review, confirm or correct events.

## 1.2 Core Architectural Principle

**The vision worker reports what it observed. The backend decides what that observation means.**

The vision worker must not classify attendance or determine whether a departure is authorised.

The backend is the authority for:

- Faculty identity resolution.
- Movement-event classification.
- Schedule evaluation.
- Permission validation.
- Session state transitions.
- Alert generation.
- Database persistence.
- Administrative review.

## 1.3 System Scope

The system must support:

1. Faculty registration.
2. Facial enrolment.
3. Facial recognition.
4. Person tracking.
5. Gate-crossing detection.
6. Entry and exit direction detection.
7. Movement-event classification.
8. Faculty movement sessions.
9. Break tracking.
10. Permission management.
11. Alerts and administrative reviews.
12. Live camera monitoring.
13. Historical movement records.
14. Camera health monitoring.
15. Dashboard statistics.
16. User account management.

## 1.4 System Boundary

The system monitors movement through the configured camera's field of view. It does not track people around the campus.

The dashboard must use the wording **"Recorded Inside"** rather than implying that the system knows a faculty member's actual location.

A single gate camera cannot record movements through other gates or entrances.

The system must not control physical gates, locks or access-control mechanisms.

# 2. TECHNOLOGY STACK

| Component | Technology |
|---|---|
| IP camera | CP Plus IP CCTV |
| Video streaming | RTSP |
| Camera discovery | ONVIF |
| Programming language | Python |
| Computer vision | OpenCV |
| Person detection | YOLO, starting with the small YOLO11n model |
| Object tracking | ByteTrack |
| Face model package | InsightFace `buffalo_l` |
| Face detection | SCRFD, included in `buffalo_l` |
| Facial embeddings | ArcFace, included in `buffalo_l` |
| Model inference | ONNX Runtime |
| Backend framework | FastAPI |
| Database | PostgreSQL 16 |
| Vector search | pgvector |
| Frontend server | Nginx |
| Frontend | Existing web dashboard (HTML, JavaScript, Tailwind CSS) |
| Containerisation | Docker |
| Orchestration | Docker Compose |
| Optional live streaming | MediaMTX |

Two choices depend on later checks. The YOLO model size depends on measured speed (20.9), and `buffalo_l` depends on its licence being acceptable to the college (20.8).

## 2.1 Technology Responsibilities

- **OpenCV:** reads camera streams and recorded video, extracts and prepares frames.
- **YOLO:** detects people in incoming frames.
- **ByteTrack:** keeps a temporary tracking ID for each person while they remain in view. A tracking ID must never be treated as a faculty identity.
- **InsightFace `buffalo_l`:** provides SCRFD, which finds faces, and ArcFace, which turns a face into an embedding. The same model version must be used for enrolment and recognition.
- **ONNX Runtime:** runs the `buffalo_l` models on the CPU. YOLO may also run on it after being exported to ONNX, if that measures faster.
- **FastAPI:** backend API, identity resolution, classification, sessions, permissions, alerts and storage.
- **PostgreSQL 16 with pgvector:** stores application records and searchable facial embeddings.
- **Nginx:** serves the existing dashboard and forwards API requests to FastAPI.
- **MediaMTX:** optional, for smoother live video.

# 3. HIGH-LEVEL SYSTEM ARCHITECTURE

The system consists of four primary services on one computer within the college network. An optional fifth service may be added for live video streaming.

## 3.1 Core Services

### Service 1: Web – Frontend

Technology: Nginx and the existing dashboard.

- Serve the existing frontend and forward `/api` requests to FastAPI.
- Display live camera information, faculty records, movement events, sessions, alerts, permissions and statistics.

The existing nine dashboard pages and their styling must be preserved. Do not replace the frontend with a new dashboard without a demonstrated technical requirement.

### Service 2: API – Backend

Technology: FastAPI.

- Authentication, authorisation and user accounts.
- Faculty management and facial identity matching.
- Movement-event classification, schedule evaluation and permission validation.
- Session management, alert generation and administrative review.
- Database transactions, end-of-day processing and data clean-up.

The backend is the only service that decides the meaning of a detected crossing.

### Service 3: DB – Database

Technology: PostgreSQL 16 with pgvector.

- Store faculty records, facial templates, events, sessions, permissions, alerts, cameras, users and settings.
- Support vector similarity searches.

The database must use a persistent Docker volume.

### Service 4: Vision – Vision Worker

Technology: Python, OpenCV, YOLO, ByteTrack, InsightFace and ONNX Runtime.

- Capture video and process frames.
- Detect and track people.
- Detect faces, select the best observations and generate embeddings.
- Identify gate-line crossings and their direction.
- Submit crossing observations to the backend.
- Report camera and processing health.

The vision worker must not connect to PostgreSQL.

### Service 5: Media – Optional

Technology: MediaMTX. It provides smoother live video for the dashboard and must not become a dependency of the movement-detection pipeline.

# 4. END-TO-END MOVEMENT PROCESSING

## Step 1: Video Capture

The vision worker connects to the source named in `CAMERA_SOURCE`. During development this is a recorded video file. The same pipeline must work with recorded footage and the live RTSP stream.

## Step 2: Frame Processing

The worker analyses approximately five frames per second as the initial target. This is a target to measure, not a guaranteed figure.

Old live frames must be dropped when the computer cannot keep up, so that movement timestamps stay correct.

## Step 3: Person Detection

YOLO detects people in the frame. The detected regions are passed to ByteTrack.

## Step 4: Person Tracking

ByteTrack connects the same person's observations across frames with a temporary tracking ID.

## Step 5: Face Detection

SCRFD detects faces. The worker collects suitable face observations around the time of the crossing.

## Step 6: Face Quality Evaluation

Only suitable face observations are used for recognition. The best three are kept per person passing through the gate. This replaces the existing classroom rule of one observation per 60 seconds.

## Step 7: Gate-Crossing Detection

A crossing is confirmed when the person's feet move clearly from one side of the configured gate line to the other. Standing on the line or swaying across it must not generate crossings.

The timestamp is the actual crossing moment, not the time the backend receives the message.

Face observations just before and just after the crossing are both considered, because a person may not face the camera at that moment.

## Step 8: Direction Determination

The worker reports the direction, in or out. The backend determines the event type. The two are stored separately.

## Step 9: Crossing Submission

The worker sends the backend:

- Crossing direction and timestamp.
- Up to three facial embeddings, with quality details and face crops.
- A snapshot cropped to the person who crossed, with any other visible face blurred.
- A unique crossing key (idempotency key).
- Camera and tracking details needed for correlation, including the model version.

## Step 10: Identity Resolution

The backend compares the received embeddings with enrolled faculty templates using pgvector. An identity is accepted only when:

1. The similarity score passes the configured threshold.
2. The best match is sufficiently ahead of the second-best person.

The initial threshold of 0.42 is only a starting value and must be calibrated using consented sample faces.

If the match is uncertain, the crossing remains unidentified. If two people in view match the same faculty member, only the stronger match keeps that identity.

The result is one of four values, which decide what happens to the images (5.4):

| Result | Meaning |
|---|---|
| `matched` | The face passed both checks |
| `low_confidence` | There is a possible match, but it failed one of the checks |
| `not_registered` | The face was clear and is not close to any enrolled person |
| `no_usable_face` | No face was clear enough to compare |

## Step 11: Policy Evaluation

The backend evaluates identity, direction, working schedule, breaks, approved permissions and the current session. It uses the schedule and permissions that apply at the **crossing time**, not the arrival time of the message.

## Step 12: Event Classification

The backend determines the event type using the rules in section 6. It then updates the session, creates any alert and saves the result. These operations must succeed together or fail together.

## Step 13: Dashboard Update

The dashboard displays the record. Authorised users can confirm, correct or reject it.

# 5. VISION WORKER BUILD SPECIFICATION

## 5.1 Responsibilities

Each stage must be independently testable:

1. Video capture.
2. Frame preprocessing and light check.
3. Person detection.
4. Person tracking.
5. Face detection.
6. Face-quality assessment.
7. Facial embedding generation.
8. Gate-line crossing detection.
9. Direction determination.
10. Crossing message creation.
11. Backend communication, through the outbox (17.2).
12. Health reporting.

## 5.2 Gate-Line Logic

The gate line must be configurable through the dashboard. The worker cannot read the database, so it gets the current line and other runtime settings from the backend with `GET /internal/config`. It asks at startup, and again when a heartbeat reply says the settings have changed.

The implementation must handle:

- Entry and exit.
- People standing near the line.
- People moving back and forth without completing a crossing.
- Several people crossing at the same time.
- Faces visible only before or after the crossing.
- Temporary face-detection failures.

The system must not create events merely because a person appears near the edge of the frame.

## 5.3 Face Matching Rules

- Matching happens in the backend. The worker does not access the faculty database.
- The worker creates embeddings for both enrolment and recognition, with the same model version.
- The best three face observations are kept per passing person.
- Uncertain observations remain unidentified.

`match.py` may request a name from the backend to display on the live video. That operation must never create a movement event.

## 5.4 Unidentified Crossings and Images

An unidentified crossing may be kept as a record, but it must never be given a made-up faculty identity. A snapshot can show a face just as a face crop can, so both follow the same rules.

| Result | Crossing record | Snapshot | Face crops | Embeddings from the crossing |
|---|---|---|---|---|
| `matched` | Kept | Kept until its retention limit | Best one kept until its retention limit | Discarded after matching |
| `low_confidence` | Kept for review | Kept only until reviewed | Kept only until reviewed | Discarded after matching |
| `no_usable_face` | Kept for review | Kept only until reviewed | None | None |
| `not_registered` | Kept in the list of unrecognised faces | **Never stored** | Best one kept until its retention limit | **Discarded** |

- Decided on 29 December 2026: every clear face at the gate is recorded. Only recognised faculty members count in check-ins, check-outs and presence. All other faces go to a separate list of unrecognised faces. Before this, only their number was kept.
- The backend must decide the result before writing any image to the image folder. Of a person who is not registered, only the face crop is saved there, not the snapshot.
- If a review confirms the person is an enrolled faculty member, the images follow the `matched` row. If it says that a visible face is nobody registered, the snapshot is deleted and the face crop moves to the list of unrecognised faces. Images of a rejected crossing, and of one without a usable face, are deleted at once.
- Face crops of unrecognised people are deleted after their own limit. **Proposed:** 7 days (`unrecognised_images_days`).
- Images that nobody reviews are deleted after a limit set by the college. **Proposed:** 7 days.
- Only approvers and administrators may open images of an unidentified crossing.
- Unsent crossings wait in the worker's outbox with their images and embeddings. That storage must be on an encrypted disk, and each entry must be deleted once the backend confirms it.

# 6. MOVEMENT EVENT CLASSIFICATION

Classification must be implemented in a dedicated `policy.py` module, without camera or database dependencies, so that every rule can be tested independently.

## 6.1 Event Types

| Event type | Meaning |
|---|---|
| CHECK_IN | Enters through the monitored gate, other than returning from a break |
| CHECK_OUT | Leaves outside working hours, or on a non-working day |
| BREAK_EXIT | Leaves during a configured break |
| BREAK_RETURN | Returns after a BREAK_EXIT |
| RESTRICTED_EXIT | Leaves **during working hours**, outside every break, with no approved permission |
| AUTHORISED_EXIT | Leaves with an approved permission covering that time |

Going home after working hours is a CHECK_OUT, never a RESTRICTED_EXIT.

Direction and event type must remain separate fields.

## 6.2 Rule Order

The rules are checked in this order, and the first one that applies decides the type. They apply only to an identified faculty member. An unidentified crossing has no event type.

**For an exit:**

1. No schedule has been entered: leave the event type unset and raise no alert.
2. An approved permission covers the crossing time: AUTHORISED_EXIT.
3. The time is inside a configured break: BREAK_EXIT.
4. The time is inside working hours: RESTRICTED_EXIT, with an alert for review.
5. Otherwise: CHECK_OUT.

**For an entry:**

1. The person is out on a break: BREAK_RETURN. If the break has ended, also send it for review.
2. The person already has an open session: CHECK_IN, sent for review. The open session is not changed.
3. Otherwise: CHECK_IN, which opens a session. If the last exit was restricted or authorised, link to it.

An exit without an open session is still classified by the exit rules, and is also sent for review.

**Time limits:** working hours, breaks and permissions include their start time and exclude their end time. With a break from 1:00 PM to 2:00 PM, an exit at 2:00 PM exactly is no longer a break exit. A return at 2:00 PM exactly is still on time.

## 6.3 Classification Examples

These examples are the required tests for `policy.py`. They use a **test schedule only**: working hours 9:00 AM to 5:00 PM and a break from 1:00 PM to 2:00 PM. The college must supply its real schedule.

Examples 1 to 6 are the six timed examples from section 6.1 of the Project Master Specification. Each example is tested on its own, from the situation shown.

| # | Time | Crossing | Situation before | Expected type | Session after | Review |
|---|---|---|---|---|---|---|
| 1 | 8:45 AM | In | No session | CHECK_IN | Open | No |
| 2 | 11:30 AM | Out | Open, no approval | RESTRICTED_EXIT | Closed | Alert |
| 3 | 1:15 PM | Out | Open, during the break | BREAK_EXIT | On break | No |
| 4 | 1:40 PM | In | On break | BREAK_RETURN | Open | No |
| 5 | 2:20 PM | Out | Open, no approval | RESTRICTED_EXIT | Closed | Alert |
| 6 | 3:00 PM | Out | Open, approved permission | AUTHORISED_EXIT | Closed | No |

These further examples cover the remaining rules:

| # | Time | Crossing | Situation before | Expected type | Session after | Review |
|---|---|---|---|---|---|---|
| 7 | 5:10 PM | Out | Open, after working hours | CHECK_OUT | Closed | No |
| 8 | 11:00 AM | Out | Open, on a holiday | CHECK_OUT | Closed | No |
| 9 | 1:15 PM | Out | Open, approved permission during the break | AUTHORISED_EXIT | Closed | No |
| 10 | 3:00 PM | Out | Open, permission still pending | RESTRICTED_EXIT | Closed | Alert |
| 11 | 11:50 AM | In | No session, last exit was restricted | CHECK_IN, linked to that exit | Open | No |
| 12 | 2:20 PM | In | On break, break has ended | BREAK_RETURN | Open | Yes |
| 13 | 10:30 AM | In | Already open | CHECK_IN | Open, unchanged | Yes |
| 14 | 11:30 AM | Out | No session | RESTRICTED_EXIT | None | Alert and review |
| 15 | 1:50 PM | Out | Already on break | BREAK_EXIT | On break, unchanged | Yes |
| 16 | 11:30 AM | Out | Open, no schedule entered | Not set | Closed | No |
| 17 | 2:00 PM | Out | Open, exactly when the break ends | RESTRICTED_EXIT | Closed | Alert |
| 18 | 5:00 PM | Out | Open, exactly when work ends | CHECK_OUT | Closed | No |

## 6.4 Permission Evaluation

The permission system must support:

- Approved leave.
- Official duty.
- Other approved permission, for any other reason.
- Emergency permission.

An emergency permission may apply to everyone. All others must name one faculty member. Only an **approved** permission counts.

If an approval arrives after a crossing was classified as `RESTRICTED_EXIT`, the backend must:

1. Change the event type to `AUTHORISED_EXIT`.
2. Close the related alert.
3. Record the change in the audit log.
4. Preserve the original camera observation, which must never be edited.

## 6.5 Schedule Evaluation

Working hours, breaks and special days must be configurable and stored in college-local time. They must not be hardcoded. More than one break per day must be possible.

A late arrival is a normal `CHECK_IN`, because no separate late-arrival type is defined.

# 7. MOVEMENT SESSION MANAGEMENT

A movement session represents a faculty member's recorded presence between an entry and an exit. Each faculty member can have only one active session (Open or On Break), and the database must enforce this.

## 7.1 Session States

| State | Trigger | Ending condition |
|---|---|---|
| Open | CHECK_IN or BREAK_RETURN | Any exit, or the end of the day |
| On Break | BREAK_EXIT | BREAK_RETURN, or the end of the day |
| Closed | CHECK_OUT, RESTRICTED_EXIT, AUTHORISED_EXIT, or an exit stored without a type | Final |
| Needs Review | Still Open or On Break at the end of the day | Administrator review |

## 7.2 Session Rules

1. A `CHECK_IN` opens a session.
2. A `BREAK_EXIT` moves the session to On Break.
3. A `BREAK_RETURN` moves the same session back to Open.
4. Any other exit closes the session.
5. A return after a restricted or authorised exit is a `CHECK_IN` that opens a new session and links to that exit.
6. A session still active at the end of the day is marked Needs Review. This check runs only after all waiting crossings for that day have been processed (17.2).
7. The system must never invent an exit time for an unfinished session.

## 7.3 Crossings Sent for Review

| Situation | What happens to the session |
|---|---|
| Exit with no open session | No session is created |
| Entry while a session is already open | The open session stays as it is |
| Return after the break has ended | It returns to Open, because the original exit was allowed |
| Crossing with no usable face, or an uncertain match | Nothing changes, because nobody is identified |
| Camera outage during an active session | The session stays active and gets an alert, because an exit may have been missed |

# 8. DUPLICATE EVENT PREVENTION

**Level 1, vision worker:** a crossing counts only when the person has fully crossed the line.

**Level 2, backend:** a repeated crossing by the same identified person in the same direction within a short, configurable period is ignored. The period is measured between **crossing times**, not arrival times, so delayed messages are treated correctly.

**Level 3, database:** every crossing carries a unique key and can be stored only once. Retries must not create duplicate records.

# 9. DATABASE BUILD SPECIFICATION

## 9.1 Database Technology

PostgreSQL 16 with pgvector. The existing schema must be preserved and extended through migrations, not replaced.

## 9.2 Existing Tables

All 14 existing tables are kept.

| Existing table | Use |
|---|---|
| person | Faculty records |
| face_template | Enrolled facial embeddings |
| room | Gate location, as a room named `Main gate` |
| camera | Camera details, without credentials |
| camera_health | Camera health for each minute |
| sighting | Recognition observations |
| movement_event | Gate crossings and their event type |
| audit_log | Administrative actions |
| setting | Runtime settings |
| grp, grp_member, session, mark, correction | Lecture tables, kept but not used by this workflow |

## 9.3 Database Additions

Seven tables are added: `admin_user`, `working_hours`, `break_schedule`, `schedule_override`, `movement_permission`, `movement_session` and `alert`. Supporting columns are added to `person`, `face_template`, `camera`, `movement_event` and `audit_log`.

These are already drafted in `schema-additions-v3.sql`. The draft was applied to the repository's `db/schema.sql` (commit ff768f4) on a scratch PostgreSQL 16 database, and all nine invalid changes tried were rejected. Phase 1 turns it into a migration and repeats those checks as automated tests.

## 9.4 Database Invariants

The database must enforce these rules:

1. Every faculty member must have a unique faculty ID.
2. A crossing can be stored only once.
3. The camera's original event record cannot be edited.
4. An event without an associated person cannot have an event type.
5. Only an emergency permission can apply to everyone.
6. A faculty member cannot have more than one active session.

## 9.5 Timestamp Handling

- Store timestamps in UTC and display them in the college's local timezone.
- Enter working hours and breaks in local time.
- Preserve the crossing timestamp supplied by the vision worker.

# 10. BACKEND BUILD SPECIFICATION

## 10.1 Backend Responsibilities

The FastAPI backend must implement:

- Authentication, role-based authorisation and user accounts.
- Faculty records, enrolment and identity matching.
- Crossing processing, classification and sessions.
- Schedules, permissions, alerts and administrative review.
- Camera health, live-view coordination and statistics.
- End-of-day processing and data-retention clean-up.

## 10.2 Recommended Code Structure

```text
api/
├── main.py
├── routes/
├── policy.py
├── sessions.py
├── identify.py
├── auth.py
├── jobs.py
├── create_admin.py
└── Dockerfile

db/
├── schema.sql
└── migrations/

services/
├── capture/
└── vision/
    ├── outbox.py
    ├── server.py
    └── Dockerfile

web/
├── existing pages
├── alerts.js
├── permissions.js
└── login

config/
├── settings.yaml
├── mediamtx.yml
└── nginx.conf

tests/
├── policy/
├── api/
├── vision/
└── end_to_end/
```

Keep existing folders and add new files beside the related existing ones.

## 10.3 Transactional Processing

One crossing is processed as one transaction:

1. Resolve identity.
2. Evaluate schedule and permission.
3. Determine the event type.
4. Update the session.
5. Create an alert if necessary.
6. Store the event.

If any step fails, nothing from that crossing may be left behind, including images.

# 11. API SPECIFICATION

All application APIs are under `/api`. Existing dashboard paths and fields must stay compatible wherever possible, with new fields added beside the old ones.

## 11.1 Authentication

| Method | Endpoint | Minimum role |
|---|---|---|
| POST | /auth/login | None |
| POST | /auth/logout | Signed in |
| GET | /auth/me | Signed in |
| POST | /auth/password | Signed in; changes their own password |

## 11.2 User Accounts

| Method | Endpoint | Minimum role |
|---|---|---|
| GET | /users | Admin |
| POST | /users | Admin |
| PATCH | /users/{id} | Admin; changes role, or activates or deactivates |
| POST | /users/{id}/password | Admin; sets a new password |

- **First administrator:** created once, on the server computer, by running `create_admin.py` inside the backend container. It asks for a username and password.
- There must be no default account or default password.
- Accounts are deactivated, not deleted, so the audit log stays complete. A deactivated user is signed out at once.
- The last active administrator cannot be deactivated or given a lower role.

## 11.3 Faculty

| Method | Endpoint | Minimum role |
|---|---|---|
| GET | /people | Viewer |
| GET | /people/{id} | Viewer |
| GET | /people/{id}/timeline | Viewer |
| POST | /people | Admin |
| PATCH | /people/{id} | Admin |
| POST | /people/{id}/faces | Admin |
| DELETE | /people/{id}/faces | Admin |
| POST | /enrol/check | Admin |

## 11.4 Movement and Review

| Method | Endpoint | Minimum role |
|---|---|---|
| GET | /events | Viewer; can be filtered by date and person |
| GET | /events/{id} | Viewer |
| GET | /events/{id}/snapshot, /events/{id}/face | Viewer; approver if unidentified |
| POST | /events/{id}/review | Approver; confirms, corrects or rejects |
| GET | /movement-sessions | Viewer |
| GET | /sightings | Viewer |
| GET | /unrecognised | Viewer; pictures for approvers only |
| GET | /camera-record | Approver; what the system decided by itself on one day, for measuring accuracy (18.8) |

The existing `/sessions` endpoint refers to lecture sessions, so faculty sessions use a separate one.

## 11.5 Permissions and Alerts

| Method | Endpoint | Minimum role |
|---|---|---|
| GET | /permissions | Approver |
| POST | /permissions | Approver |
| POST | /permissions/{id}/decision | Approver |
| GET | /alerts | Approver |
| POST | /alerts/{id}/resolve | Approver |

## 11.6 Schedule

| Method | Endpoint | Minimum role |
|---|---|---|
| GET | /schedule | Viewer |
| PUT | /schedule | Admin |

The schedule endpoint must support working hours, breaks and special days.

## 11.7 Camera

| Method | Endpoint | Minimum role |
|---|---|---|
| GET | /cameras | Viewer |
| GET | /camera/health | Viewer |
| GET | /live/{id}.mjpg | Viewer |
| WS | /live/{id}/tracks | Viewer |
| POST | /cameras/{id}/test | Admin |
| POST | /camera/snapshot | Admin |
| PUT | /settings/movement | Admin |

## 11.8 Dashboard Statistics and Settings

| Method | Endpoint | Minimum role |
|---|---|---|
| GET | /stats/today | Viewer |
| GET | /stats/yesterday | Viewer |
| GET | /settings | Viewer |

## 11.9 Internal Worker Communication

The vision worker and backend communicate over a private network using a shared secret. Nginx must not forward these addresses.

| Direction | Method and endpoint | Purpose |
|---|---|---|
| Worker → Backend | POST /internal/crossings | Submit a crossing, its faces and snapshot |
| Worker → Backend | POST /internal/identify | Get a name for the live picture only |
| Worker → Backend | POST /internal/heartbeat | Report stream state, frame counts, light level and the number of unsent crossings |
| Worker → Backend | GET /internal/config | Get the gate line and other runtime settings |
| Backend → Worker | POST /embed | Check an enrolment image and create its embedding |
| Backend → Worker | POST /camera/test | Test camera connectivity |
| Backend → Worker | POST /camera/snapshot | Capture a still image |
| Backend → Worker | GET /live.mjpg | Access the live picture |
| Backend → Worker | WS /tracks | Receive live tracking information |

- `/internal/identify` must never create a movement event.
- Embeddings and camera passwords must never be returned through application endpoints.

# 12. FRONTEND AND DASHBOARD INTEGRATION

## 12.1 Existing Frontend

All nine existing pages and their styling must be preserved. Every page must use the central API file, `web/js/api.js`. Backend addresses must not be written into individual pages.

## 12.2 Dashboard Page Requirements

| Page | Must show or support |
|---|---|
| Overview | Registered faculty, recorded inside, recorded outside, entries, exits, open alerts |
| Live View | Actual camera picture, detection boxes, recognised names, live tracking, gate-line drawing |
| Attendance Log | Six event types, date and faculty selection, review status, movement history |
| Sessions | Faculty movement sessions and break periods, in place of lecture sessions |
| Directory and Enrolment | Faculty ID, department, designation, activation and deactivation, facial enrolment, facial data deletion |
| Recognition | Recognised faculty, match scores, unidentified crossings |
| Cameras | Connection status and camera test results |
| Camera Health | Stream history, light level and frame rate |
| Settings | Working hours, breaks, special days, movement settings, **user accounts** (administrators only) |
| Alerts and Reviews (new) | Restricted exits, contradictory movements, camera faults, unidentified crossings, administrative review |
| Permissions (new) | Requests, approval, rejection, history |
| Login (new) | Sign in |

- Drawing the gate line must change the line the vision worker actually uses.
- People who are not registered have their own page, Unrecognised faces, with face, time and direction. They do not appear among the faculty events and do not need a review.
- Tailwind, fonts and the HLS player are currently loaded from the internet. They must be stored locally so that the dashboard works on the college network without internet access.

# 13. AUTHENTICATION AND ROLE-BASED ACCESS

| Role | Permissions |
|---|---|
| Viewer | View records, dashboard and movement information |
| Approver | Everything a viewer can do, plus permissions, alerts and movement reviews |
| Administrator | Everything an approver can do, plus faculty, facial data, schedules, settings and user accounts |

- Passwords must be stored as hashes.
- Authentication must use protected browser cookies, which must also work for live video and tracking.
- The backend must check the role on every request, not only hide buttons in the dashboard.

# 14. DOCKER AND DEPLOYMENT SPECIFICATION

## 14.1 Deployment Environment

All services run on one computer within the college network and start with Docker Compose. The camera is external to Docker.

## 14.2 Docker Services

| Service | Technology | Networks | Persistent storage |
|---|---|---|---|
| web | Nginx and dashboard | front | None |
| api | FastAPI | front, data, pipeline | Snapshots and face crops |
| db | PostgreSQL 16 with pgvector | data | Database volume |
| vision | Python, OpenCV, YOLO, ByteTrack, `buffalo_l`, ONNX Runtime | pipeline, camera | Model files and unsent crossings |
| media | MediaMTX (optional) | camera, front | None |

## 14.3 Network Isolation

The vision worker and database must not share a Docker network. The worker reaches the backend through the private pipeline network, and the backend reaches the database through the data network.

## 14.4 Port Exposure

**Production:** only the web service opens a port on the computer, and only to the college network. PostgreSQL, the internal worker endpoints and RTSP must not be exposed.

**Development:** the database may be accessible from the same computer.

## 14.5 Startup Order

1. The database becomes healthy.
2. The backend starts and applies migrations.
3. The web and vision services start.

All services must restart on failure and produce structured logs.

## 14.6 Docker Compose Files

```text
docker-compose.yml
docker-compose.dev.yml
docker-compose.prod.yml
```

The shared configuration belongs in the main file. The other two hold only the differences.

# 15. CONFIGURATION AND SECRET MANAGEMENT

| Kind | Location | Examples |
|---|---|---|
| Secrets | `.env` | Camera source and credentials, database password, shared worker secret |
| Default settings | `config/settings.yaml` | Frame rate, recognition and light thresholds |
| Runtime settings | `setting` table | Gate line, retention periods, duplicate period |
| College rules | Schedule and permission tables | Working hours, breaks, special days, leave, official duty, emergencies |

## 15.1 Secrets

Never commit `.env`, hardcode credentials, expose them through APIs or write real camera credentials to logs.

## 15.2 Camera Source

`CAMERA_SOURCE` must accept a recorded video file or a live RTSP address. It belongs in `.env`, because an RTSP address can contain the camera password.

Switching to the real camera must need only a configuration change, not a change to the vision code.

## 15.3 ONVIF

ONVIF is used to discover the camera and obtain its stream address. It is not needed once the RTSP address is known.

## 15.4 OneDrive Storage Warning

The project directory is inside OneDrive. These must be stored outside any OneDrive folder, so that they are not copied to the cloud:

- `.env`.
- Snapshots, face crops and enrolment photos.
- Camera recordings.
- Database backups.

# 16. SECURITY AND FACIAL DATA MANAGEMENT

## 16.1 Consent

A faculty member's face must not be enrolled or matched without recorded consent and an active faculty record.

## 16.2 Facial Data

Facial embeddings must be available only to authorised backend operations and never returned through application APIs.

## 16.3 People Who Are Not Registered

When a clear face does not match any enrolled faculty member:

- Keep the crossing record and the best face crop, in the separate list of unrecognised faces.
- Discard the **snapshot** and the embedding. Without an embedding the system cannot recognise the same stranger again.
- Do not create a faculty identity, and do not count the crossing for any faculty member.
- Delete the face crop after its retention limit, and show it only to approvers and administrators.
- State it in the privacy notice at the gate. These people have not given consent, so the college must approve this storage before use.

Section 5.4 gives the full image rules, including uncertain matches and people standing nearby.

## 16.4 Encryption

- HTTPS for the dashboard.
- Encrypted disk storage for the database, images, unsent crossings and backups.

Embeddings must stay searchable through pgvector, so they are protected by disk encryption and restricted access, not encrypted one by one.

## 16.5 Data Retention

A nightly job must remove data after its retention period. The college must set the period for facial data, movement events, images and backups. No period may be assumed without approval.

## 16.6 Facial Data Deletion

- Delete the associated embeddings and face crops.
- Keep an audit record of the deletion, without any of the deleted biometric data.

## 16.7 Audit Logging

The system must log who performed each of these actions, and when:

- Logins.
- User accounts created, changed or deactivated, and passwords reset.
- Permission approvals and rejections.
- Event reviews and corrections.
- Schedule and gate-line changes.
- Facial enrolments and deletions.

## 16.8 Physical Access Control

This is monitoring software. It must not control physical gates or locks. Alerts are requests for administrative review, not automatic findings of misconduct.

## 16.9 Presentation Attack Detection

The first version cannot distinguish a real face from a photograph held up to the camera. Liveness detection is later work.

# 17. FAILURE HANDLING AND RESILIENCE

## 17.1 Camera or Network Failure

- The vision worker must keep trying to reconnect, with gradually longer pauses.
- The backend must raise a camera alert.
- Sessions active during the outage must get an alert for review, but stay active (7.3).

## 17.2 Backend or Database Failure

**Saving:** the worker writes every crossing to a local outbox on disk before sending it. It is removed only after the backend confirms that it was stored.

**Sending in order:**

1. The outbox is sent in crossing-time order, oldest first, one at a time. The next crossing is sent only after the previous one is confirmed.
2. New crossings join the end of the queue. They must not overtake older ones.
3. The backend evaluates each crossing with the schedule, permissions and duplicate period at its original crossing time.

**When order cannot be kept:**

- If a crossing arrives with a time earlier than that person's latest stored event, the backend stores it, sends it for review and leaves the session unchanged. It must not rewrite later events by itself.
- If the backend refuses a crossing as invalid, the worker moves it to a failed list and reports it, so that one bad message cannot block the queue. The backend raises an alert.

**End of the day:** the end-of-day check waits until the worker reports an empty outbox. If the worker cannot be reached, the check runs after a configurable wait. Crossings that arrive later are then sent for review.

Unique crossing keys prevent duplicates when a message is sent again.

## 17.3 Vision Worker Failure

Docker must restart the service. Missing heartbeats must raise a health alert.

## 17.4 Low-Light Conditions

People and crossings must still be recorded, but the identity stays unidentified. The system must not force an unreliable match.

## 17.5 Processing Performance Failure

Drop old frames, keep crossing timestamps correct and report the lower frame rate in Camera Health.

## 17.6 Missing Schedule

Store the crossing, leave an exit's event type unset and raise no restricted-exit alert. An administrator can set the type later through review.

# 18. TESTING REQUIREMENTS

Each major component must be tested independently before full deployment.

## 18.1 Backend Tests

- Faculty registration and updates.
- Authentication, role-based access and user accounts, including creating the first administrator and protecting the last one.
- Schedule and permission changes, approval and rejection.
- Classification, session changes, alerts and administrative review.
- Image rules in 5.4, including that of a person who is not registered only the face crop reaches the image folder.

## 18.2 Policy Tests

`policy.py` must be tested without a database, camera or vision worker. All 18 examples in section 6.3 must give the expected type, session and review result.

## 18.3 Database Tests

- All six rules in section 9.4.
- Rollback when a transaction fails.

## 18.4 Vision Tests

- Video capture, person detection and tracking continuity.
- Face detection, quality evaluation and embedding generation.
- Gate-line crossing and direction.
- Several people crossing, duplicate suppression and low light.

## 18.5 Integration Tests

Test the complete flow: Vision Worker → Backend → PostgreSQL → Dashboard. Verify that:

- Crossings are identified, classified and shown correctly.
- Sessions and alerts change correctly.
- Retries do not duplicate records.
- After a backend outage that covers an exit and a later entry, the crossings are processed in order and give the same result as without the outage.

## 18.6 Deployment Tests

- Docker startup and database persistence.
- Restart of each service and of the computer.
- Power loss and outbox recovery.
- Camera reconnection.

A restart or power failure must not lose a movement event that was already recorded or saved in the outbox.

## 18.7 Physical Camera Tests

Test the real camera in daylight, at night and in direct sunlight, with people entering, leaving and crossing together. Check the camera's view early, because its position may need to change.

## 18.8 Acceptance Targets

Every number in this table is **Proposed**. None has been measured or agreed. S should confirm or change them before Phase 2.

| Measure | How it is counted | Proposed target |
|---|---|---|
| Wrong name | Crossings given the name of the wrong person | 0 in at least 300 crossings by people who should not match |
| Missed match, daylight | Enrolled faculty with a usable face who stay unidentified | At most 10% |
| Missed match, night or direct sun | Same | At most 20% |
| Missed crossing, daylight | Hand-counted crossings that were not recorded | At most 2% |
| Missed crossing, night or direct sun | Same | At most 5% |
| Extra crossing | Recorded crossings that did not happen, including duplicates | At most 1% |
| Wrong direction | Recorded crossings with in and out swapped | At most 1% |
| Time accuracy | Difference from the time seen in the video | At most 1 second |
| Dashboard delay | Crossing to appearing on the dashboard, in normal running | At most 10 seconds |
| Processing speed | Average over one hour on the actual computer | At least 5 analysed frames per second |
| Camera recovery | Time to resume after the camera returns | At most 60 seconds |
| Events lost in a restart or power cut | Recorded or saved events that are missing afterwards | 0 |

- Use at least 100 hand-counted crossings for each lighting condition. Report the counts as well as the percentages.
- Wrong names have the strictest target, because naming the wrong person is worse than leaving a crossing unidentified. Zero in 300 suggests a true rate below about 1%. It does not prove that errors cannot happen.
- Report crossings with no usable face separately. They show whether the camera is well placed, and are not counted as missed matches.
- If a target is missed, report the measured result. Do not change the target without S's agreement.

# 19. IMPLEMENTATION ROADMAP

| Phase | Status |
|---|---|
| Repository audit and gap report | **Complete** (21.1) |
| Architecture | Written; this specification builds on it |
| Phases 1 to 6 | Built; `README.md` says what is still unmeasured |
| Phase 7 | Started: the camera is connected to the live view; its position, the gate line and the accuracy counts are open |
| Phase 8 | Workflow, outage and accuracy tool built and passed with stand-in cameras; the run at the real gate is open |

## PHASE 1 – Database and Backend

Build database migrations, authentication, roles, user accounts, and the faculty, schedule and permission APIs.

**Complete when:** the backend tests for these APIs and all database tests in 18.3 pass, and an administrator created with `create_admin.py` can sign in.

## PHASE 2 – Facial Enrolment and Matching

Build enrolment, face-quality checks, embedding generation, pgvector storage and identity matching.

**Complete when:** the wrong-name and missed-match rates are measured on consented sample faces and meet the agreed daylight targets in 18.8.

## PHASE 3 – Tracking and Gate-Line Detection

Build video capture, person detection, ByteTrack, gate-line configuration, crossing detection, direction and the outbox. Use recorded video.

**Complete when:** results on recorded daylight video meet the agreed targets for missed crossings, extra crossings, wrong direction and time accuracy. Processing speed is measured on the actual computer.

## PHASE 4 – Events, Sessions and Alerts

Build classification, sessions, duplicate prevention, permission evaluation, alerts, reviews, image rules and ordered processing of late crossings.

**Complete when:** all 18 examples in 6.3 pass, and the outage test in 18.5 gives the correct sessions.

## PHASE 5 – Dashboard Integration

Connect all existing pages to real APIs. Add login, alerts and reviews, permissions, and user accounts.

**Complete when:** no page uses sample data, every page works without internet access, and the dashboard delay target is met.

## PHASE 6 – Production Docker Setup

Build the production Compose configuration, network isolation, persistent volumes, health checks, restart policies, structured logging, and backup and recovery.

**Complete when:** restarting each service and cutting the power lose no recorded or saved event, and a backup has been restored successfully.

## PHASE 7 – Physical Camera Deployment

Connect the CP Plus camera. Configure its stream, credentials, position, gate line, recognition threshold and light settings.

**Complete when:** at least 100 hand-counted crossings each in daylight, at night and in direct sunlight meet the agreed targets in 18.8, and the camera recovery target is met.

## PHASE 8 – Full System Validation

Validate the complete workflow on the real camera.

**Complete when:** each of the six event types, a late approval, an unidentified crossing and a camera outage are carried out at the gate and give the expected dashboard result.

# 20. IMPORTANT DESIGN DECISIONS AND RISKS

These must be resolved before production deployment. None of them stops Phase 1.

## 20.1 Shared Gate Usage

Do students and visitors use the same gate? If they do, many crossings will be by people who are not registered. The system lists those with a clear face under Unrecognised faces, which needs no review. Crossings with no usable face would still need review, and there could be too many to check one by one.

## 20.2 Face Visibility

Can the camera see faces in both directions? People walking away may show only their backs. Those exits stay unidentified and cannot raise an alert for a named person. Camera placement must be checked before deployment.

## 20.3 Other Gates

Can faculty leave through another gate? Those movements will not be recorded, and the system must not claim complete coverage.

## 20.4 Working Schedules

The college must provide working hours for each day, break periods, special working days and holidays.

## 20.5 Permission Approval

The college must define who can request permissions, approve them, review restricted exits and resolve alerts.

## 20.6 Retention Policy

The college must decide how long to keep facial data, movement records, snapshots, unreviewed images and backups.

## 20.7 Privacy Approval

Before enrolling real faculty members, the college must approve the privacy notice, consent process, access rules, retention policy and deletion process.

## 20.8 Model Licensing

- `buffalo_l` is identified as non-commercial research only.
- YOLO is identified as AGPL-3.0.

Both licences must be reviewed against the intended college use before deployment. A model being available does not mean it is approved for that use.

## 20.9 CPU Performance

The target of five analysed frames per second must be measured on the actual computer, especially without a dedicated GPU.

## 20.10 Recognition Threshold

The threshold of 0.42 is only an initial value. It must be calibrated using representative, consented sample faces, and must favour an unidentified crossing over an unreliable name.

# 21. CODING AGENT IMPLEMENTATION INSTRUCTIONS

These instructions apply to any coding agent working on this repository.

## 21.1 Repository Audit and Gap Report: Complete

- [x] Repository audit: [Phase 1 audit](https://claude.ai/artifact/SpPV19ea8KZZ7aQgzxjQdN)
- [x] Gap report: [Gap analysis](https://claude.ai/artifact/BZqjf39ypQRMpejyCkkKch)

Both describe commit ff768f4. Do not repeat them. Before starting a phase, check whether the repository has changed since that commit, and review only what changed.

The main finding: the dashboard (on sample data) and the database schema are real. The backend, vision worker and scripts contain descriptions only, so their code must be written.

## 21.2 Where Changes Go

Make every change in the `FPF` folder first. Push to GitHub only when S asks for it.

## 21.3 Preserve Existing Work

Do not:

- Replace the dashboard unnecessarily or remove existing pages.
- Rewrite working functionality without justification.
- Replace the database schema wholesale.
- Rename existing endpoints without a migration plan.
- Remove folders merely because they are not currently used.

The lecture tables and the `services/marking` folder may remain unused.

## 21.4 Incremental Implementation

Implement the system phase by phase. After each phase, report:

1. What was implemented.
2. Files created and modified.
3. Database changes.
4. Tests run and their actual results.
5. Unresolved issues.

Do not claim that a test passed unless it was actually run.

## 21.5 Security Requirements

Never:

- Commit `.env`, camera credentials, real faculty biometric data, face embeddings or database backups with personal data.
- Expose PostgreSQL or RTSP publicly.
- Allow the vision worker to connect to the database.
- Return embeddings through API responses.
- Create a default administrator password.

## 21.6 Documentation

Maintain the README, architecture, environment variables, Docker deployment, API, database migrations and testing instructions.

## 21.7 Final Delivery

- Working backend and vision worker.
- Existing dashboard connected to real APIs.
- PostgreSQL 16 with pgvector.
- Docker Compose deployment.
- Camera integration.
- Authentication, roles and user accounts.
- Classification, sessions, permissions, alerts and reviews.
- Test coverage and deployment documentation.

The implementation must be validated against the eight phases and their completion criteria.

# 22. FINAL IMPLEMENTATION PRINCIPLES

1. Preserve the existing repository structure wherever practical.
2. Keep the vision worker independent from the database.
3. Keep identity resolution and classification in the backend.
4. Treat tracking IDs as temporary, not permanent identities.
5. Confirm actual gate-line crossings before creating movement observations.
6. Preserve original crossing timestamps, and process crossings in the order they happened.
7. Use unique crossing keys to prevent duplicate events.
8. Keep event type separate from crossing direction.
9. Keep schedules and permissions configurable.
10. Never force an uncertain facial match.
11. Keep only a face crop of people who are not registered, for a limited time, and never their embedding.
12. Preserve existing dashboard pages and styling.
13. Use database migrations rather than destructive schema replacement.
14. Isolate Docker services using the specified networks.
15. Protect camera credentials and biometric data.
16. Treat alerts as administrative review items, not automatic misconduct findings.
17. Validate the system with recorded video before connecting the physical camera.
18. Measure CPU performance and recognition accuracy instead of assuming them.
19. Do not enrol real faculty until privacy and consent requirements are approved.

# APPENDIX A. CHANGES FROM VERSION 1.0

| Change | Sections |
|---|---|
| Restricted exit limited to working hours | 6.1 |
| Rule order added, with 18 examples | 6.2, 6.3 |
| Snapshots follow the same privacy rules as face crops | 4 (steps 9 and 10), 5.4, 16.3 |
| User accounts and first administrator added | 11.1, 11.2, 12.2, 16.7 |
| Late crossings processed in order | 8, 17.2, 18.5 |
| Measurable finish lines, with proposed targets | 18.8, 19 |
| Audit and gap report marked complete | 19, 21.1 |
| ONNX Runtime added | 2, 14.2 |
| Worker gets the gate line from the backend, because it cannot read the database | 5.2, 11.9 |
| Camera outage raises an alert without ending the session | 7.3, 17.1 |
| Three missing existing tables listed, and the seven new ones named | 9.2, 9.3 |

**End of Build Specification**

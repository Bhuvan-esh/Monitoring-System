# Faculty Movement Monitoring System

A camera at the college gate, face recognition, and a dashboard that shows when each registered faculty member came in
and went out. One gate and one camera for now. It runs on a single computer with Docker; no cloud service is involved.

It records movements and asks people to look at unusual ones. It never opens, closes or blocks a gate, and an alert is a
request for review, not a finding of misconduct.

**Contents:** [What is built](#what-is-built) · [Architecture](#architecture) · [Phases](#phases) ·
[Still open](#still-open) · [Layout](#layout) · [Run the system](#run-the-system) · [Production](#production) ·
[Tests](#tests) · [Measure accuracy](#measure-accuracy-at-the-gate) · [Enrol faces](#enrol-faces-and-try-matching) · [Connect the camera](#connecting-the-camera) ·
[Dashboard pages](#dashboard-pages)

> **Status:** Phases 1 to 6 are built and tested, and the gate camera is connected to the live view. The whole workflow
> passes with stand-in cameras. Nobody has been recorded at the real gate yet, and how accurately the system works there
> has not been measured. It must not be relied on for decisions about people before that.

## What is built

| Part | What it does |
|---|---|
| **Faculty records** | Faculty ID, name, department, designation, consent, active or not |
| **Face enrolment** | 3 to 6 photos per person, from files or the camera. Blurred, small or mismatched photos are refused. Only the numerical face template is stored, not the photo |
| **Recognition** | Names a person only when the match is close enough and clearly ahead of the second-best person. Nobody else gets a name |
| **Unrecognised faces** | People at the gate who are not registered: face picture, time and direction, in a list of their own. They count for no faculty member |
| **Gate crossings** | Follows people through the picture and counts a crossing when their feet pass a line drawn across the gate, with its direction |
| **Events and sessions** | Turns each crossing into one of six event types, using the timetable, breaks and permissions, and joins them into stays |
| **Permissions** | Leave, official duty and other permitted exits, requested and approved in the dashboard. A late approval corrects the event |
| **Alerts and reviews** | Exits in restricted hours, contradictory movements, late returns, camera faults, missing backups. Every decision is logged with who made it |
| **Dashboard** | Twelve pages after sign-in, with live picture, boxes and names, history, exports and settings. Works without internet access |
| **Accounts** | Viewer, approver and administrator. The backend checks the role on every request |
| **Production setup** | HTTPS, separated networks, locked-down containers, encrypted nightly backups that are checked by restoring them |

## Architecture

```mermaid
flowchart LR
    camera(["Gate camera"]) -- "RTSP video" --> vision
    browser(["Browser"]) -- "HTTPS" --> web

    subgraph computer ["One computer, Docker Compose"]
        web["<b>web</b><br/>nginx: dashboard files<br/>and way to the API"]
        api["<b>api</b><br/>FastAPI: identity, rules,<br/>events, sign-in"]
        vision["<b>vision</b><br/>finds and follows people,<br/>finds faces"]
        db[("<b>db</b><br/>PostgreSQL<br/>with pgvector")]
        backup["<b>backup</b><br/>nightly, encrypted"]
        images[/"event pictures"/]
        outbox[/"outbox: crossings<br/>not yet confirmed"/]
    end

    web --> api
    vision -- "crossings, status<br/>(shared secret)" --> api
    api -- "photo checks, live picture" --> vision
    api --> db
    api --> images
    vision --> outbox
    db --> backup
    images --> backup
```

`web` and `backup` run in production only. In development the API serves the dashboard itself.

**Who can reach what.** The services are on separate private networks. The vision worker cannot reach the database, the
database has no way to the internet, and the web server reaches only the API.

| Network | Services | Way out |
|---|---|---|
| `data` | db, api, backup | none |
| `pipeline` | api, vision | none |
| `camera` | vision | to the camera, and once to download the models |
| `front` (production) | web, api | none |
| `outside` (production) | web | the one open port |

### From the camera to an event

```mermaid
sequenceDiagram
    participant C as Camera
    participant V as Vision worker
    participant O as Outbox (disk)
    participant A as API
    participant D as Database
    C->>V: pictures, 5 analysed per second
    V->>V: light, people (YOLO), tracks (ByteTrack), gate line
    V->>V: best 3 faces near the line, face templates (InsightFace)
    V->>O: crossing saved to disk
    O->>A: oldest first, one at a time
    A->>D: compare with enrolled faces (pgvector)
    A->>A: timetable, breaks, permissions, present session
    A->>D: event, session and alert, all or none
    A-->>O: confirmed, copy deleted
```

- **The vision worker names nobody.** It sends what it saw, and the backend decides who it was and what it means.
- **No crossing is lost when a part stops.** It waits in the outbox until the backend confirms it, and a unique key keeps
  it from being stored twice.
- **A track number is not an identity.** It lasts only while a person is in the picture.

### What a crossing becomes

| Direction | Situation | Event |
|---|---|---|
| In | Not recorded inside | `CHECK_IN` |
| In | Out on a break | `BREAK_RETURN`; after the break has ended, also an alert |
| Out | With an approved permission | `AUTHORISED_EXIT` |
| Out | During a break | `BREAK_EXIT` |
| Out | In working hours, without permission | `RESTRICTED_EXIT` and an alert |
| Out | Outside working hours | `CHECK_OUT` |

A crossing that contradicts the one before it, such as leaving twice, is stored and sent for review. Without a timetable
an exit gets no type. The camera's own record, its direction and time, is never changed by a review.

### Technology

| Task | Used |
|---|---|
| Finding people | YOLO11n on ONNX Runtime |
| Following people | ByteTrack, own implementation |
| Faces and templates | SCRFD and ArcFace from InsightFace `buffalo_l`, 512 numbers per face, on the processor |
| Backend | Python 3.13, FastAPI |
| Database | PostgreSQL 16 with pgvector |
| Dashboard | HTML and JavaScript, Tailwind styles stored locally |
| Web server, backups | nginx; `pg_dump` and GnuPG (AES-256) |

**Licences.** `buffalo_l` is for non-commercial research only, and YOLO11 is under AGPL-3.0. Check both before any use
beyond this college project.

### Protecting people's data
- Nobody is enrolled or named without recorded consent. Deleting face data takes effect at once and is
  logged; backups made earlier still hold it until they are deleted.
- The API never returns a face template. Photos used for enrolment are checked in memory and not kept.
- Of people who are not registered, the face picture, time and direction of each crossing are kept, apart from the faculty
  records. No template is kept, so the system cannot follow them from one day to the next. The picture is deleted after
  `unrecognised_images_days` in `config/settings.yaml` (7, a proposal). Backups made earlier still hold it. Only approvers
  see it. **They have not agreed to this**, so the notice at the gate must say it, and the college must approve it before use.
- In event pictures, other people's faces are made unrecognisable.
- Passwords and the camera login are in a `.env` file outside the project folder. They are not in this repository.
- There is no default account. Passwords are stored as hashes, and five wrong attempts lock a name for 15 minutes.

## Phases

| Phase | Content | State |
|---|---|---|
| Preparation | Audit of the original dashboard, gap report, specification | Done |
| 1 | Database, migrations, sign-in, roles, faculty, timetable and permission APIs | Done |
| 2 | Face enrolment, quality checks, templates, matching | Built. Right on a first small set of real photos; error rates not measured |
| 3 | Finding and following people, gate line, direction | Built. Tested with made-up movements only, no gate recording yet |
| 4 | Six event types, sessions, alerts, reviews, outbox | Done |
| 5 | Dashboard on the real backend, sign-in, live view, accounts | Done |
| 6 | Production setup, network separation, backup and restore | Done. A real power cut has not been tried |
| 7 | The real camera: connection, position, gate line, light, thresholds | **Started.** Connected, and names appear in the live view close to the camera. Position, gate line and accuracy are open |
| 8 | Whole system: every event type, late approval, outage, accuracy | Built and passed with stand-in cameras. **The run at the real gate is still to do** |

`docs/build-specification.md` says in section 19 what each phase must show before it counts as complete, and in 18.8 the
proposed accuracy targets.

**Measured so far**, on the laptop it runs on (Intel i5-13420H, no graphics card), with noise pictures of 1920 × 1080: 27 to 37
pictures per second with an empty gate, 5.1 to 5.9 with three simulated people. The target is 5, so there is little room.
From crossing to dashboard: 3.7 seconds in a simulated run; the target is 10. The gate camera sends 1920 × 1080 in H.265
at 15 pictures per second; the system analyses 5 of them. After an outage
of a stand-in camera the picture was back within 20 to 22 seconds; the target is 60.

## Still open
- **Nobody has crossed the line at the real gate yet.** At the distance first tried, faces were 21 to 41 pixels
  wide, and a name needs 60. Closer to the camera people were matched.
- **Accuracy at the gate is unmeasured.** It needs [crossings counted by hand](#measure-accuracy-at-the-gate): 100 in each light,
  and 300 by people who are not enrolled. The limits under `faces:` in `config/settings.yaml` are starting values.
- **Leaving faces may not be visible.** People walking away show their backs. Such exits stay unidentified.
- **A photo held up to the camera is not recognised as a photo.** There is no liveness check.
- **Only people who cross the gate line are recorded.** Someone who stands in view and turns back appears in the live view only.
- **Other gates are not covered,** so the records are never complete proof of presence or absence.
- **The college has to decide:** the timetable, who approves permissions, how long records, pictures and backups are kept
  (7 days for unreviewed pictures and unrecognised faces is only a proposal), the privacy notice and consent process, and whether to open the
  dashboard to its network.

## Layout

```
├── docs/build-specification.md   what is being built, phase by phase (read first)
├── docs/architecture.md          the original classroom design; the specification replaces it where they differ
├── config/settings.yaml          limits, times and light levels (no secrets)
├── .env.example                  passwords and camera address go in a copy of this, outside the project
├── docker-compose.yml            all services; .dev.yml and .prod.yml add what differs
├── db/                           original tables, and the changes since then (applied when the API starts)
├── api/                          FastAPI: identity, rules, events, sign-in, permissions, live view
├── services/
│   ├── capture/                  camera or recording → pictures, reconnecting
│   ├── vision/                   light, people, tracks, gate line, faces, templates, outbox
│   ├── web/                      production web server
│   ├── backup/                   encrypted backups and restore
│   └── marking/                  from the original classroom design, not used
├── web/                          the dashboard
├── tests/                        backend, database, vision, browser and whole-system tests
├── scripts/                      camera test, live view, enrol photos, try matching, measure accuracy
└── data/crops/                   empty; pictures are kept inside Docker
```

## Run the system
Docker Desktop must be running. Keep `.env` **outside OneDrive**, because it will hold passwords. In PowerShell:
```
mkdir $HOME\fpf-private
copy .env.example $HOME\fpf-private\.env      # then set POSTGRES_PASSWORD and WORKER_SECRET in it
                                               # COMPOSE_FILE in it chooses development (as it stands) or production
$env:COMPOSE_ENV_FILES = "$HOME\fpf-private\.env"   # needed in every new PowerShell window

docker compose up -d --build api vision    # the first start of vision downloads the face models (276 MB)
docker compose exec api python -m api.create_admin    # first administrator; there is no default account
```
Then open **http://127.0.0.1:8000** and sign in. The dashboard needs no internet access. It must be opened from this
address, not as a file or from another port, because the sign-in belongs to it. Further accounts are made under
**Settings**. The API can be tried at http://127.0.0.1:8000/api/docs (only that page needs internet access).

- The API applies `db/schema.sql` and `db/migrations/` by itself. Never edit an applied migration; add the
  next numbered file.
- Postgres keeps the password from its first start. Changing it in `.env` later does not change it there.
- `docker compose down` keeps the data. `docker compose down -v` deletes it.

## Production
Development and production use the same data; only one runs at a time. Production differs in this:

| | Development | Production |
|---|---|---|
| Address | http://127.0.0.1:8000 | https://localhost |
| Open ports | backend and database, this computer only | web server only; this computer only until `WEB_BIND` says otherwise |
| Backups | none | every night, encrypted, each one checked by restoring it |
| Containers | normal | read-only, no extra rights, one JSON object per log line |

1. In `.env`, set `COMPOSE_FILE` to the production line, `BACKUP_PASSWORD` (at least 20 random letters and digits) and
   `BACKUP_DIR` (a folder outside OneDrive, better on another disk). **Keep a copy of `BACKUP_PASSWORD` somewhere else.**
   Without it no backup can be opened.
2. Run `docker compose up -d --build --remove-orphans --wait`. It waits until the first backup is made and checked.
3. Open https://localhost. The server made its own certificate, so the browser warns the first time. For a college
   certificate, put `fpf.crt` and `fpf.key` in a folder and name it in `TLS_DIR`.

**Opening it to the college network** is a decision for the college. Set `WEB_BIND=0.0.0.0` and the computer's address in
`WEB_NAMES`, run the command from step 2 again, and allow the port in the Windows firewall. The database, the camera and
the worker's addresses stay closed.

**After a power cut** everything starts again with Docker. Docker Desktop must be set to start when you sign in to
Windows. Crossings that were not sent yet wait in the `outbox` volume.

**Backups** hold the database and the event pictures. `.env` is not in them. A backup on the same disk does not help if
that disk fails. If one is missed because the computer was off, it is made at the next start. **Settings** shows the last
one, and an alert is raised after 36 hours without a good one. None is ever deleted until `BACKUP_KEEP_DAYS` is set; the
college has to decide this, because face data deleted in the dashboard stays in older backups until they are deleted.
```
docker compose exec backup backup now       # one now
docker compose exec backup backup list
```
**Putting one back.** On a new computer, first do steps 1 and 2 with the same `BACKUP_PASSWORD` and `BACKUP_DIR`.
```
docker compose stop api vision backup
docker compose run --rm restore NAME        # a name from the list
docker compose up -d --wait
```
The database from before is kept as `attendance_before_...`. Everyone has to sign in again, and everything recorded
since the backup is missing. Afterwards, delete again any face data that was deleted since that backup.

## Tests
```
docker compose run --rm --build tests
docker compose run --rm --build vision-tests
```
The tests use their own database (`attendance_test`) and never touch the real one. The browser tests in `tests/web`
need Chromium and are run by hand; the first lines of `tests/web/test_pages.py` say how.
`python tests/end_to_end/production.py` starts a second, empty production system beside the real one, stops it without
warning in the middle of storing crossings, loses its data, restores a backup and then deletes it all again.
`python tests/end_to_end/outage.py` starts a stand-in camera that sends a test pattern, and takes it away in three ways:
power, a frozen picture and the network. It also checks that a refused login is tried only once.

## Measure accuracy at the gate
Somebody stands at the gate and writes down every crossing for a while, with the clock shown in the Live view. Save each
count in `fpf-private\counts`, in a file named with the day and the light: `2027-01-12 daylight.csv` (or `night`, or `sun`).
```
10:00:00,START
10:02:15,IN,FAC001
10:02:40,OUT,-
11:00:00,END
```
`-` is somebody who is not registered. Then run `python scripts/accuracy.py` and sign in as an approver or administrator. It
shows wrong names, missed names, missed and extra crossings, swapped directions, delay and speed for each light, against the
proposed targets, and lists every mistake with its time. It says "too few to say" below 100 crossings in a light, or below 300
by people who are not enrolled. It judges what the system decided by itself, even if somebody corrected it afterwards.
The files name people and times, so they stay out of the project folder.

## Enrol faces and try matching
Only people who have agreed in writing. Keep the photos outside OneDrive and Git:
```
fpf-private\enrolment-photos\FAC001 - Full Name\1.jpg     3 to 6 photos of each person
fpf-private\test-photos\FAC001\a.jpg                      other photos of the same people
fpf-private\test-photos\Unknown\b.jpg                     people who are not registered
```
```
python scripts/enrol_batch.py       # checks and enrols the first folder
python scripts/try_matching.py      # says who is in each photo of the second folder; stores nothing
docker compose exec api python -m api.measure_matching    # compares the enrolled photos with each other
```
Both scripts use the development address; in production enrol people on the dashboard. Photos are checked in memory. The database keeps only the embedding, and no address returns it. If the face
model changes, enrol the photos again.

## Record crossings from the camera
The vision worker watches the camera only when `CAMERA_LIVE=true` is in `.env`. Do this after `scripts/test_stream.py`
works on the college network, then run `docker compose up -d vision`. Nothing is counted until an administrator has drawn
the gate line in the **Live view**.
If the backend is away, crossings wait in the `outbox` volume. After a refused login the worker waits until it is
started again, because the camera can lock the account.

Pictures are kept in the `images` volume and unsent crossings in `outbox`, both inside Docker and outside OneDrive. The
disk itself must be encrypted (BitLocker on Windows). How long pictures are kept is under `retention` in
`config/settings.yaml`; 7 days for unreviewed ones and for unrecognised faces is a proposal the college has to confirm.

## Count gate crossings in a recording
Shows whether the camera view and the gate line work. It names nobody and stores nothing in the database.
Save the recording as `fpf-private\gate.mp4`, then in PowerShell (the first run downloads the 11 MB person model):
```
$env:COMPOSE_ENV_FILES = "$HOME\fpf-private\.env"
docker compose run --rm -v "$HOME\fpf-private:/video" vision python -m services.vision.count_crossings /video/gate.mp4 --grid
docker compose run --rm -v "$HOME\fpf-private:/video" vision python -m services.vision.count_crossings /video/gate.mp4 --line 0.1,0.6 0.9,0.6 --inside 0.5,0.9 --review
```
The first command saves `gate-grid.jpg`. Read from it where the line starts and ends **on the ground**, and any point
inside the college, and put them in the second command. It lists the crossings with their times and saves
`gate-review.mp4` with the boxes drawn in. To measure errors, write the crossings you count by eye in
`gate.csv`, one per line (`3:25,IN`), and add `--counted /video/gate.csv`. The last lines show the speed.

## Connecting the camera

1. In the `.env` outside OneDrive, set `CAMERA_SOURCE`, `CAMERA_USERNAME` and `CAMERA_PASSWORD`.
   The address is usually one of these two. This camera's stream was earlier noted at the first one:
   - `rtsp://<camera IP>:554/`
   - `rtsp://<camera IP>:554/cam/realmonitor?channel=1&subtype=0`
2. On the college network, run `python scripts/test_stream.py`. It needs
   `python -m pip install opencv-python-headless` once. It names the step that fails, or prints the
   format, size and frame rate and saves one picture beside `.env`.
3. Set `CAMERA_LIVE=true` in `.env` and run `docker compose up -d vision`.
4. In the dashboard, open **Live view** and draw the line on the ground across the gate. Counting starts within seconds.

Browsers cannot play `rtsp://`. The vision worker passes on the pictures it has analysed (`/api/live/1.mjpg`) with the
boxes and names beside them (`WS /api/live/1/tracks`). Names are looked up only while somebody watches, and nothing of
the live view is stored. `live.playback` in `config/settings.yaml` can name `webrtc` or `hls` instead, for the optional
MediaMTX bridge (development only, `docker compose --profile media up -d media`), which has not been tried with the real camera.
`python scripts/live_view.py` shows the camera without the vision worker: save `http://127.0.0.1:8890/cam1.mjpg`
under **Cameras**, "Try another stream".

## Dashboard pages

| Page | Shows | Lowest role |
|---|---|---|
| Overview | Recorded inside and outside, entries, exits, open alerts, the college day | Viewer |
| Live view | Camera picture with a box around everybody, the name and saved details of recognised people, or why a name is missing. Watching records nothing; administrators draw the gate line | Viewer |
| Attendance log | First in and last out per person, every crossing of a day, CSV export | Viewer |
| Sessions | Each stay with its breaks | Viewer |
| Alerts & reviews | Alerts, crossings to review, and decisions about them | Approver |
| Directory & enrol | Faculty records, face enrolment and deletion | Viewer; changes: Administrator |
| Recognition | Face pictures and match scores; unidentified ones for approvers only | Viewer |
| Unrecognised faces | People who are not registered: face, time, direction; pictures for approvers only | Viewer |
| Permissions | Requests, approvals and history | Approver |
| Cameras, Camera health | Connection, test, minute-by-minute history | Viewer; test: Administrator |
| Settings | Timetable, special days, accounts, values from `config/settings.yaml` | Viewer; changes: Administrator |

All data goes through `web/js/api.js`; no page names a backend address. The backend checks the role on every request.
Times are the college's, whatever the computer is set to. Pages refresh by themselves every 3 to 10 seconds.
Fonts, styles and the HLS player are stored in `web/vendor`; `web/vendor/tailwind.config.js` says how to build the styles
again after using a new Tailwind class.

The dashboard records **times only**: no attendance percentage, no present, absent or late. "Not seen" is never shown
as absent. People who are not registered are listed under Unrecognised faces and never count as faculty.

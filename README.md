# Camera Attendance Prototype

Face-recognition attendance from a fixed IP camera. See `docs/architecture.md` for the design.

## Layout

```
attendance-prototype/
├── docs/build-specification.md  what is being built, phase by phase (read first)
├── docs/architecture.md      original classroom design; the build specification replaces it where they differ
├── config/settings.yaml      thresholds, windows, light levels (no secrets)
├── .env.example              camera URL + DB password go in .env (never committed)
├── docker-compose.yml        Postgres 16 + pgvector
├── db/schema.sql             original tables, incl. the face embedding table and movement_event
├── db/migrations/            changes since then, applied when the API starts
├── services/
│   ├── capture/              [1] RTSP → frames, camera health
│   ├── vision/               [2]-[10] light, YOLO people, tracking, faces, embed, match, entry/exit
│   └── marking/              [11] IN/OUT log per day and session (after each session)
├── api/                      FastAPI: sign-in, accounts, faculty, schedule, permissions (more to come)
├── tests/                    backend and database tests
├── web/                      Tailwind dashboard, one page per pipeline step (working, sample data)
├── data/crops/               face crops (evidence), not committed
└── scripts/                  one-off tools (camera test, live view, enrol photos, try matching)
```

## Status
- **Database and backend (Phase 1): built.** Sign-in, roles, user accounts, faculty records, schedule and
  permissions. Not connected to the dashboard yet (Phase 5).
- **Face enrolment and matching (Phase 2): built, not yet measured on real faces.** The limits under `faces:` in
  `config/settings.yaml` are starting values.
- **Dashboard (`web/`): built**, still running on sample data.
- `api/`, `services/capture/` and `services/vision/`: working (accounts, faculty, schedule, permissions, enrolment, gate
  crossings, events, sessions, alerts). The dashboard is not connected to them yet and shows sample data.
- `services/marking/`: skeleton only, not used for faculty movement.
  Phases are in `docs/build-specification.md` section 19.

## Run the dashboard
```
cd web
python -m http.server 5500 --bind 127.0.0.1
```
Open http://127.0.0.1:5500

## Run the database and backend
Docker Desktop must be running. Keep `.env` **outside OneDrive**, because it will hold passwords. In PowerShell:
```
mkdir $HOME\fpf-private
copy .env.example $HOME\fpf-private\.env      # then set POSTGRES_PASSWORD and WORKER_SECRET in it
$env:COMPOSE_ENV_FILES = "$HOME\fpf-private\.env"   # needed in every new PowerShell window

docker compose up -d --build api vision    # the first start of vision downloads the face models (276 MB)
docker compose exec api python -m api.create_admin    # first administrator; there is no default account
```
Then open http://127.0.0.1:8000/api/docs to try the API (that page needs internet access; the API does not).

- The API applies `db/schema.sql` and `db/migrations/` by itself. Never edit an applied migration; add the
  next numbered file.
- Postgres keeps the password from its first start. Changing it in `.env` later does not change it there.
- `docker compose down` keeps the data. `docker compose down -v` deletes it.

## Test the backend
```
docker compose run --rm --build tests
docker compose run --rm --build vision-tests
```
The tests use their own database (`attendance_test`) and never touch the real one.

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
Photos are checked in memory. The database keeps only the embedding, and no address returns it. If the face
model changes, enrol the photos again.

## Record crossings from the camera
The vision worker watches the camera only when `CAMERA_LIVE=true` is in `.env`. Do this after `scripts/test_stream.py`
works on the college network, then run `docker compose up -d vision`. Nothing is counted until an administrator has set
the gate line (`PUT /api/settings/movement`; drawing it on the dashboard follows with the dashboard connection).
If the backend is away, crossings wait in the `outbox` volume. After a refused login the worker waits until it is
started again, because the camera can lock the account.

Pictures are kept in the `images` volume and unsent crossings in `outbox`, both inside Docker and outside OneDrive. The
disk itself must be encrypted (BitLocker on Windows). How long pictures are kept is under `retention` in
`config/settings.yaml`; 7 days for unreviewed ones is a proposal the college has to confirm.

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

## Connecting the RTSP camera to the dashboard

Browsers cannot play `rtsp://`, so the stream is converted on the server and the dashboard plays
whatever format the camera config names. `web/js/player.js` handles all of them:

| `live.playback` | Path | Delay | Notes |
|---|---|---|---|
| `mjpeg` | camera → FastAPI (`/api/live/1.mjpg`) | ~1 s | Simplest; boxes drawn into the picture by the backend |
| `webrtc` | camera → MediaMTX → browser (WHEP) | < 1 s | Boxes come from `WS /api/live/1/tracks` |
| `hls` | camera → MediaMTX → browser | 2–6 s | Works in every browser |
| simulated | none | – | Default until a camera is connected |

Steps:
1. In the `.env` outside OneDrive, set `CAMERA_SOURCE`, `CAMERA_USERNAME` and `CAMERA_PASSWORD`.
   The address is usually one of these two. This camera's stream was earlier noted at the first one:
   - `rtsp://<camera IP>:554/`
   - `rtsp://<camera IP>:554/cam/realmonitor?channel=1&subtype=0`
2. On the college network, run `python scripts/test_stream.py`. It needs
   `python -m pip install opencv-python-headless` once. It names the step that fails, or prints the
   format, size and frame rate and saves one picture beside `.env`.
3. Run `python scripts/live_view.py` and leave it open. It connects to the camera only while someone
   is watching, serves this computer only, and does not retry a refused login.
4. In the dashboard at `http://127.0.0.1:5500`, open **Cameras**, choose MJPEG and save
   `http://127.0.0.1:8890/cam1.mjpg`. "Back to simulated" undoes it. The camera password never goes
   into the browser.

Until face recognition is connected, the Live view shows only the picture, with no names or counts.
The other pages still show sample data.

For less delay, the optional MediaMTX bridge serves `http://127.0.0.1:8889/cam1/whep` (WebRTC) and
`http://127.0.0.1:8888/cam1/index.m3u8` (HLS): `docker compose --profile media up -d media`.

MediaMTX as the bridge is **[my call]**, not in the architecture doc. go2rtc would work the same way.
The MediaMTX setup has not been tried against the real camera yet.

## Dashboard pages

| Page | Architecture | Shows | Backend call later |
|---|---|---|---|
| Overview | – | People in the room, people seen today, entries/exits, uptime, occupancy chart, current session | several below |
| Live view | §7.1, §12 | Feed with person boxes, track ids, names, light level; entry/exit by a drawn gate line | `GET /api/live.mjpg`, `PUT /api/settings/movement` |
| Attendance log | §12 | First in / last out per person, every IN/OUT event, CSV export | `GET /api/events` |
| Sessions | §7.5 + §12 | Each lecture, minutes each person was in the room, evidence (best face, events, snapshots) | `GET /api/sessions` |
| Directory & enrol | §7.3 | Gallery; add a person from uploads or a camera capture, with quality + look-alike checks | `GET/POST /api/people`, `POST /api/camera/snapshot`, `POST /api/enrol/check` |
| Recognition | §7.4 | Best face crop per track per window, score, light | `GET /api/sightings` |
| Cameras | §9, §13 | Connection status, server-side RTSP test, stream preview, test stream URL, setup steps | `GET /api/cameras`, `POST /api/cameras/{id}/test` |
| Camera health | §7.2, §5 | Per-minute OK / fault / dark, lighting timeline | `GET /api/camera/health` |
| Settings | §9 | Values from `config/settings.yaml` (read-only) | `GET /api/settings` |

All data goes through `web/js/api.js`. Set `API_BASE` (e.g. `http://127.0.0.1:8000/api`) and every
page switches from `web/js/mock-data.js` to the endpoints above; the mock objects show the JSON
shape each endpoint should return. The full endpoint list is in `api/main.py`.

The dashboard records **times only** (§12 scope change): no attendance percentage, no
present/absent or late rules. "Not seen" is never shown as absent.

## Still open (architecture §13)
- Is the door in the camera view? Both modes are in the live view; pick one once known.
- Snapshot only, or a short clip too, per entry/exit event?
- Which camera controls (ONVIF) the dashboard needs, and who may use them. Not built.
- The marking rules, if attendance outcomes come back into scope.
- YOLO model size for CPU-only running.

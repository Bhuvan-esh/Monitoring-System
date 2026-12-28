# Camera Attendance Prototype

Face-recognition attendance from a fixed IP camera. See `docs/architecture.md` for the design.

## Layout

```
attendance-prototype/
├── docs/build-specification.md  what is being built, phase by phase (read first)
├── docs/architecture.md      original classroom design; the build specification replaces it where they differ
├── config/settings.yaml      thresholds, windows, light levels (no secrets)
├── .env.example              camera URL + DB password go in .env (never committed)
├── docker-compose.yml        all services; .dev.yml and .prod.yml add what differs
├── db/schema.sql             original tables, incl. the face embedding table and movement_event
├── db/migrations/            changes since then, applied when the API starts
├── services/
│   ├── capture/              [1] RTSP → frames, camera health
│   ├── web/, backup/         production only: HTTPS web server, encrypted nightly backups
│   ├── vision/               [2]-[10] light, YOLO people, tracking, faces, embed, match, entry/exit
│   └── marking/              [11] IN/OUT log per day and session (after each session)
├── api/                      FastAPI: sign-in, accounts, faculty, schedule, permissions events, alerts, live view; serves the dashboard
├── tests/                    backend, database, vision and browser tests
├── web/                      the dashboard: plain HTML and JavaScript, no build step except the styles
├── data/crops/               face crops (evidence), not committed
└── scripts/                  one-off tools (camera test, live view, enrol photos, try matching)
```

## Status
- **Backend, faces, gate crossings, events and alerts (Phases 1 to 4): built.** The limits under `faces:` in
  `config/settings.yaml` are starting values, and crossing accuracy has not been measured on a gate recording yet.
- **Dashboard (Phase 5): connected to the real backend.** There is no sample data left.
- **Production setup (Phase 6): built.** Web server with HTTPS, separated networks, backups and restore.
- The real camera has not been connected yet (Phase 7).
- `services/marking/`: skeleton only, not used for faculty movement.
  Phases are in `docs/build-specification.md` section 19.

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

## Test the backend
```
docker compose run --rm --build tests
docker compose run --rm --build vision-tests
```
The tests use their own database (`attendance_test`) and never touch the real one. The browser tests in `tests/web`
need Chromium and are run by hand; the first lines of `tests/web/test_pages.py` say how.
`python tests/end_to_end/production.py` starts a second, empty production system beside the real one, stops it without
warning in the middle of storing crossings, loses its data, restores a backup and then deletes it all again.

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
| Live view | Camera picture with boxes and names; administrators draw the gate line | Viewer |
| Attendance log | First in and last out per person, every crossing of a day, CSV export | Viewer |
| Sessions | Each stay with its breaks | Viewer |
| Alerts & reviews | Alerts, crossings to review, and decisions about them | Approver |
| Directory & enrol | Faculty records, face enrolment and deletion | Viewer; changes: Administrator |
| Recognition | Face pictures and match scores; unidentified ones for approvers only | Viewer |
| Permissions | Requests, approvals and history | Approver |
| Cameras, Camera health | Connection, test, minute-by-minute history | Viewer; test: Administrator |
| Settings | Timetable, special days, accounts, values from `config/settings.yaml` | Viewer; changes: Administrator |

All data goes through `web/js/api.js`; no page names a backend address. The backend checks the role on every request.
Times are the college's, whatever the computer is set to. Pages refresh by themselves every 3 to 10 seconds.
Fonts, styles and the HLS player are stored in `web/vendor`; `web/vendor/tailwind.config.js` says how to build the styles
again after using a new Tailwind class.

The dashboard records **times only**: no attendance percentage, no present, absent or late. "Not seen" is never shown
as absent. People who are not registered are only counted.

## Still open (architecture §13)
- Snapshot only, or a short clip too, per entry/exit event?
- Which camera controls (ONVIF) the dashboard needs, and who may use them. Not built.
- The marking rules, if attendance outcomes come back into scope.
- YOLO model size for CPU-only running.

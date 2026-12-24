-- Camera attendance prototype: first-cut schema (architecture §6, §8, §12).
-- Postgres 16 + pgvector. Loaded automatically by docker-compose on first start.

CREATE EXTENSION IF NOT EXISTS vector;

-- ---------- people and the face gallery ----------
CREATE TABLE person (
  id            bigserial PRIMARY KEY,
  name          text        NOT NULL,
  role          text        NOT NULL CHECK (role IN ('student', 'teacher')),
  consent_given boolean     NOT NULL DEFAULT false,
  consent_at    timestamptz,
  active        boolean     NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE face_template (
  id          bigserial PRIMARY KEY,
  person_id   bigint      NOT NULL REFERENCES person(id) ON DELETE CASCADE,
  embedding   vector(512) NOT NULL,          -- ArcFace w600k_r50
  source      text        NOT NULL CHECK (source IN ('upload', 'camera')),
  light       text        CHECK (light IN ('BRIGHT', 'DIM', 'DARK')),
  face_px     int,
  sharpness   real,
  crop_path   text,                          -- file under data/, never the image itself
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX face_template_person_idx ON face_template(person_id);
-- Exact search is fine at prototype scale; add an HNSW index only if the gallery grows large.

-- ---------- rooms, cameras, groups, sessions ----------
CREATE TABLE room (
  id    bigserial PRIMARY KEY,
  name  text NOT NULL UNIQUE
);

CREATE TABLE camera (
  id         bigserial PRIMARY KEY,
  room_id    bigint NOT NULL REFERENCES room(id),
  name       text   NOT NULL,
  brand      text,
  width      int,
  height     int,
  fps        int,
  -- the RTSP URL and passwords live in .env, never in the database (PRD §12)
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE grp (
  id    bigserial PRIMARY KEY,
  name  text NOT NULL UNIQUE                 -- e.g. CSE-A
);

CREATE TABLE grp_member (
  grp_id    bigint NOT NULL REFERENCES grp(id) ON DELETE CASCADE,
  person_id bigint NOT NULL REFERENCES person(id) ON DELETE CASCADE,
  PRIMARY KEY (grp_id, person_id)
);

CREATE TABLE session (
  id          bigserial PRIMARY KEY,
  title       text        NOT NULL,
  grp_id      bigint      NOT NULL REFERENCES grp(id),
  room_id     bigint      NOT NULL REFERENCES room(id),
  teacher_id  bigint      REFERENCES person(id),
  starts_at   timestamptz NOT NULL,
  ends_at     timestamptz NOT NULL,
  CHECK (ends_at > starts_at)
);
CREATE INDEX session_room_time_idx ON session(room_id, starts_at);

-- ---------- capture side (stages 1-10) ----------
CREATE TABLE camera_health (
  camera_id   bigint      NOT NULL REFERENCES camera(id),
  minute      timestamptz NOT NULL,           -- truncated to the minute, server time
  status      text        NOT NULL CHECK (status IN ('ok', 'fault', 'dark')),
  light       text        CHECK (light IN ('BRIGHT', 'DIM', 'DARK')),
  frames_ok   int         NOT NULL DEFAULT 0,
  frames_bad  int         NOT NULL DEFAULT 0,
  PRIMARY KEY (camera_id, minute)
);

CREATE TABLE sighting (
  id          bigserial PRIMARY KEY,
  camera_id   bigint      NOT NULL REFERENCES camera(id),
  ts          timestamptz NOT NULL,
  track_id    int         NOT NULL,
  person_id   bigint      REFERENCES person(id),   -- NULL = unknown (a valid answer, PRD P1)
  score       real        NOT NULL,              -- best cosine similarity, kept as evidence
  light       text        NOT NULL CHECK (light IN ('BRIGHT', 'DIM', 'DARK')),
  face_px     int,
  sharpness   real,
  crop_path   text
);
CREATE INDEX sighting_ts_idx ON sighting(camera_id, ts);
CREATE INDEX sighting_person_idx ON sighting(person_id, ts);

-- Entry / exit events (§12). Only the moments people come in or go out.
CREATE TABLE movement_event (
  id            bigserial PRIMARY KEY,
  camera_id     bigint      NOT NULL REFERENCES camera(id),
  ts            timestamptz NOT NULL,
  direction     text        NOT NULL CHECK (direction IN ('IN', 'OUT')),
  rule          text        NOT NULL CHECK (rule IN ('frame_edge', 'door_line')),
  track_id      int         NOT NULL,
  person_id     bigint      REFERENCES person(id),
  score         real,
  light         text        NOT NULL CHECK (light IN ('BRIGHT', 'DIM', 'DARK')),
  snapshot_path text,
  clip_path     text,                          -- optional, snapshot vs clip still open (§13)
  crop_path     text
);
CREATE INDEX movement_event_ts_idx ON movement_event(camera_id, ts);
CREATE INDEX movement_event_person_idx ON movement_event(person_id, ts);

-- ---------- marking side (stage 11) ----------
-- Out of scope after the §12 scope change (IN/OUT log only). Kept so the PRD rules can return.
CREATE TABLE mark (
  id          bigserial PRIMARY KEY,
  session_id  bigint NOT NULL REFERENCES session(id),
  person_id   bigint NOT NULL REFERENCES person(id),
  outcome     text   NOT NULL CHECK (outcome IN ('PRESENT', 'ABSENT', 'NOT_EVIDENCED', 'NEEDS_REVIEW')),
  windows_seen int,
  computed_at timestamptz NOT NULL DEFAULT now(),
  rules_version text,
  UNIQUE (session_id, person_id)
);

CREATE TABLE correction (
  id          bigserial PRIMARY KEY,
  mark_id     bigint NOT NULL REFERENCES mark(id),
  new_outcome text   NOT NULL CHECK (new_outcome IN ('PRESENT', 'ABSENT', 'NOT_EVIDENCED', 'NEEDS_REVIEW')),
  reason      text   NOT NULL,
  made_by     text   NOT NULL,
  made_at     timestamptz NOT NULL DEFAULT now()
);

-- A correction and its audit row are written in one transaction (PRD P6).
CREATE TABLE audit_log (
  id         bigserial PRIMARY KEY,
  at         timestamptz NOT NULL DEFAULT now(),
  actor      text NOT NULL,
  action     text NOT NULL,
  entity     text NOT NULL,
  entity_id  bigint,
  detail     jsonb
);

-- Settings changed from the dashboard (e.g. the door line). config/settings.yaml stays the default.
CREATE TABLE setting (
  key        text PRIMARY KEY,
  value      jsonb NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  updated_by text
);

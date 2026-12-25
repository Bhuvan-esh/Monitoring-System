-- 0001: extends db/schema.sql for faculty movement monitoring (build specification v1.1, section 9.3).
-- Applied by api/migrate.py, which wraps each migration in one transaction. Never edit an applied
-- migration: add a new file instead.


-- people and faces
alter table person add column faculty_id text unique, add column department text, add column designation text;
alter table person drop constraint person_role_check,
  add constraint person_role_check check (role in ('student','teacher','faculty')),
  add constraint faculty_has_id check (role <> 'faculty' or faculty_id is not null);
alter table face_template add column model_version text not null default 'unset';

-- camera
alter table camera add column location text, add column stream_status text not null default 'never_connected',
  add column last_connected_at timestamptz;

-- dashboard users
create table admin_user (
  id bigserial primary key, username text unique not null, password_hash text not null,
  role text not null check (role in ('admin','approver','viewer')),
  active boolean not null default true, created_at timestamptz not null default now());
-- one row per sign-in, so signing out or deactivating a user takes effect at once. Only a hash of the
-- cookie is stored.
create table user_session (
  token_hash bytea primary key, admin_user_id bigint not null references admin_user on delete cascade,
  created_at timestamptz not null default now(), expires_at timestamptz not null);
create index user_session_user_idx on user_session(admin_user_id);
alter table audit_log add column admin_user_id bigint references admin_user;

-- schedule. Times are college local time; one row per weekday, 0 = Monday.
create table working_hours (
  id bigserial primary key, day_of_week int not null unique check (day_of_week between 0 and 6),
  is_working_day boolean not null, start_time time, end_time time,
  check (not is_working_day or (start_time is not null and end_time is not null and end_time > start_time)));
create table break_schedule (
  id bigserial primary key, working_hours_id bigint not null references working_hours on delete cascade,
  break_start time not null, break_end time not null, check (break_end > break_start));
create table schedule_override (           -- holidays and special days
  day date primary key, is_working_day boolean not null, start_time time, end_time time, note text,
  check (not is_working_day or (start_time is not null and end_time is not null and end_time > start_time)));

-- approvals. person_id empty = everyone, allowed for emergencies only.
create table movement_permission (
  id bigserial primary key, person_id bigint references person,
  kind text not null check (kind in ('permission','leave','official_duty','emergency')),
  starts_at timestamptz not null, ends_at timestamptz not null, reason text,
  approval_status text not null default 'pending' check (approval_status in ('pending','approved','rejected','cancelled')),
  created_by bigint references admin_user, created_at timestamptz not null default now(),
  decided_by bigint references admin_user, decided_at timestamptz, decision_note text,
  check (ends_at > starts_at),
  check (person_id is not null or kind = 'emergency'),
  check (approval_status <> 'approved' or decided_by is not null));

-- time on campus, from entry to exit
create table movement_session (
  id bigserial primary key, person_id bigint not null references person,
  check_in_at timestamptz not null, check_out_at timestamptz,
  status text not null check (status in ('open','on_break','closed','needs_review')));
create unique index one_active_session on movement_session(person_id) where status in ('open','on_break');

-- events: the camera's record plus the current decision
alter table movement_event
  add column event_key text not null unique,
  add column recognised_person_id bigint references person,
  add column identity_result text not null check (identity_result in ('matched','not_registered','low_confidence','no_usable_face')),
  add column model_version text,
  add column event_type text check (event_type in ('CHECK_IN','CHECK_OUT','BREAK_EXIT','BREAK_RETURN','RESTRICTED_EXIT','AUTHORISED_EXIT')),
  add column verification_status text not null default 'auto' check (verification_status in ('auto','needs_review','confirmed','corrected','rejected')),
  add column session_id bigint references movement_session,
  add column permission_id bigint references movement_permission,
  add column returns_from_event_id bigint references movement_event,
  add constraint type_fits_direction check (event_type is null
    or (direction='IN' and event_type in ('CHECK_IN','BREAK_RETURN'))
    or (direction='OUT' and event_type in ('CHECK_OUT','BREAK_EXIT','RESTRICTED_EXIT','AUTHORISED_EXIT'))),
  add constraint typed_event_has_person check (event_type is null or person_id is not null);

-- the camera's record cannot be rewritten; only the decision columns can change
create function keep_camera_record() returns trigger language plpgsql as $$
begin
  if (new.event_key, new.camera_id, new.ts, new.direction, new.rule, new.track_id, new.score, new.light,
      new.recognised_person_id, new.identity_result, new.model_version)
     is distinct from
     (old.event_key, old.camera_id, old.ts, old.direction, old.rule, old.track_id, old.score, old.light,
      old.recognised_person_id, old.identity_result, old.model_version) then
    raise exception 'the camera record of event % cannot be changed', old.id;
  end if;
  return new;
end $$;
create trigger keep_camera_record before update on movement_event for each row execute function keep_camera_record();

create table alert (
  id bigserial primary key, person_id bigint references person, event_id bigint references movement_event,
  camera_id bigint references camera, session_id bigint references movement_session,
  alert_type text not null check (alert_type in ('restricted_exit','contradiction','late_break_return','open_at_day_end','camera_fault','camera_gap','late_message')),
  status text not null default 'open' check (status in ('open','resolved','dismissed')),
  created_at timestamptz not null default now(), resolved_by bigint references admin_user, resolved_at timestamptz, note text);
create index alert_open_idx on alert(created_at) where status = 'open';

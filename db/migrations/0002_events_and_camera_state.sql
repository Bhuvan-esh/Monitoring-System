-- 0002: what Phase 4 needs beyond 0001.

-- false for a crossing that arrived too late to change the person's session, until someone reviews it
alter table movement_event add column counts boolean not null default true;

-- the last report from the vision worker
alter table camera
  add column last_heartbeat_at timestamptz, add column status_detail text,
  add column outbox_waiting int not null default 0, add column outbox_failed int not null default 0;

alter table alert drop constraint alert_alert_type_check, add constraint alert_alert_type_check check (alert_type in
  ('restricted_exit','contradiction','late_break_return','open_at_day_end','camera_fault','camera_gap','late_message','crossing_refused'));
create index alert_event_idx on alert(event_id);
create index alert_session_idx on alert(session_id);
create index movement_session_person_idx on movement_session(person_id, check_in_at);

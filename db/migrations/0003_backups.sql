-- 0003: what the backup service (services/backup) did, so that the dashboard can show it and raise an alert.
create table backup_run (
  id bigserial primary key, at timestamptz not null default now(), ok boolean not null,
  name text, bytes bigint, detail text);
create index backup_run_at_idx on backup_run(at);

alter table alert drop constraint alert_alert_type_check, add constraint alert_alert_type_check check (alert_type in
  ('restricted_exit','contradiction','late_break_return','open_at_day_end','camera_fault','camera_gap','late_message','crossing_refused','backup_fault'));

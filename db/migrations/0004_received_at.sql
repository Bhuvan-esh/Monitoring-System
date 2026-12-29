-- 0004: when the backend stored a crossing, to measure how long it takes from the gate to the dashboard (spec 18.8).
alter table movement_event add column received_at timestamptz;          -- unknown for crossings from before this
alter table movement_event alter column received_at set default now();

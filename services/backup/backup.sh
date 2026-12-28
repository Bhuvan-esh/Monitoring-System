#!/bin/bash
# Encrypted backups of the database and the event pictures.
#
#   backup schedule       every day at BACKUP_TIME, and at once if the last one was missed (the service runs this)
#   backup now            one backup now
#   backup list           the backups there are
#   backup restore NAME   put one back; the backend must be stopped. The present database is kept under another name.
#
# A backup is a folder in /backups: database.gpg, pictures.gpg and counts.txt (rows per table, no personal data).
# Every new backup is decrypted and restored into a scratch database, and its rows are counted, before it counts as good.
# Nothing is written unencrypted outside the database. Without BACKUP_PASSWORD a backup cannot be opened by anyone.
set -Eeuo pipefail
umask 077
STORE=/backups
SCRATCH="${PGDATABASE}_backup_check"
LATE=$((36 * 3600))

say() { printf '{"time":"%s","service":"backup","message":"%s"}\n' "$(date -u +%FT%TZ)" "$(tr '"\\\n' "'/ " <<<"$1" | sed 's/ $//')"; }
fail() { say "$1"; exit 1; }
sql() { psql -XAtq -v ON_ERROR_STOP=1 "$@"; }
lock()   { gpg --batch --quiet --yes --pinentry-mode loopback --passphrase-fd 3 --symmetric --cipher-algo AES256 --compress-algo none -o "$1" 3<<<"$BACKUP_PASSWORD"; }
unlock() { gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 --decrypt "$1" 3<<<"$BACKUP_PASSWORD"; }

ROWS="select table_name || ' ' || (xpath('/row/n/text()', query_to_xml(format('select count(*) as n from public.%I', table_name), false, true, '')))[1]
      from information_schema.tables where table_schema = 'public' and table_type = 'BASE TABLE' order by table_name collate \"C\""

good() { find "$STORE" -mindepth 1 -maxdepth 1 -type d -name 'fpf-*Z' -printf '%f\n' | sort; }
made_at() { local n=${1#fpf-}; date -d "${n:0:4}-${n:4:2}-${n:6:2} ${n:9:2}:${n:11:2}:${n:13:2} UTC" +%s; }
newest() { local n; n=$(good | tail -1); if [ -n "$n" ]; then made_at "$n"; else echo 0; fi; }

make() {
    local name part snapshot size pictures
    name="fpf-$(date -u +%Y%m%dT%H%M%SZ)"; part="$STORE/$name.part"
    rm -rf "$STORE"/fpf-*.part          # left by an interrupted run
    mkdir "$part"

    # One connection holds a snapshot, so the rows counted are exactly the rows saved
    coproc HOLD { psql -XAtq -v ON_ERROR_STOP=1 2>&1; }
    local out=${HOLD[0]} in=${HOLD[1]} pid=$HOLD_PID line
    echo "begin isolation level repeatable read read only; select pg_export_snapshot();" >&"$in"
    read -r -t 60 snapshot <&"$out"
    [[ "$snapshot" =~ ^[0-9A-F-]+$ ]] || fail "The database does not answer: $snapshot"
    printf '%s;\nselect %s;\n' "$ROWS" "'end'" >&"$in"
    while read -r -t 600 line <&"$out" && [ "$line" != end ]; do echo "$line"; done > "$part/counts.txt"
    pg_dump --format=custom --no-owner --no-privileges --snapshot="$snapshot" | lock "$part/database.gpg"
    echo '\q' >&"$in"; wait "$pid" || true
    # After the database: every picture that an event names is already there
    tar -C /images --numeric-owner -cf - . | lock "$part/pictures.gpg"

    check "$part"
    sync
    mv "$part" "$STORE/$name"
    sync
    size=$(du -sb "$STORE/$name" | cut -f1)
    sql -v n="$name" -v b="$size" -v d="$MISSING" <<<"insert into backup_run (ok, name, bytes, detail) values (true, :'n', :b, nullif(:'d', ''));"
    say "Backup $name is complete and was restored as a check ($size bytes)"

    if [ -n "${BACKUP_KEEP_DAYS:-}" ]; then
        for old in $(good | head -n -1); do
            if [ $(($(date +%s) - $(made_at "$old"))) -gt $((BACKUP_KEEP_DAYS * 86400)) ]; then
                rm -r "${STORE:?}/$old"
                say "Deleted $old, older than $BACKUP_KEEP_DAYS days"
            fi
        done
    fi
}

load() {        # load FOLDER DATABASE: into a new database, and compare the rows
    sql -d postgres -c "create database \"$2\" template template0"
    unlock "$1/database.gpg" | pg_restore --exit-on-error --no-owner --no-privileges -d "$2"
    diff "$1/counts.txt" <(sql -d "$2" -c "$ROWS") >/dev/null || fail "The restored rows differ from $1/counts.txt"
    [ -s "$1/counts.txt" ]
}

check() {
    sql -d postgres -c "drop database if exists \"$SCRATCH\"" 2>/dev/null
    load "$1" "$SCRATCH"
    MISSING=$(comm -23 \
        <(sql -d "$SCRATCH" -c "select distinct unnest(array[snapshot_path, crop_path]) from movement_event" | sed '/^$/d' | LC_ALL=C sort) \
        <(unlock "$1/pictures.gpg" | tar -tf - | sed 's|^\./||' | LC_ALL=C sort) | wc -l)
    if [ "$MISSING" = 0 ]; then MISSING=""; else MISSING="$MISSING pictures were not there any more"; fi
    sql -d postgres -c "drop database \"$SCRATCH\""
}

attempt() {     # one backup; a failure is reported on the dashboard and tried again in an hour
    local log
    if log=$(backup now 2>&1); then
        echo "$log"
        return 0
    fi
    log=$(tail -3 <<<"$log" | tr '\n"\\' '   ' | cut -c1-500)
    say "The backup failed: $log"
    sql -v d="The backup failed: $log" <<<"insert into backup_run (ok, detail) values (false, :'d');" || true
    return 1
}

schedule() {
    trap 'exit 0' TERM INT
    [[ "$BACKUP_TIME" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || fail "BACKUP_TIME must look like 02:30"
    local due wait
    while true; do
        due=$(date -d "today $BACKUP_TIME" +%s)
        [ "$due" -le "$(date +%s)" ] || due=$(date -d "yesterday $BACKUP_TIME" +%s)
        wait=60
        if [ "$(newest)" -lt "$due" ]; then
            attempt & wait $! || wait=3600
        fi
        sleep "$wait" & wait $!
    done
}

restore() {
    local from="$STORE/$1" stamp old
    [ -d "$from" ] && [[ "$1" == fpf-*Z ]] || fail "There is no backup $1. See them with: backup list"
    [ "$(sql -d postgres -c "select count(*) from pg_stat_activity where datname = '$PGDATABASE'")" = 0 ] \
        || fail "The database is in use. Stop the backend, the vision worker and the backup service first."
    stamp=$(date -u +%Y%m%d%H%M%S); old="${PGDATABASE}_before_$stamp"
    sql -d postgres -c "drop database if exists \"${PGDATABASE}_restoring\"" 2>/dev/null
    load "$from" "${PGDATABASE}_restoring"
    # With the owner of the folder itself, or the backend could not save new pictures on a new computer
    unlock "$from/pictures.gpg" | tar -C /images --numeric-owner -xf -
    # Everybody signs in again
    sql -d "${PGDATABASE}_restoring" -c "delete from user_session" \
        -c "insert into audit_log (actor, action, entity, detail) values ('system', 'backup_restored', 'database', jsonb_build_object('backup', '$1'))"
    sql -d postgres -c "alter database \"$PGDATABASE\" rename to \"$old\"" -c "alter database \"${PGDATABASE}_restoring\" rename to \"$PGDATABASE\""
    say "Restored $1. The database from before is kept as $old"
}

if [ "${1:-}" != healthy ] && [ "${1:-}" != list ]; then
    [ "${#BACKUP_PASSWORD}" -ge 20 ] || fail "BACKUP_PASSWORD needs at least 20 characters"
    mkdir -p "$GNUPGHOME"
fi
case "${1:-}" in
    schedule) schedule ;;
    now)
        exec 9>/tmp/one-at-a-time; flock -n 9 || fail "A backup is already running"
        make ;;
    list) good ;;
    healthy) [ $(($(date +%s) - $(newest))) -le "$LATE" ] ;;
    restore) restore "${2:?Name the backup. See them with: backup list}" ;;
    *) sed -n '2,12p' "$0"; exit 1 ;;
esac

#!/usr/bin/env bash
# Restore a backup made by backup.sh into an EMPTY Docker Compose install.
#   restore.sh <backup folder>
#   restore.sh --check <backup folder>    only check that the backup is complete and undamaged
set -euo pipefail
export MSYS_NO_PATHCONV=1
check=
if [ "${1:-}" = --check ]; then check=1; shift; fi
in=${1:?usage: restore.sh [--check] <backup folder>}
[ -f "$in/SHA256SUMS" ] || { echo "$in is not a complete backup: SHA256SUMS is missing" >&2; exit 1; }
(cd "$in" && sha256sum -c --quiet SHA256SUMS)
[ ! -f "$in/INFO" ] || cat "$in/INFO"
if [ -n "$check" ]; then echo "backup is complete and undamaged: $in"; exit 0; fi

docker compose up -d --no-build --wait db
sql() { docker compose exec -T db psql -U ocr -d ocr_center -v ON_ERROR_STOP=1 -qAtc "$1" </dev/null | tr -d '\r'; }
if [ "$(sql "SELECT to_regclass('documents') IS NOT NULL")" = t ] && [ "$(sql 'SELECT count(*) FROM documents')" != 0 ]; then
  echo "this install already has documents; restore into an empty one" >&2
  exit 1
fi
docker compose stop app
# Files first: if this is interrupted, the database is still empty and the restore can be run again.
docker compose run --rm --no-deps -T --entrypoint tar app -C /data -xf - <"$in/files.tar"
# Empty tables of a newer version would block an older backup; the app adds what is missing when it starts.
sql 'DROP TABLE IF EXISTS result_history, correction_events, corrections, results, documents'
docker compose exec -T db pg_restore -U ocr -d ocr_center --clean --if-exists --single-transaction <"$in/db.dump"
docker compose up -d --no-build
echo "restored from $in"

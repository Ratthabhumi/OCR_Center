#!/usr/bin/env bash
# Restore a backup made by backup.sh into an EMPTY Docker Compose install.
#   restore.sh <backup folder>
set -euo pipefail
export MSYS_NO_PATHCONV=1
in=$1
(cd "$in" && sha256sum -c --quiet SHA256SUMS)
docker compose up -d --no-build --wait db
if [ "$(docker compose exec -T db psql -U ocr -d ocr_center -Atc "SELECT to_regclass('documents') IS NOT NULL")" = t ] &&
   [ "$(docker compose exec -T db psql -U ocr -d ocr_center -Atc 'SELECT count(*) FROM documents')" != 0 ]; then
  echo "this install already has documents; restore into an empty one" >&2
  exit 1
fi
docker compose stop app
docker compose exec -T db pg_restore -U ocr -d ocr_center --clean --if-exists --single-transaction <"$in/db.dump"
docker compose run --rm --no-deps -T --entrypoint tar app -C /data -xf - <"$in/files.tar"
docker compose up -d --no-build
echo "restored from $in"

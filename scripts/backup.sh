#!/usr/bin/env bash
# Back up a Docker Compose install into a new folder. Run it next to docker-compose.yml.
#   backup.sh <new folder>
# The app is stopped while copying, so the database and the files match.
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash on Windows would rewrite /data
out=$1
mkdir "$out"
trap 'docker compose start app >/dev/null' EXIT
docker compose stop app
docker compose exec -T db pg_dump -U ocr -d ocr_center -Fc >"$out/db.dump"
docker compose run --rm --no-deps -T --entrypoint tar app -C /data -cf - . >"$out/files.tar"
(cd "$out" && sha256sum db.dump files.tar >SHA256SUMS)
echo "backup written to $out (it contains your documents: store it somewhere private)"

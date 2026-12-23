#!/usr/bin/env bash
# Back up a Docker Compose install into a new folder. Run it next to docker-compose.yml.
#   backup.sh <new folder>
# The app is stopped while copying, so the database and the files match.
# Nothing is uploaded and no older backup is deleted. docs/operations.md has schedule examples.
set -euo pipefail
export MSYS_NO_PATHCONV=1  # Git Bash on Windows would rewrite /data
umask 077
out=${1:?usage: backup.sh <new folder>}
mkdir "$out"
finish() {
  code=$?
  docker compose start app >/dev/null || echo "WARNING: the app did not start again; run: docker compose up -d" >&2
  [ $code = 0 ] || echo "BACKUP FAILED: $out is incomplete, do not keep it" >&2
}
trap finish EXIT
version=$(docker compose run --rm --no-deps -T --entrypoint python app -c 'import ocr_center; print(ocr_center.__version__)' </dev/null | tr -d '\r')
docker compose stop app
docker compose exec -T db pg_dump -U ocr -d ocr_center -Fc </dev/null >"$out/db.dump"
documents=$(docker compose exec -T db psql -U ocr -d ocr_center -Atc 'SELECT count(*) FROM documents' </dev/null | tr -d '\r')
docker compose run --rm --no-deps -T --entrypoint tar app -C /data -cf - . </dev/null >"$out/files.tar"
# Read both back before calling this a backup.
docker compose exec -T db pg_restore -l <"$out/db.dump" | grep -q 'TABLE DATA public documents'
originals=$(tar -tf - <"$out/files.tar" | grep -c '/original\.' || true)
if [ "$originals" -lt "$documents" ]; then
  echo "WARNING: $documents documents but only $originals original files" >&2
fi
cat >"$out/INFO" <<INFO
created:    $(date -u +%Y-%m-%dT%H:%M:%SZ)
version:    $version
documents:  $documents
originals:  $originals
INFO
(cd "$out" && sha256sum INFO db.dump files.tar >SHA256SUMS)
echo "backup written to $(cd "$out" && pwd)"
cat "$out/INFO"
echo "It holds your documents unencrypted and not your .env file. Store it somewhere private."

#!/usr/bin/env bash
# Upgrade an install of a released version to the local build, then restore that version's backup
# into an empty install. Uses and DELETES the Compose project named in COMPOSE_PROJECT_NAME.
#   COMPOSE_PROJECT_NAME=upgrade OCR_PORT=8300 scripts/check_upgrade.sh 0.1.0
set -euo pipefail
old=$1 base=http://localhost:${OCR_PORT:?} work=$(mktemp -d)
: "${COMPOSE_PROJECT_NAME:?set a project name of its own}"
[ -z "$(docker compose ps -aq)" ] || { echo "project $COMPOSE_PROJECT_NAME is in use" >&2; exit 1; }
get() { curl -fsS "$base/api/documents/$id$1"; }
field() { python3 -c 'import json,sys;print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }
healthy() { for _ in $(seq 60); do curl -fs "$base/health" >/dev/null && return; sleep 2; done; echo "not healthy" >&2; return 1; }
finished() { for _ in $(seq 60); do s=$(get /status | field status); [ "$s" = completed ] && return; [ "$s" = failed ] && break; sleep 2; done; echo "OCR: $s" >&2; return 1; }
verify() {
  healthy; finished
  [ "$(get /result.txt)" = "$text" ]
  [ "$(get /result | field final_text)" = "corrected by hand" ]
  curl -fsS -X POST "$base/api/documents/$id/reprocess" >/dev/null
  finished
  [ "$(get /result | field final_text)" = "corrected by hand" ]
  get /result/history | TEXT=$text python3 -c 'import json,os,sys; h=json.load(sys.stdin); assert len(h) == 1 and h[0]["result"]["pages"][0]["text"].strip() == os.environ["TEXT"].strip(), h'
  get /original | cmp - samples/invoice_scan.jpg
  get /searchable.pdf >"$work/searchable.pdf"
  [ "$(head -c5 "$work/searchable.pdf")" = %PDF- ]
}

OCR_VERSION=$old docker compose pull --quiet
OCR_VERSION=$old docker compose up -d --no-build
healthy
id=$(curl -fsS -F file=@samples/invoice_scan.jpg "$base/api/documents" | field id)
finished
text=$(get /result.txt)
curl -fsS -X PUT -H 'Content-Type: application/json' -d '{"text":"corrected by hand"}' "$base/api/documents/$id/pages/1/correction" >/dev/null
OCR_VERSION=$old scripts/backup.sh "$work/backup"

docker compose up -d --no-build
verify
echo "OK: $old upgraded in place"
docker compose down -v
docker compose up -d --no-build  # the new version has created its tables before the restore
healthy
scripts/restore.sh "$work/backup"
verify
echo "OK: backup of $old restored into this version"
docker compose down -v
rm -r "$work"

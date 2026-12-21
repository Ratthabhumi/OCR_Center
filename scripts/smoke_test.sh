#!/usr/bin/env bash
# Check a running Docker Compose install. Run it in the folder with docker-compose.yml.
#   smoke_test.sh <invoice_scan.jpg> [base URL]
set -euo pipefail
sample=$1 base=${2:-http://localhost:8000}
field() { python3 -c 'import json,sys;print(json.load(sys.stdin)[sys.argv[1]])' "$1"; }
healthy() { for _ in $(seq 60); do curl -fs "$base/health" >/dev/null && return; sleep 2; done; echo "not healthy" >&2; return 1; }

healthy
id=$(curl -fsS -F "file=@$sample" "$base/api/documents" | field id)
for _ in $(seq 60); do
  status=$(curl -fsS "$base/api/documents/$id/status" | field status)
  [ "$status" = completed ] && break
  [ "$status" = failed ] && { echo "OCR failed" >&2; exit 1; }
  sleep 2
done
text=$(curl -fsS "$base/api/documents/$id/result.txt")
grep -q "ใบแจ้งหนี้" <<<"$text" && grep -q "55,640.00" <<<"$text"
curl -fsS "$base/api/documents/$id/result.md" | grep -q "กรุงเทพมหานคร"
curl -fsS -X PUT -H 'Content-Type: application/json' -d '{"text":"corrected by hand"}' "$base/api/documents/$id/pages/1/correction" >/dev/null

docker compose down
docker compose up -d --no-build
healthy
[ "$(curl -fsS "$base/api/documents/$id/result" | field final_text)" = "corrected by hand" ]
[ "$(curl -fsS "$base/api/documents/$id/result.txt")" = "$text" ]
echo "OK: OCR, export, and correction and result kept after down/up"

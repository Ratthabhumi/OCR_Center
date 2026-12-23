# REST API

Base URL: `http://localhost:8000`. Machine-readable schema: `/openapi.json`;
interactive docs: `/docs`.

## Authentication

When `OCR_API_KEYS` is set, every `/api` request needs one of:

```
Authorization: Bearer <key>
X-API-Key: <key>
```

Each key belongs to one tenant. A document owned by another tenant returns
`404`, never `403`, so IDs cannot be probed. With no keys configured the service
runs in development mode (no auth, single tenant `dev`).

## Errors

All errors share one shape:

```json
{"error": {"code": "not_found", "message": "document not found"}}
```

Typical statuses: `400` text that cannot be stored, `401` missing or invalid key, `403` without API keys, a host name other than localhost, `404` unknown document,
`413` upload too large, `415` unsupported file type, `422` invalid request,
`429` rate limit reached.

## Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/documents` | Upload. Multipart `file`, optional `language` (default `auto`). Returns `202` with document metadata |
| `GET` | `/api/documents` | List documents (`limit`, `offset`) |
| `GET` | `/api/documents/search?q=` | Search extracted text and filenames |
| `GET` | `/api/documents/{id}` | Metadata: filename, type, size, SHA-256, status, engine, pages, timestamps, warnings |
| `GET` | `/api/documents/{id}/status` | Processing status |
| `GET` | `/api/documents/{id}/result` | `text`, `markdown` and `result` (structured JSON) from OCR, plus `corrections`, `pages` and `final_text` with corrections applied |
| `GET` | `/api/documents/{id}/result.md` | Markdown |
| `GET` | `/api/documents/{id}/result.txt` | Plain text |
| `GET` | `/api/documents/{id}/original` | Original file, byte-for-byte |
| `GET` | `/api/documents/{id}/searchable.pdf` | PDF with an OCR text layer (OCRmyPDF, cached) |
| `PUT` | `/api/documents/{id}/pages/{page}/correction` | Save a correction for one page. JSON body: `text`, optional `status` (`HUMAN_VERIFIED` or `NEEDS_SOURCE_VERIFICATION`). The OCR output is not changed |
| `DELETE` | `/api/documents/{id}/pages/{page}/correction` | Remove the correction |
| `GET` | `/api/documents/{id}/corrections/history` | Every correction saved or removed, oldest first: `page`, `action`, `text`, `status`, `created_at`, and the `machine_text` it applied to |
| `POST` | `/api/documents/{id}/reprocess` | Queue OCR again, optionally with another `language` |
| `DELETE` | `/api/documents/{id}` | Delete metadata, result and stored files |
| `GET` | `/health` | Database state, engine and version, installed languages, auth mode |

## Example session

```bash
BASE=http://localhost:8000
id=$(curl -s -F file=@samples/invoice_scan.jpg $BASE/api/documents | python3 -c 'import json,sys;print(json.load(sys.stdin)["id"])')

curl -s $BASE/api/documents/$id/status          # {"status": "processing", ...}
curl -s $BASE/api/documents/$id/result.txt      # once status is "completed"
curl -s "$BASE/api/documents/search?q=คลองเตย"
curl -s -o original.jpg $BASE/api/documents/$id/original
```

## Structured result

`GET /api/documents/{id}/result` returns `result` with one entry per page.
Each page records its `source` (`pdf-text-layer` or `ocr`), mean confidence,
any preprocessing applied, warnings, and `blocks` → `lines`. OCR pages carry a
bounding box (`[x0, y0, x1, y1]` in rendered-page pixels) and confidence for
every block and line; text-layer pages carry `null` boxes. The result also
records the source file's SHA-256 so it can be traced back to the original.

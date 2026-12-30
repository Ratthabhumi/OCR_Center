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

| Status | When |
|---|---|
| `400` | Empty file, unknown language, or text that cannot be stored |
| `401` | API keys are set and the key is missing or wrong |
| `403` | No API keys are set and the request uses a host name other than localhost. In the demo, a feature that is turned off |
| `404` | Unknown document or page, or a document of another tenant |
| `409` | `not_ready`: the document has no result yet, or reading it failed. `busy`: it is being read, so it cannot be queued again. Check `/status` |
| `413` | Upload too large |
| `415` | Unsupported file type |
| `422` | Invalid request, or a page or searchable PDF that cannot be made from this file |
| `429` | Rate limit reached |

## Endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/documents` | Upload. Multipart `file`, optional `language` (default `auto`). Returns `202` with document metadata |
| `GET` | `/api/documents` | List documents, newest first. `limit`, `offset`, and optional filters: `status` (`uploaded`, `processing`, `completed`, `failed`, `needs_review`, `unverified`, `verified`), `kind` (`pdf`, `image`), `sha256` |
| `GET` | `/api/documents/summary` | How many documents are in each state |
| `GET` | `/api/documents/search?q=` | Search extracted text, corrections and filenames. Takes the same `status` and `kind` filters |
| `GET` | `/api/documents/{id}` | Metadata: filename, type, size, SHA-256, status, engine, pages, timestamps, warnings |
| `GET` | `/api/documents/{id}/status` | Processing status |
| `GET` | `/api/documents/{id}/result` | `text`, `markdown` and `result` (structured JSON) from OCR, plus `corrections`, `pages` and `final_text` with corrections applied |
| `GET` | `/api/documents/{id}/result.md` | Markdown |
| `GET` | `/api/documents/{id}/result.txt` | Plain text |
| `GET` | `/api/documents/{id}/original` | Original file, byte-for-byte |
| `GET` | `/api/documents/{id}/pages/{page}/image` | One page of the original as a JPEG preview, at most 2000 pixels on its longer side |
| `GET` | `/api/documents/{id}/searchable.pdf` | The original pages with the current text, corrections included, as an invisible layer. `422` when the file is protected or damaged |
| `PUT` | `/api/documents/{id}/pages/{page}/correction` | Save a correction for one page. JSON body: `text`, optional `status` (`HUMAN_VERIFIED` or `NEEDS_SOURCE_VERIFICATION`). The OCR output is not changed |
| `DELETE` | `/api/documents/{id}/pages/{page}/correction` | Remove the correction |
| `GET` | `/api/documents/{id}/corrections/history` | Every correction saved or removed, oldest first: `page`, `action`, `text`, `status`, `created_at`, and the `machine_text` it applied to |
| `POST` | `/api/documents/{id}/reprocess` | Queue OCR again, optionally with another `language`. Corrections stay. If it fails, the earlier result stays and `error` says why |
| `GET` | `/api/documents/{id}/result/history` | The OCR results that reprocessing replaced, oldest first: `version`, `engine`, `language`, `created_at`, `replaced_at` and the full `result` |
| `DELETE` | `/api/documents/{id}` | Delete metadata, result and stored files |
| `GET` | `/health` | Version, database state, selected engine, `fallback_engine` if there is one, installed languages, auth mode |

A completed document has a `review` field. `needs_review`: a page was flagged, or has an OCR warning
that no person has checked. `verified`: a person checked every page. `unverified`: anything else.

A block has a `type`: `text`, or `chart` for the words and axis numbers printed on a chart. With `OCR_FORMULAS`, a formula
stands in the text as LaTeX between `$` signs, and its line lists it in `formulas`.

With `OCR_SECOND_READ`, a page can have the warning `openthai left out 2; added from tesseract: 1, 2`. Its `engine` stays `openthai`.
`/health` shows the setting as `second_read`.

`engine` and `engine_version` of a document name what really read it, not what is selected: `openthai + tesseract`
when some pages went to the fallback, `pdf-text-layer` with no version when no page needed OCR. Results stored
before this was added name the selected engine; their pages are right.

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

The structure is that of the page: where each line is and how sure the engine was. It does not say
what a line means, so there are no fields such as invoice number or total.

`GET /api/documents/{id}/result` returns `result` with one entry per page.
Each page records its `source` (`pdf-text-layer` or `ocr`), the `engine` and `engine_version` that read it
(`null` for a text layer), mean confidence,
any preprocessing applied, warnings, and `blocks` → `lines`. OCR pages carry a
bounding box (`[x0, y0, x1, y1]` in rendered-page pixels) and confidence for
every block and line; text-layer pages carry `null` boxes. The result also
records the source file's SHA-256 so it can be traced back to the original.

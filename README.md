# OCR_Center

Universal document intelligence service: upload a PDF or image, get Thai/English
text, Markdown and structured JSON back, keep the original, and find it again
later. People use the web UI, programs use the REST API, AI assistants use MCP.
All three go through the same service layer and the same storage.

Status: **MVP (Milestone A) and most of Release 1 are implemented and verified.**
See [docs/VERIFICATION.md](docs/VERIFICATION.md) for the runtime evidence and
[What is not done](#what-is-not-done) for the gaps.

## Quick start

### Docker Compose

```bash
docker compose up -d --build
open http://localhost:8000          # web UI
open http://localhost:8000/docs     # OpenAPI / Swagger
```

Postgres data and stored files live in the `pgdata` and `files` volumes, so
`docker compose down && docker compose up -d` keeps everything. The port is bound
to `127.0.0.1` because development mode has no authentication.

### Without Docker (Ubuntu/Debian)

```bash
sudo apt-get install tesseract-ocr tesseract-ocr-tha tesseract-ocr-eng
python -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]'
createdb ocr_center                                   # PostgreSQL 14+
export OCR_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/ocr_center
ocr-center --port 8000
```

Configuration is by environment variables (see [.env.example](.env.example)).

## How it works

```
upload ─► validate (magic bytes, size, language) ─► SHA-256 ─► store original ─► row 'uploaded'
                                                                                     │
background worker (Postgres queue, SKIP LOCKED) ◄────────────────────────────────────┘
   per page: PDF text layer OK? ── yes ─► use it
                                └─ no ──► render 300 dpi ─► denoise/upscale if needed ─► Tesseract tha+eng
   ─► text + Markdown + JSON (pages, blocks, lines, confidence, boxes, warnings) ─► 'completed' / 'failed'
```

* **One process**: FastAPI app + in-process worker thread(s) + MCP endpoint. The job
  queue is the `documents.status` column, so queued jobs survive restarts; jobs that
  were mid-processing when the process died are requeued on start. Crashes are
  retried up to `OCR_MAX_ATTEMPTS`; corrupt files fail at once. The original file is
  never modified.
* **Large PDFs**: pages are rendered and OCR'd one at a time. A 40-page scan ran with
  a 152 MB peak RSS. Limits: `OCR_MAX_UPLOAD_MB` (50), `OCR_MAX_PAGES` (300).
* **Search**: PostgreSQL `pg_trgm` substring search over text with whitespace
  removed. Thai has no spaces between words and OCR inserts them inconsistently,
  so `to_tsvector` full-text search does not work for Thai; trigram substring
  search does. No vector database.
* **Storage**: originals under `OCR_DATA_DIR/files/<tenant>/<document id>/`. The
  `Storage` protocol in `ocr_center/storage.py` is the seam for S3-compatible storage.

## OCR engine choice

**Tesseract 5 (`tha+eng`)**, plus the PDF's own text layer when it is usable, plus
**OCRmyPDF** to build searchable PDFs on request.

* Thai quality on our test set (noisy rotated scan, low-res photo, clean render,
  scanned PDF): character error rate 0–3.3 %, mean confidence 90–95. Fixes we
  added on top: Thai text is taken from Tesseract's text renderer (its TSV output
  splits Thai into glyph clusters), SARA AM is re-composed (`ํา` → `ำ`), noisy
  scans get a median filter and small images are upscaled (CER on the noisy scan
  went from 10.6 % to 0 %).
* Many Thai PDFs have a corrupted text layer (marks re-ordered, private-use
  glyphs). We detect that per page and OCR the page instead, with a warning.
* PaddleOCR was measured on the same synthetic Thai invoices (PP-OCRv5 Thai
  recognition model, CPU, MKLDNN off, input capped at 1280 px to fit memory):
  CER 63-70 % against Tesseract's 0-3 %, and 4-8 s per page against ~1 s. Thai
  came out as mostly Latin-looking garbage. The cap and CPU-only setup may have
  hurt it, so this is a measurement of this setup on synthetic documents, not a
  verdict on PaddleOCR; re-test on real documents before revisiting. It also
  needs Paddle 3.3 with MKLDNN disabled (oneDNN crashes) and a large dependency
  tree. Docling was not evaluated. The engine is behind
  `ocr_center/engines/__init__.py:OCREngine`, so another engine is one module.
* Not supported yet: table structure recognition (tables come out as aligned text
  lines), handwriting.

## REST API

All endpoints take `Authorization: Bearer <key>` (or `X-API-Key`) unless running
in development mode. Errors are `{"error": {"code", "message"}}` with the usual
HTTP status codes. Full schema at `/docs`.

| Method | Path | |
|---|---|---|
| POST | `/api/documents` | multipart `file`, optional `language` (default `tha+eng`). 202 + metadata |
| GET | `/api/documents` | list (`limit`, `offset`) |
| GET | `/api/documents/search?q=` | search text and filenames |
| GET | `/api/documents/{id}` | metadata (filename, type, size, SHA-256, status, engine, pages, timestamps, warnings) |
| GET | `/api/documents/{id}/status` | processing status |
| GET | `/api/documents/{id}/result` | `text`, `markdown`, `result` (structured JSON) |
| GET | `/api/documents/{id}/result.md`, `/result.txt` | Markdown / plain text |
| GET | `/api/documents/{id}/original` | the original file, byte-for-byte |
| GET | `/api/documents/{id}/searchable.pdf` | PDF with OCR text layer (OCRmyPDF, cached) |
| POST | `/api/documents/{id}/reprocess` | queue OCR again (optionally another `language`) |
| DELETE | `/api/documents/{id}` | delete metadata, result and files |
| GET | `/health` | engine, languages, auth mode |

```bash
curl -F file=@invoice.pdf http://localhost:8000/api/documents
curl http://localhost:8000/api/documents/<id>/result.md
```

## MCP

Tools: `document_upload`, `document_get`, `document_ocr` (text / markdown / json),
`document_search`, `document_status`, `document_list`, `document_delete`.

**Streamable HTTP** (served by the main app at `/mcp`):

```bash
claude mcp add --transport http ocr-center http://localhost:8000/mcp
# with auth enabled:
claude mcp add --transport http ocr-center http://localhost:8000/mcp --header "Authorization: Bearer <key>"
```

Cursor / other clients: add a remote MCP server with URL `http://localhost:8000/mcp`
and, when auth is on, the `Authorization` header. Over HTTP, files are sent as
`content_base64`. To serve `/mcp` under a public host name, list it in
`OCR_ALLOWED_HOSTS` (DNS-rebinding protection).

**stdio** (the client launches the process; same database and files):

```bash
claude mcp add --transport stdio \
  --env OCR_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/ocr_center \
  --env OCR_DATA_DIR=/path/to/OCR_Center/data \
  ocr-center -- /path/to/OCR_Center/.venv/bin/ocr-center-mcp
```

Over stdio `document_upload` also accepts a local `path`. Set `OCR_MCP_WORKER=0`
if the web app is running too (its worker will process the uploads).

ChatGPT connectors need a public HTTPS MCP URL and OAuth; that is not built yet
(see below).

## Auth and tenants

`OCR_API_KEYS="key1:tenantA,key2:tenantB"` turns on API-key auth. Every query is
filtered by the caller's tenant in SQL and files are stored per tenant; another
tenant's document IDs return 404 (tested over REST and MCP). With no keys set the
service runs in **development mode**: no auth, one tenant `dev`. Do not expose it.

## Tests and verification

```bash
pytest -q                          # 17 tests, real PostgreSQL + real Tesseract
python scripts/verify_e2e.py       # starts the real service, writes docs/VERIFICATION.md
python scripts/make_samples.py     # regenerates samples/ (needs fonts-thai-tlwg)
```

Both run in CI (`.github/workflows/ci.yml`), plus a Docker Compose smoke test.
The tests need a PostgreSQL reachable at `OCR_TEST_ADMIN_URL`
(default `postgresql://postgres@127.0.0.1:5432/postgres`).

The sample documents are **synthetic** (rendered with Thai fonts, then degraded).
They are not a substitute for real scans: accuracy on real customer documents has
not been measured yet.

## What is not done

Before calling Release 1 complete:

* Measure accuracy on a set of real Thai documents (invoices, ID-style forms,
  government letters, phone photos) and re-check PaddleOCR against Tesseract on them.
* Table structure extraction.
* Docker image built and smoke-tested only in CI, not on a developer machine yet.

Before a public release (Milestone C):

* User accounts / OAuth (needed for ChatGPT connectors); key management instead of
  keys in an environment variable; per-tenant rate limits and quotas.
* HTTPS termination and deployment config (reverse proxy), secrets management.
* Monitoring/metrics, structured logs, alerting.
* Backup and restore procedure for PostgreSQL and the file volume (tested).
* Virus scanning of uploads; retention policy.
* Licence review of the dependency tree (key ones: Tesseract Apache-2.0,
  OCRmyPDF MPL-2.0, PDFium BSD, psycopg LGPL-3.0, FastAPI MIT, MCP SDK MIT).

## Layout

```
ocr_center/
  api.py            FastAPI app: REST, web UI, /mcp mount
  service.py        all business logic (tenant-scoped)
  pipeline.py       per-page text-layer check, preprocessing, OCR, Markdown/JSON
  engines/          OCR engine adapters (tesseract.py)
  worker.py         background worker on the Postgres queue
  mcp_server.py     MCP tools (wrappers over service.py) + stdio entry point
  storage.py        file storage (local; S3 seam)
  schema.sql        database schema
  static/index.html web UI
```

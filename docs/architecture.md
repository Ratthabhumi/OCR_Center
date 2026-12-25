# Architecture

![Architecture](assets/architecture.svg)

## Components

| Component | File | Responsibility |
|---|---|---|
| Web UI | `ocr_center/static/` | Plain JavaScript modules, no build step. `app.css` holds the design system, `js/ui.js` the shared parts, `js/views/` one file per screen |
| HTTP app | `ocr_center/api.py` | FastAPI routes for REST and the web UI; mounts MCP at `/mcp`; maps errors to `{"error": {"code", "message"}}` |
| Auth | `ocr_center/auth.py` | Resolves the API key to a tenant. No keys configured = development mode, tenant `dev` |
| Service layer | `ocr_center/service.py` | All business logic. Every method takes a tenant and every query filters on it |
| Worker | `ocr_center/worker.py` | Claims queued documents with `FOR UPDATE SKIP LOCKED`, runs the pipeline, records results or errors |
| Pipeline | `ocr_center/pipeline.py` | Per page: text-layer check, render, preprocess, OCR, build text / Markdown / JSON |
| Engines | `ocr_center/engines/` | `OCREngine` interface with two implementations, `tesseract.py` and `openthai.py`. `formulas.py` finds formulas and charts for OpenThai and reads the formulas |
| Searchable PDF | `ocr_center/searchable.py` | Puts the stored text, corrections applied, behind the original pages |
| Storage | `ocr_center/storage.py` | `Storage` protocol; local filesystem implementation under `OCR_DATA_DIR/files/<tenant>/<id>/` |
| MCP | `ocr_center/mcp_server.py` | Seven tools that wrap the service layer; Streamable HTTP and stdio entry point |
| Schema | `ocr_center/schema.sql` | Idempotent schema applied at startup |

## Data model

- `documents`: one row per upload. Metadata (filename, MIME type, size, SHA-256,
  language), processing state (`uploaded` → `processing` → `completed` / `failed`),
  engine and version, attempts, error, warnings, timestamps. Indexed by
  `(tenant_id, created_at)`, by queue order, and by `(tenant_id, sha256)`.
- `results`: one row per completed document: `text`, `markdown`, `result`
  (JSONB), and `search_text` (lower-cased, whitespace removed) with a `pg_trgm`
  GIN index. Deleted with its document (`ON DELETE CASCADE`).
- `result_history`: OCR results that a later reading replaced. The old row is copied in the
  transaction that stores the new one.
- `corrections`: the text a person saved for a page. `correction_events` is the append-only log of
  every save and removal, with the OCR text it applied to.

## Design decisions and trade-offs

**PostgreSQL as the job queue.** The `documents.status` column is the queue.
Workers claim rows with `SKIP LOCKED`, so several worker threads can share
it safely. Jobs survive restarts, and rows left in `processing` by a crash are
requeued at startup. Trade-off: throughput is bounded by one database, which is
far above what CPU-bound OCR needs at this scale. Avoids running Redis/Celery.

**One process.** Web, REST, MCP and workers share one process and one
connection pool. Simple to deploy and debug. Run one app container only: at startup
it queues every unfinished document again, including one that another copy is still reading, and files and
the rate limit are local to it. For more throughput, raise `OCR_WORKERS`.

**Trigram search instead of full-text search.** Thai is written without spaces
between words, and OCR inserts spaces inconsistently. `to_tsvector` needs word
boundaries, so it fails on Thai. Searching a whitespace-stripped copy with
`pg_trgm` gives substring matching that works for both Thai and English without
a Thai word segmenter or a vector database.

**Text layer first, OCR second.** A digital PDF's own text is exact and fast,
so it is used when valid. Many Thai PDFs embed broken text (re-ordered marks,
private-use glyphs); the pipeline detects that per page and falls back to OCR,
recording a warning so users know which source each page came from.

**Thai-specific Tesseract handling.** Tesseract's TSV output splits Thai into
glyph clusters, so line text comes from the text renderer while TSV is used for
geometry and confidence. SARA AM written as two code points (`ํา`) is
recomposed to `ำ`.

**Originals are immutable.** The uploaded bytes are stored once and never
modified. Their SHA-256 is stored and echoed in every structured result, so any
output can be traced back to the exact source file.

**The searchable PDF is written, not recognised.** It uses the lines and boxes of the stored result, so
it says what the web page says. OCRmyPDF was used before; it can only add what an engine reads at that
moment, which left out corrections and ignored the selected engine.

**Engine behind an interface.** Engine choice should follow measured accuracy
on real documents, so the engine is isolated behind `OCREngine`. The local pilot uses OpenThai OCR Text, which falls back to
Tesseract page by page. Without settings the app uses Tesseract, because that needs no model. Each page of a
result names the engine that read it, and the document names all of them.

**A second read fills gaps.** OpenThai can miss a short number that stands alone, such as the quantity in a table row.
With `OCR_SECOND_READ`, Tesseract reads the page too, and `engines/pair.py` adds a number or an English word only where
OpenThai read nothing inside one of its own lines. OpenThai's text is never replaced: where the two disagree, OpenThai
made fewer errors. The page lists what was added as a warning, so it lands on the "To check" list.

**Formulas are read first, then hidden.** With `OCR_FORMULAS`, one model finds formulas and charts and another writes
each formula as LaTeX. The formula is painted over before OpenThai reads the page, so it does not come out twice, and is
then put back into its line. A reading that is incomplete, unsure or plain words is dropped, and OpenThai reads that
spot. Words inside a chart become a block of type `chart`, with the numbers of each axis on a line of their own.

## Deployment

`docker-compose.yml` runs two containers: `app` (this service, with Tesseract
installed, and OpenThai when built with the pilot settings) and `db` (`postgres:16`). Volumes `pgdata` and `files`
hold all state. The app port is bound to `127.0.0.1` because the default
configuration has no authentication.

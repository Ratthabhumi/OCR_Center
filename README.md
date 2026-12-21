<p align="center">
  <img src="docs/assets/social-preview.png" alt="OCR_Center: Thai/English document intelligence" width="720">
</p>

<h1 align="center">OCR_Center</h1>

<p align="center">
  <strong>Universal document intelligence platform for image and PDF OCR, structured extraction, REST API, and MCP integration.</strong>
</p>

<p align="center">
  <a href="https://github.com/Ratthabhumi/OCR_Center/actions/workflows/ci.yml"><img src="https://github.com/Ratthabhumi/OCR_Center/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/status-MVP%20%C2%B7%20pre--release-f59e0b" alt="Status: MVP, pre-release">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/OCR-Tesseract%205%20tha%2Beng-22d3ee" alt="OCR: Tesseract 5">
  <img src="https://img.shields.io/badge/database-PostgreSQL%2016-336791" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/license-proprietary-64748b" alt="License: proprietary">
</p>

---

OCR_Center is a general-purpose image and document intelligence service. It
turns images (screenshots, photographed slides, chat and social media captures,
charts, infographics) and PDFs (digital or scanned) into text, Markdown and
structured JSON that people, programs and AI assistants can all use. A document
is uploaded once, the original is kept byte-for-byte, and the result can be
searched and retrieved later through a **web UI**, a **REST API** or **MCP**.
All three go through the same tenant-scoped service layer and the same database.

```
Image / PDF → OCR → structured result (pages, blocks, lines, boxes, confidence) → storage → search and retrieval
```

Thai and English are the primary languages. Thai has no spaces between words,
uses stacked vowel and tone marks, and often arrives in PDFs whose embedded text
layer is corrupted; those problems are handled explicitly. Business documents
(invoices, receipts, forms, contracts) are one supported input type, not the
product's focus.

> **Status:** working software for private use. I have tested it end to end on
> synthetic files, measured OCR on 30 real phone screenshots
> ([docs/benchmark.md](docs/benchmark.md)), and run it in Docker Compose on my own
> machine. It is **not** ready for public deployment: HTTPS, key management, a
> tested backup and restore, and monitoring are still missing
> (see [Security model](#security-model) and [Known limitations](#known-limitations)).

## Contents

[Screenshots](#screenshots) ·
[Capabilities](#core-capabilities) ·
[Architecture](#architecture) ·
[Tech stack](#technology-stack) ·
[Workflow](#ocr-processing-workflow) ·
[REST API](#rest-api) ·
[MCP](#mcp-integration) ·
[Quick start](#quick-start) ·
[Configuration](#configuration) ·
[Testing](#testing-and-verification) ·
[Security](#security-model) ·
[Limitations](#known-limitations) ·
[Roadmap](#roadmap) ·
[Ownership](#project-ownership-and-credits)

## Screenshots

Captured from the running application with the bundled synthetic sample files (a noisy Thai/English scan is shown; the same pipeline handles screenshots and photos).

| Document list and OCR text | Lines with per-line confidence |
|---|---|
| ![OCR result for a noisy, rotated Thai/English scan](docs/screenshots/ocr-result-text.png) | ![Per-page lines with confidence scores](docs/screenshots/ocr-lines-confidence.png) |
| **Structured JSON output** | **Thai search across stored documents** |
| ![Structured JSON with pages, blocks, lines and bounding boxes](docs/screenshots/ocr-structured-json.png) | ![Search results for the Thai query กรุงเทพ](docs/screenshots/search-thai.png) |

## Core capabilities

Everything in this table is implemented and covered by automated tests or the
end-to-end verification run.

| Capability | Details |
|---|---|
| Thai + English OCR | Tesseract 5 `tha+eng`, with Thai-specific fixes (SARA AM recomposition, text taken from the text renderer because TSV splits Thai glyph clusters) |
| Image and PDF input | JPG/JPEG, PNG, WEBP, TIFF, BMP and PDF (digital or scanned); type checked by magic bytes, not extension |
| Text layer reuse | Digital PDFs use their own text layer; corrupted Thai text layers are detected per page and re-OCR'd with a warning |
| Image preprocessing | Median denoise for noisy scans, upscaling for low-resolution photos. If a page comes back empty or with very low confidence it is retried once on a 2x upscale, and the retry is kept only if it is better (recorded as a warning). Not built: deskew, perspective correction, screen cropping |
| Language selection | `auto` is the default: each image is read as `tha+eng`, and if almost no Thai letters are found it is also read as `eng` and the better result is kept. The language and the reason are stored per page and shown in the UI. A fixed language can still be chosen per upload |
| Quality status | Each document ends as `completed`, `completed_no_text`, `completed_with_warnings` or `failed`, with warnings (low confidence, empty page, retry, corrupted text layer) shown in the UI and API |
| Human corrections | A person can correct the text of any page in the web UI or over REST. The correction is stored in its own table; machine output is never overwritten. Pages are labelled `OCR_DERIVED`, `HUMAN_VERIFIED` or `NEEDS_SOURCE_VERIFICATION`, corrections are searchable and survive restarts |
| Batch intake | `scripts/ocr_intake.py SOURCE --out DIR` scans a folder, validates images, hashes them, submits through the REST API only, and writes a manifest, index, quality report, combined text and per-file Markdown |
| Rate limiting | Per-tenant request limit (default 240 per minute, `OCR_RATE_LIMIT_PER_MIN`), answered with HTTP 429 |
| Outputs | Plain text, Markdown, structured JSON (pages → blocks → lines, bounding boxes and confidence for OCR pages), searchable PDF via OCRmyPDF |
| Original traceability | Original stored unchanged, SHA-256 recorded and echoed in the JSON result |
| Search | Whitespace-insensitive substring search over Thai and English with PostgreSQL `pg_trgm` |
| Background processing | Postgres-backed job queue, retries, requeue of interrupted jobs after a restart |
| Large documents | Pages processed one at a time; a 40-page scanned PDF ran with 152 MB peak memory |
| Multi-tenant isolation | API key → tenant; every SQL query and file path is tenant-scoped; cross-tenant IDs return 404 |
| Three interfaces | Web UI, REST API (OpenAPI at `/docs`), MCP over Streamable HTTP and stdio |

## Architecture

<p align="center"><img src="docs/assets/architecture.svg" alt="OCR_Center architecture diagram" width="860"></p>

One Python process serves the web UI, the REST API and the MCP endpoint, and
runs the OCR worker threads. PostgreSQL is both the system of record and the
job queue (`documents.status` + `FOR UPDATE SKIP LOCKED`), so there is no Redis,
Celery or message broker to operate. Details and design trade-offs:
[docs/architecture.md](docs/architecture.md).

## Technology stack

| Layer | Technology | Why |
|---|---|---|
| Backend | Python 3.11+, FastAPI, uvicorn | Typed request handling and generated OpenAPI with little code |
| OCR | Tesseract 5 (`tha`, `eng`) | Best Thai result of the engines measured so far, runs on CPU, Apache-2.0 |
| PDF | pypdfium2, OCRmyPDF | Fast page rendering and text-layer access; searchable PDF output |
| Database | PostgreSQL 16 | Storage, job queue and search in one service |
| Search | `pg_trgm` | Works for Thai, where word-based full-text search does not |
| AI integration | MCP Python SDK | Same tools for Claude, Cursor and other MCP clients |
| Frontend | Plain HTML / CSS / JavaScript | No build step; one static file |
| Deployment | Docker Compose | App + Postgres with persistent volumes |
| Testing | pytest, end-to-end script, GitHub Actions | Real PostgreSQL and real Tesseract in CI, plus a Docker smoke test |

## OCR processing workflow

<p align="center"><img src="docs/assets/ocr-workflow.svg" alt="OCR processing workflow" width="860"></p>

**Engine decision.** Tesseract 5 stays as the engine. On the synthetic Thai
test set it reached 0–3.3 % character error rate; PaddleOCR (PP-OCRv5 Thai, CPU)
measured 63–70 % in the same setup. On real screenshots I did not find a reason
to switch (next section). The engine sits behind one interface
(`ocr_center/engines/__init__.py:OCREngine`), so swapping or adding an engine is
a single module.

## What the real-data benchmark showed

Two image sets are kept strictly separate. Neither is in this repository.

**Dataset A, phone screenshots (RawData).** I surveyed 985 screenshots (social
posts, charts, infographics, video frames) and transcribed the main text of 30
representative pages by hand to make a ground truth. That ground truth is mine,
**not verified by the owner**, and it covers the main text only. Results with
Tesseract 5.3.0 on CPU ([full table](docs/benchmark.md)):

| Run | Line error rate | Thai-line error rate |
|---|---|---|
| Fixed `tha+eng` | 0.149 | 0.120 |
| `auto` language (now default) | 0.148 | 0.120 |

Best pages (clean Thai cards) were under 0.05; the worst (tiny text in charts
and video overlays) were 0.3 to 0.76. `auto` caused no regression and no
measurable gain on this set. Inverting dark pages, a different page-segmentation
mode and skipping the upscale did not help, so they are not used. Median time
was about 5 seconds a page.

**Dataset B, 113 photographed slides (Quant101).** I only ran OCR on these and
have no ground truth, so there is **no accuracy figure** for them. Findings from
the run: 96 images produced text and 17 produced none, about 27,243 characters,
median confidence about 84 (9 images below 60). Confidence is not accuracy: one
slide read "$4" where the image says "$1" at confidence 84. Formulas, charts and
small numbers are the weak spots. The OCR output stays on my machine, along with
a partial topic summary in which every claim is labelled by how reliable it is.

## REST API

Full reference: [docs/api.md](docs/api.md). Interactive schema at
`http://localhost:8000/docs` when the service is running.

```bash
# Upload (returns 202 with the document id; OCR runs in the background)
curl -F file=@document.pdf http://localhost:8000/api/documents   # or a .jpg / .png screenshot

# Poll status, then fetch results
curl http://localhost:8000/api/documents/<id>/status
curl http://localhost:8000/api/documents/<id>/result.md
curl http://localhost:8000/api/documents/<id>/result      # text + markdown + structured JSON

# Search (Thai or English, spacing-insensitive)
curl "http://localhost:8000/api/documents/search?q=กรุงเทพ"
```

With authentication enabled, add `-H "Authorization: Bearer <key>"`.

### Corrections

```bash
curl -X PUT http://localhost:8000/api/documents/<id>/pages/1/correction \
  -H "Content-Type: application/json" \
  -d '{"text": "corrected text", "status": "HUMAN_VERIFIED"}'
curl -X DELETE http://localhost:8000/api/documents/<id>/pages/1/correction   # back to OCR text
```

`/result` returns both the machine text and the correction for each page.

### Folders of images

```bash
python scripts/ocr_intake.py /path/to/images --out /path/outside/the/images \
    --url http://localhost:8000
```

Exact duplicates are OCR'd once but still listed in `manifest.json`; files it
cannot use (unsupported extension, unreadable image) are listed as skipped
rather than dropped. Output goes outside the
source folder; keep it out of Git if the images are private. It does not write a
knowledge summary (there is no reliable summariser in the pipeline).

## MCP integration

Seven tools: `document_upload`, `document_status`, `document_get`,
`document_ocr`, `document_search`, `document_list`, `document_delete`.
Setup for each client: [docs/mcp.md](docs/mcp.md).

```bash
# Claude Code, against a running service
claude mcp add --transport http ocr-center http://localhost:8000/mcp
```

## Quick start

**Docker Compose** (recommended):

```bash
git clone https://github.com/Ratthabhumi/OCR_Center.git
cd OCR_Center
docker compose up -d --build
# Web UI:  http://localhost:8000
# OpenAPI: http://localhost:8000/docs
```

Data lives in the `pgdata` and `files` volumes and survives
`docker compose down` / `up`. The port is bound to `127.0.0.1` because the
default configuration has no authentication.

**Without Docker** (Ubuntu / Debian):

```bash
sudo apt-get install tesseract-ocr tesseract-ocr-tha tesseract-ocr-eng
python -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]'
createdb ocr_center                                   # PostgreSQL 14+
export OCR_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/ocr_center
ocr-center --port 8000
```

## Configuration

Environment variables (prefix `OCR_`), also read from `.env`. Template:
[.env.example](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| `OCR_DATABASE_URL` | `postgresql://postgres@127.0.0.1:5432/ocr_center` | PostgreSQL connection |
| `OCR_DATA_DIR` | `./data` | Where originals and generated files are stored |
| `OCR_API_KEYS` | empty | `key:tenant` pairs, comma-separated. Empty = development mode, no auth |
| `OCR_ALLOWED_HOSTS` | empty | Host names allowed to call `/mcp` (DNS-rebinding protection) |
| `OCR_WORKERS` | `1` | OCR worker threads |
| `OCR_MAX_UPLOAD_MB` | `50` | Upload size limit |
| `OCR_MAX_PAGES` | `300` | Page limit per document |
| `OCR_DEFAULT_LANGUAGE` | `auto` | `auto`, `eng`, or a Tesseract string such as `tha+eng` |
| `OCR_RATE_LIMIT_PER_MIN` | `240` | Requests per minute per tenant, `0` turns it off |
| `OCR_MAX_ATTEMPTS` | `3` | Retries for a crashed job |
| `OCR_TESSDATA_DIR` | unset | Optional directory with `tessdata_best` models |

## Testing and verification

```bash
pytest -q                        # 19 tests against real PostgreSQL and real Tesseract
python scripts/verify_e2e.py     # starts the service, runs 24 runtime checks, writes docs/VERIFICATION.md
```

CI runs both on every push, plus a Docker Compose build, upload, OCR and
restart-persistence smoke test.

The last full verification run ([docs/VERIFICATION.md](docs/VERIFICATION.md)) passed
all 24 checks, including Thai/English extraction, a 40-page scanned PDF, crash
and restart recovery, MCP over HTTP and stdio, and tenant isolation over REST
and MCP. After adding corrections, quality status and the batch CLI I re-ran the
pytest suite (19 passed) and, on Docker Compose, uploads, the intake CLI, a
correction that survived an app restart, and MCP search; I did not re-run the
24-check script.

**Evidence scope:** the pytest and 24-check results are on **synthetic**
documents generated by `scripts/make_samples.py` (real Thai fonts, then rotated,
blurred and degraded). They show the pipeline works end to end. Real-image
accuracy is only what the screenshot benchmark above measured.

## Security model

- **Authentication:** API keys in `OCR_API_KEYS`, compared in constant time.
  Accepted as `Authorization: Bearer` or `X-API-Key`, on REST and MCP alike.
- **Tenant isolation:** each key maps to one tenant. Tenant ID is applied in
  every SQL query and in the storage path. Tested over REST and MCP.
- **Uploads:** type detected from file content, size and page limits enforced,
  originals never modified or executed.
- **Development mode:** with no keys set there is no authentication, so Docker
  Compose binds to localhost only.

- **Rate limiting:** per-tenant, in memory (so per process, not shared between replicas).

Not yet in place: HTTPS termination config, user accounts / OAuth and key
rotation, a tested backup and restore procedure, monitoring, malware scanning and
a retention policy. **Use it privately only.** See [SECURITY.md](SECURITY.md) and
[docs/security.md](docs/security.md) for what I verified and what is open.

## Known limitations

- Real-world accuracy is measured only on 30 screenshots with my own ground
  truth. Nothing is measured for invoices, forms, scans of paper or the slide
  photos, so do not read the screenshot numbers as accuracy for other document types.
- Small text, dense or dark-background screenshots, angled photos of screens,
  mathematical formulas and charts are known weak spots for Tesseract.
- OCR confidence is Tesseract's own score, not a measure of correctness.
- Tables come out as aligned text lines; table structure extraction is not built.
- No deskew, perspective correction or screen cropping; no near-duplicate
  detection (exact duplicates are found by hash only).
- Corrections are per page of text, not per line or box.
- There is no summariser, so batch output has no knowledge summary.
- Handwriting is not supported.
- Not hardened for public internet exposure (see [Security model](#security-model)).
- ChatGPT connectors need a public HTTPS MCP endpoint with OAuth, which is not built.

## Roadmap

| Milestone | Scope | State |
|---|---|---|
| MVP | Upload, OCR, retrieve, search, REST, MCP, tenant isolation, Docker Compose | Done |
| Real-image validation | Benchmark on real screenshots; per-image language selection; retry pass | Done for screenshots; slide photos have no ground truth; deskew and cropping not built |
| Batch intake | CLI that submits folders through the REST API and writes manifest and quality report | Done |
| Release 1 | Human correction stored separately from machine output | Done. Table extraction: planned |
| Local production | Install and run on a real workstation, restart and backup drills | Planned |
| Public release | User accounts, HTTPS, rate limits, backups, monitoring | Planned |
| Commercial | Subscription or usage-based billing | After real users |

Changes by version: [CHANGELOG.md](CHANGELOG.md).

## Repository layout

```
ocr_center/
  api.py            FastAPI app: REST, web UI, /mcp mount
  service.py        business logic, tenant-scoped
  pipeline.py       per-page text-layer check, preprocessing, language choice, OCR, retry, Markdown/JSON
  engines/          OCR engine adapters (tesseract.py)
  worker.py         background worker on the Postgres queue
  mcp_server.py     MCP tools + stdio entry point
  storage.py        file storage (local; S3 seam)
  schema.sql        database schema
  static/index.html web UI
docs/               architecture, API, MCP, verification evidence, diagrams, screenshots
scripts/            sample generation, end-to-end verification, benchmark harness, batch intake CLI
tests/              pytest suite
samples/            synthetic test documents
```

## Project ownership and credits

**Ratthabhumi Peansukmanee** ([@Ratthabhumi](https://github.com/Ratthabhumi)) is the project owner, product lead and software engineering lead. I own the product direction, architecture decisions, engine selection criteria, acceptance criteria and verification standards.

**How this was built.** I built OCR_Center with AI-assisted development. Much of the implementation was written by Claude (Anthropic) under my direction, which is why Claude appears in the commit history and contributor list. Product scope, technical trade-offs and what counts as "done" are my decisions. I have not rewritten Git history to change who is credited. Claims in this README are backed by a test, a recorded verification run, or the benchmark described above, and where a number is not verified I say so.

Open-source components: Tesseract (Apache-2.0), OCRmyPDF (MPL-2.0), PDFium
(BSD), FastAPI (MIT), MCP Python SDK (MIT), psycopg (LGPL-3.0), PostgreSQL
(PostgreSQL License).

## License

Copyright © 2026 Ratthabhumi Peansukmanee. All rights reserved.

The source is visible for evaluation. No license to use, copy, modify or
distribute it is granted.

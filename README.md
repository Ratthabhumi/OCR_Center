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

> **Status:** MVP implemented and verified end to end on synthetic test files.
> Accuracy on real-world images is being measured; benchmark results will be
> published in `docs/benchmark.md` when that work is merged.
> Not ready for public deployment. See [Known limitations](#known-limitations).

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
| Image preprocessing | Median denoise for noisy scans, upscaling for low-resolution photos |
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

**Engine decision.** Tesseract 5 is the current engine. On the synthetic Thai
test set it reached 0–3.3 % character error rate; PaddleOCR (PP-OCRv5 Thai, CPU)
measured 63–70 % in the same setup. That comparison is on synthetic documents
only and will be repeated on real documents before it is treated as final. The
engine sits behind one interface (`ocr_center/engines/__init__.py:OCREngine`),
so swapping or adding an engine is a single module.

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
| `OCR_DEFAULT_LANGUAGE` | `tha+eng` | Tesseract language string |
| `OCR_MAX_ATTEMPTS` | `3` | Retries for a crashed job |
| `OCR_TESSDATA_DIR` | unset | Optional directory with `tessdata_best` models |

## Testing and verification

```bash
pytest -q                        # 17 tests against real PostgreSQL and real Tesseract
python scripts/verify_e2e.py     # starts the service, runs 24 runtime checks, writes docs/VERIFICATION.md
```

CI runs both on every push, plus a Docker Compose build, upload, OCR and
restart-persistence smoke test.

The last verification run ([docs/VERIFICATION.md](docs/VERIFICATION.md)) passed
all 24 checks, including Thai/English extraction, a 40-page scanned PDF, crash
and restart recovery, MCP over HTTP and stdio, and tenant isolation over REST
and MCP.

**Evidence scope:** these results are on **synthetic** documents generated by
`scripts/make_samples.py` (real Thai fonts, then rotated, blurred and degraded).
They show the pipeline works end to end. They do not measure accuracy on real
customer documents.

## Security model

- **Authentication:** API keys in `OCR_API_KEYS`, compared in constant time.
  Accepted as `Authorization: Bearer` or `X-API-Key`, on REST and MCP alike.
- **Tenant isolation:** each key maps to one tenant. Tenant ID is applied in
  every SQL query and in the storage path. Tested over REST and MCP.
- **Uploads:** type detected from file content, size and page limits enforced,
  originals never modified or executed.
- **Development mode:** with no keys set there is no authentication, so Docker
  Compose binds to localhost only.

Not yet in place: rate limiting, HTTPS termination config, user accounts / OAuth,
backup and restore procedure, monitoring. See [SECURITY.md](SECURITY.md) for the
full list and how to report a vulnerability.

## Known limitations

- Real-world accuracy is not published in this README yet. The verification
  figures here are from synthetic files; screenshot and slide-photo benchmarks
  measure image OCR only and must not be read as accuracy for other document types.
- Small text, dense or dark-background screenshots, angled photos of screens,
  mathematical formulas and charts are known weak spots for Tesseract.
- OCR confidence is Tesseract's own score, not a measure of correctness.
- Tables come out as aligned text lines; table structure extraction is not built.
- No human-correction workflow yet: results are machine output only.
- Handwriting is not supported.
- Not hardened for public internet exposure (see [Security model](#security-model)).
- ChatGPT connectors need a public HTTPS MCP endpoint with OAuth, which is not built.

## Roadmap

| Milestone | Scope | State |
|---|---|---|
| MVP | Upload, OCR, retrieve, search, REST, MCP, tenant isolation, Docker Compose | Done |
| Real-image validation | Benchmark on real screenshots and photographed slides; per-image language selection and preprocessing | In progress |
| Batch intake | CLI that submits folders of images/PDFs through the REST API and writes a quality report | Planned |
| Release 1 | Human correction stored separately from machine output, table extraction | Planned |
| Local production | Install and run on a real workstation, restart and backup drills | Planned |
| Public release | User accounts, HTTPS, rate limits, backups, monitoring | Planned |
| Commercial | Subscription or usage-based billing | After real users |

Changes by version: [CHANGELOG.md](CHANGELOG.md).

## Repository layout

```
ocr_center/
  api.py            FastAPI app: REST, web UI, /mcp mount
  service.py        business logic, tenant-scoped
  pipeline.py       per-page text-layer check, preprocessing, OCR, Markdown/JSON
  engines/          OCR engine adapters (tesseract.py)
  worker.py         background worker on the Postgres queue
  mcp_server.py     MCP tools + stdio entry point
  storage.py        file storage (local; S3 seam)
  schema.sql        database schema
  static/index.html web UI
docs/               architecture, API, MCP, verification evidence, diagrams, screenshots
scripts/            sample generation and end-to-end verification
tests/              pytest suite
samples/            synthetic test documents
```

## Project ownership and credits

**Ratthabhumi Peansukmanee** ([@Ratthabhumi](https://github.com/Ratthabhumi)):
project owner, product lead and software engineering lead. Owns the product
direction, architecture decisions, engine selection criteria, acceptance
criteria and verification standards.

**Development approach.** OCR_Center is built with AI-assisted development.
Much of the implementation was written by Claude (Anthropic) under the owner's
direction, which is why Claude appears in the commit history and contributor
list. Product scope, technical trade-offs and what counts as "done" are the
owner's decisions; every claim in this README is backed by a test or a
recorded verification run.

Open-source components: Tesseract (Apache-2.0), OCRmyPDF (MPL-2.0), PDFium
(BSD), FastAPI (MIT), MCP Python SDK (MIT), psycopg (LGPL-3.0), PostgreSQL
(PostgreSQL License).

## License

Copyright © 2026 Ratthabhumi Peansukmanee. All rights reserved.

The source is visible for evaluation. No license to use, copy, modify or
distribute it is granted.

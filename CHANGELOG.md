# Changelog

Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Release notes are in [docs/releases](docs/releases).

## [0.1.0] - pre-release

### Added
- Public demo mode with anonymous sessions, limits and automatic deletion (`docs/demo.md`, `render.yaml`).
- Released Docker image, installation guide and release workflow.
- Line boxes drawn over the original image, and TXT export with corrections, in the web UI.
- `LICENSE`: installing and running for evaluation is allowed.
- Request bodies over the upload limit are refused while being read.
- Real-data benchmark harness and report (`scripts/benchmark.py`, `docs/benchmark.md`), security notes (`docs/security.md`).
- `auto` language selection (default), one retry on a 2x upscale for empty or low-confidence pages.
- Human corrections stored separately from machine output, labels `OCR_DERIVED` / `HUMAN_VERIFIED` / `NEEDS_SOURCE_VERIFICATION`, correction editor in the web UI.
- Document quality status and warnings, per-tenant rate limit, batch intake CLI (`scripts/ocr_intake.py`).
- Repository presentation: product README, architecture and workflow diagrams,
  application screenshots, `docs/architecture.md`, `docs/api.md`, `docs/mcp.md`,
  `SECURITY.md`, issue and pull request templates, Dependabot and CodeQL.
- Thai/English image and PDF OCR with Tesseract 5, PDF text-layer reuse with corruption
  detection, image preprocessing, searchable PDF output via OCRmyPDF.
- Text, Markdown and structured JSON results with per-line confidence and
  bounding boxes; original file and SHA-256 kept for traceability.
- REST API (12 endpoints), MCP server (7 tools, Streamable HTTP and stdio), web UI.
- PostgreSQL storage with a `SKIP LOCKED` job queue, retries and restart recovery.
- `pg_trgm` whitespace-insensitive search for Thai and English.
- API-key authentication with per-tenant isolation.
- Docker Compose deployment, pytest tests, 24-check end-to-end verification,
  GitHub Actions CI.

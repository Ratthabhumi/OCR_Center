# Changelog

Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Release notes are in [docs/releases](docs/releases).

## [Unreleased]

### Added
- `.env.pilot.example`: one set of settings for a local pilot with OpenThai and Tesseract as the fallback.
- Every page records `engine_version`. `/health` shows `fallback_engine`, and MCP `document_ocr` returns `engine`.
- The review screen says what read the page, the accuracy screen what this server reads with, and the demo banner
  names its engine.

- `OCR_OPENTHAI_LOW_MEMORY`: OpenThai within 512 MB.
- `OCR_FORMULAS`: formulas as LaTeX, drawn on the review screen, and chart labels in blocks of their own. On in the
  local pilot settings, off in the public demo.
- `OCR_SECOND_READ`: Tesseract also reads each page and fills in numbers and English words OpenThai left out, such as a
  quantity of 1 in a table row, with a warning. On in the local pilot settings, off in the public demo.
- JSON result: blocks have a `type` (`text` or `chart`), and a line with formulas lists them in `formulas`.

### Changed
- OpenThai is the recommended engine for a local pilot, and the public demo uses it in low-memory mode. The app
  without settings still uses Tesseract.
- The accuracy screen and the docs say what is and is not read from formulas and charts, and who checked the reference
  text. The benchmark numbers are new: an AI assistant compared the reference text with the images line by line.

### Fixed
- `engine` of a document names what read its pages. It named the selected engine, also for a PDF read from its
  own text and for pages that went to the fallback.
- An OpenThai result with only blank lines goes to Tesseract.
- The warning about a page that went to the fallback is shown in Thai.
- With OpenThai, the language choice says that only the fallback uses it.
- On a wide screen every page stopped at 1240 px and left the right side empty. The page now fills the window, with
  content up to 1600 px in the middle.
- Errors from the server and the name of the English demo sample are shown in Thai on the Thai screens.

## [0.2.0] - pre-release

### Added
- Reprocessing keeps the earlier OCR result: `GET /api/documents/{id}/result/history`, and "Earlier readings" under Details.
- Operator guide (`docs/operations.md`). Backups say what they contain, and `restore.sh --check` tests one without restoring it.
- `scripts/verify_reference.py` to check the benchmark's reference text by hand. The benchmark reports checked and unchecked pages apart.
- `/health` shows the version.
- New web UI: overview, upload queue, side-by-side review, search with filters, document details, accuracy
  notes and API help. Thai and English, desktop and phone.
- `GET /api/documents/summary`, `GET /api/documents/{id}/pages/{page}/image`, and `status`, `kind` and `sha256`
  filters on the document list. Documents carry a `review` field.
- `scripts/check_ui.py` checks the UI in a real browser.
- Correction history (`GET /api/documents/{id}/corrections/history`).
- Optional OpenThai OCR Text engine with a Tesseract fallback (`OCR_ENGINE=openthai`).
- `scripts/backup.sh` and `scripts/restore.sh`.
- MCP `document_ocr` returns `final_text` and `corrected_pages`.

### Changed
- The searchable PDF has the text of the stored result with corrections applied, and is no longer a new Tesseract
  run. OCRmyPDF is no longer needed.

### Fixed
- Review: a long line could be cut to one row when the font loaded after the text.
- A re-read that fails no longer hides the earlier result.
- A document that keeps stopping the service is given up instead of being tried at every start.
- A backup from an older version can be restored after a newer version has started once.
- PDFium calls take turns, so two threads never use it at once (it is not thread-safe).
- A search that only matches a correction shows the corrected text.
- The web page's security policy no longer allows inline scripts or styles.
- Without API keys, requests for a host name other than localhost are refused.
- The rate limit also covers MCP. Security headers are sent on every install.
- A result that cannot be stored no longer leaves the document in `processing`.
- NUL or invalid Unicode in corrections and searches returns 400 instead of 500.
- Very tall images are no longer enlarged without a limit.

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

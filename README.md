<p align="center">
  <img src="docs/assets/social-preview.png" alt="OCR_Center: Thai and English OCR for images and PDFs" width="720">
</p>

<h1 align="center">OCR_Center</h1>

<p align="center">Thai and English OCR for images and PDFs.</p>

<p align="center">
  <a href="https://github.com/Ratthabhumi/OCR_Center/actions/workflows/ci.yml"><img src="https://github.com/Ratthabhumi/OCR_Center/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/status-MVP%20%C2%B7%20pre--release-f59e0b" alt="Status: MVP, pre-release">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/OCR-Tesseract%205%20tha%2Beng-22d3ee" alt="OCR: Tesseract 5">
  <img src="https://img.shields.io/badge/database-PostgreSQL%2016-336791" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/license-evaluation%20only-64748b" alt="License: evaluation only">
</p>

OCR_Center extracts text and structured data from screenshots, photographed
slides, chat and social media images, charts, infographics, and scanned or
digital PDFs. It has a web UI, a REST API and MCP tools.

**[Try the live demo](https://ocr-center-demo.onrender.com)** ·
**[Download the latest release](https://github.com/Ratthabhumi/OCR_Center/releases)** ·
**[Install it locally](#local-installation)**

It works, and I run it with Docker Compose on my own machine. A normal install is for
private use and is not ready to be exposed to the internet. The live demo runs a separate,
limited [demo mode](docs/demo.md) on free hosting. It sleeps when nobody uses it, so the first
load can take about a minute. Please do not upload private documents to it. See
[Known limitations and security](#known-limitations-and-security).

## Why I built this

I often needed to extract text from screenshots, photographed slides and PDF
files. Doing it by hand was slow, and existing OCR tools did not always handle
Thai and English content the way I needed.

I built it around a simple idea: keep the original file, make the extracted text
useful, and let people correct mistakes without losing the original OCR result.

## Screenshots

These come from the running app. The document shown is one of the synthetic test
files in `samples/`.

| Document list and OCR text | Line boxes and confidence scores |
|---|---|
| ![OCR result for a noisy, rotated Thai/English scan](docs/screenshots/ocr-result-text.png) | ![Detected lines drawn over the scan, with confidence scores](docs/screenshots/ocr-lines-confidence.png) |
| **Structured JSON** | **Thai search** |
| ![JSON with pages, blocks, lines and bounding boxes](docs/screenshots/ocr-structured-json.png) | ![Search results for the Thai query กรุงเทพ](docs/screenshots/search-thai.png) |

## Features

- **Input:** JPEG, PNG, WEBP, TIFF, BMP and PDF. The file type is checked from the
  file's contents, not its extension.
- **Output:** plain text, Markdown, JSON and searchable PDF. The JSON has pages,
  blocks and lines, with a confidence score and bounding box for each OCR line.
- **Language selection:** `auto` by default, or a fixed language per upload.
- **Corrections:** I can edit the text of any page in the web UI or over REST. The
  correction is stored separately, so the OCR output is still there to compare or
  go back to.
- **Search:** Thai and English substring search that ignores spacing. It covers
  OCR text, corrections and file names.
- **Quality status:** a finished document is marked `completed`,
  `completed_with_warnings` or `completed_no_text`. Warnings say which page had a
  problem.
- **Folder processing:** a command-line script sends a folder of files through the
  REST API and writes a manifest and a quality report.

## How it works

<p align="center"><img src="docs/assets/architecture.svg" alt="OCR_Center architecture diagram" width="860"></p>

One Python process runs the web UI, REST API, MCP endpoint and OCR worker. REST
and MCP call the same service code. A document uploaded through one can be read
through the other.

1. The upload is stored unchanged. Its SHA-256 is recorded.
2. The document row in PostgreSQL is also the job. A worker thread claims it. Jobs
   interrupted by a crash are queued again at startup.
3. If a PDF page has a usable text layer, I use that text and skip OCR. Thai text
   layers are sometimes corrupted, so I check each page. A bad page goes to OCR with
   a warning.
4. Other pages go to Tesseract. Small ones are upscaled first, and noisy ones are
   denoised.
5. In `auto` mode, OCR runs as `tha+eng` first. If at least 5% of the Thai and Latin
   letters are Thai, I keep that result. If not, the page is also read as `eng`. The
   English result wins unless its mean confidence is more than 2 points lower.
6. A page with no text, or mean confidence below 50, gets one retry at 2x size.
   This applies only to images narrower than 3000 pixels. The retry uses the
   language from step 5. It replaces the first result if it finds more lines or
   scores more than 5 points higher.

<p align="center"><img src="docs/assets/ocr-workflow.svg" alt="OCR processing workflow" width="860"></p>

The code is in `ocr_center/`. The OCR steps are in
[`pipeline.py`](ocr_center/pipeline.py), and
[docs/architecture.md](docs/architecture.md) covers the data model and trade-offs.

## Technology choices

### Why I chose Tesseract

I compared Tesseract 5 with PaddleOCR (PP-OCRv5 Thai, on CPU) on synthetic Thai
files only. Tesseract's character error rate on the synthetic test files was 0 to
3.3%. PaddleOCR measured 63 to 70% on the synthetic invoices, so I kept Tesseract.

That is not evidence about real images. PaddleOCR also ran with a reduced input
size to fit in memory, which may have hurt it. I have not compared the two on real
images, so I read this as a result for my setup and not a verdict on PaddleOCR.

I kept the OCR engine behind a small adapter
([`engines/__init__.py`](ocr_center/engines/__init__.py)) so I can replace it
without changing the API.

### Everything else

| Part | Choice | Reason |
|---|---|---|
| API | Python 3.11+, FastAPI | Generates the OpenAPI docs from the code |
| Database | PostgreSQL 16 | Holds metadata, results and the job queue, so I don't need Redis or Celery |
| Search | `pg_trgm` on text with spaces removed | Thai has no spaces between words, so word-based search does not work well |
| PDF | pypdfium2, OCRmyPDF | pypdfium2 reads and renders pages; OCRmyPDF builds the searchable PDF |
| Web UI | One HTML file with plain JavaScript | No build step |
| Files | Local disk | Enough for one machine; storage sits behind an interface if that changes |

## OCR benchmark results

I tested on two sets of real images. They are private, so they are not in this
repository. I keep their results separate because only one set has ground truth.

### RawData: phone screenshots

The folder has 985 images: social posts, trading charts, infographics and video
frames. The benchmark uses 30 of them, picked at random, with Tesseract 5.3.0 on
CPU.

| Setting | Line error rate | Thai-line error rate |
|---|---|---|
| `tha+eng` | 0.149 | 0.120 |
| `auto` (default) | 0.148 | 0.120 |

- Clean Thai text cards were the best pages, with error rates under 0.05. Tiny text
  in charts and video overlays was the worst, at 0.3 to 0.76.
- `auto` made no measurable difference on this set. Few of the pages are mostly
  English, which is the case it was added for.
- Inverting dark pages did not help, so it is switched off.
- A page took about 5 seconds.

**The ground truth has not been independently verified.** It was transcribed by
hand as part of the AI-assisted work on this project, and I have not checked it
myself. It covers the main text of each image and leaves out some small text and
interface labels. The method and full results are in
[docs/benchmark.md](docs/benchmark.md).

### Quant101: photographed slides

I ran 113 slide photos through OCR. There is no ground truth for them, so **I have
no accuracy figure for this set**.

- 96 images produced text and 17 produced none.
- Median confidence was 83.4 across the 96 images with text, and 9 of them were
  below 60.
- One slide says "$1" but was read as "$4", with a confidence of 84. A high score
  does not mean the text is right.
- Formulas, charts and small numbers were the weakest areas.

## Local installation

With Docker, download `docker-compose.yml` from the
[releases page](https://github.com/Ratthabhumi/OCR_Center/releases) into an empty folder and run
`docker compose up -d`. [docs/install.md](docs/install.md) covers settings, upgrades and
removal.

From source, also with Docker:

```bash
git clone https://github.com/Ratthabhumi/OCR_Center.git
cd OCR_Center
docker compose up -d --build
```

Open <http://localhost:8000>. Documents are kept in Docker volumes, so they survive
`docker compose down` and `up`.

Without Docker, on Ubuntu or Debian with PostgreSQL already running:

```bash
sudo apt-get install tesseract-ocr tesseract-ocr-tha tesseract-ocr-eng
python -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]'
createdb -h 127.0.0.1 -U postgres ocr_center
export OCR_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/ocr_center
ocr-center --port 8000
```

All settings are listed in [docs/configuration.md](docs/configuration.md).

## REST API examples

```bash
# Upload. Returns 202 with the document id; OCR runs in the background.
curl -F file=@screenshot.png http://localhost:8000/api/documents

# Check progress, then get the result
curl http://localhost:8000/api/documents/<id>/status
curl http://localhost:8000/api/documents/<id>/result.md
curl http://localhost:8000/api/documents/<id>/result

# Search
curl "http://localhost:8000/api/documents/search?q=กรุงเทพ"

# Correct page 1, or remove the correction
curl -X PUT http://localhost:8000/api/documents/<id>/pages/1/correction \
  -H "Content-Type: application/json" -d '{"text": "corrected text"}'
curl -X DELETE http://localhost:8000/api/documents/<id>/pages/1/correction
```

`/result` returns the OCR text and the corrected text for each page. `/result.md`
and `/result.txt` always return the OCR text.

If API keys are set, add `-H "Authorization: Bearer <key>"`. All endpoints are
listed in [docs/api.md](docs/api.md), and the running app has interactive docs at
`/docs`.

### Processing a folder

```bash
python scripts/ocr_intake.py /path/to/images --out /path/to/output
```

The script uses the REST API and never connects to PostgreSQL. It does not write to
the source folder. Exact duplicates are processed once, and files it cannot read
are listed in the manifest as skipped. The output contains the extracted text, so
keep it out of Git if the images are private.

## MCP setup

AI assistants that support MCP can use the same documents through seven tools:
`document_upload`, `document_status`, `document_get`, `document_ocr`,
`document_search`, `document_list` and `document_delete`.

```bash
# Claude Code, with the service running
claude mcp add --transport http ocr-center http://localhost:8000/mcp
```

It also runs over stdio. [docs/mcp.md](docs/mcp.md) has the setup for both.
`document_ocr` returns the OCR text and, in `final_text`, the text with corrections.

## Testing

```bash
pytest -q                      # 46 tests, using real PostgreSQL and Tesseract
python scripts/verify_e2e.py   # 24 checks against a running service
```

GitHub Actions runs both on every push. It also builds the Docker Compose setup,
processes a file, and checks that the result and a correction are still there after a
restart and after a backup and restore, with two tenants. Then it runs the demo mode with 0.1 CPU and 512 MB, the size of Render's free plan.

The 24 checks cover Thai and English extraction, a 40-page scanned PDF (152 MB peak
server memory), recovery after a crash, MCP over HTTP and stdio, and tenant isolation. A
recorded run is in [docs/VERIFICATION.md](docs/VERIFICATION.md).

These tests use synthetic documents from `scripts/make_samples.py`. They show that
the software works. They do not show how accurate it is on real documents.

## Known limitations and security

- Accuracy on real images is measured on 30 screenshots only. I have no figures for
  photographed slides, paper scans, invoices or forms.
- Tesseract struggles with small text, busy or dark screenshots, angled photos,
  formulas and charts.
- Tables come out as lines of text. There is no table extraction.
- There is no deskew, perspective correction or screen cropping.
- Handwriting is not supported.
- Corrections apply to a whole page of text, not to single lines.
- Folder processing finds exact duplicates only, not similar images.
- ChatGPT connectors need a public HTTPS endpoint with OAuth, which I have not built.

**Run a normal install on your own machine or a private network only.** The demo mode is
the one setup I made for public access. It deletes uploads and results after 15 minutes, and
[docs/demo.md](docs/demo.md) lists its limits and what it does not protect against.

- Each API key maps to a tenant. Document queries and file paths are scoped to that
  tenant, and asking for another tenant's document returns 404. Tests cover this over
  REST and MCP.
- With no API keys set, there is no authentication. Docker Compose binds to
  `127.0.0.1` for that reason.
- Uploads have size and page limits, and original files are never modified.
- REST and MCP share one rate limit per tenant. It is kept in memory, so it is not shared
  between processes.

HTTPS setup, user accounts, key rotation, scheduled backups, monitoring and malware
scanning are not in place. [SECURITY.md](SECURITY.md) has the full list and explains
how to report a problem.

## Project ownership and credits

I'm Ratthabhumi Peansukmanee ([@Ratthabhumi](https://github.com/Ratthabhumi)), the
project owner and engineering lead. I decide the product scope, architecture and
technology, set the engineering direction, and handle testing and acceptance. I also
run and validate it on my own machine.

I built this with AI assistance. Claude (Anthropic) wrote much of the code under my
direction, which is why it appears in the commit history.

It depends on Tesseract, OCRmyPDF, PDFium, FastAPI, the MCP Python SDK, psycopg and
PostgreSQL. Changes are listed in [CHANGELOG.md](CHANGELOG.md), and the branch naming rules are
in [CONTRIBUTING.md](CONTRIBUTING.md).

Copyright © 2026 Ratthabhumi Peansukmanee. All rights reserved. You can install
and run it to evaluate it. Commercial use and redistribution need my permission. See [LICENSE](LICENSE).

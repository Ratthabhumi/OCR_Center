<p align="center">
  <img src="docs/assets/social-preview.png" alt="OCR_Center: Thai and English OCR for images and PDFs" width="720">
</p>

<h1 align="center">OCR_Center</h1>

<p align="center">Thai and English OCR for images and PDFs.</p>

<p align="center">
  <a href="https://github.com/Ratthabhumi/OCR_Center/actions/workflows/ci.yml"><img src="https://github.com/Ratthabhumi/OCR_Center/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/status-MVP%20%C2%B7%20pre--release-f59e0b" alt="Status: MVP, pre-release">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/OCR-OpenThai%20%2B%20Tesseract%205-22d3ee" alt="OCR: OpenThai and Tesseract 5">
  <img src="https://img.shields.io/badge/database-PostgreSQL%2016-336791" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/license-evaluation%20only-64748b" alt="License: evaluation only">
</p>

OCR_Center reads the text in screenshots, photographed slides, chat and social media
images, charts, infographics, and scanned or digital PDFs. It returns the text, and in the local pilot
setup formulas as LaTeX. It does not interpret charts or rebuild tables. People can check that text against the original and correct it. It has a web UI, a REST API and MCP tools.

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

![The original page on the left, its text on the right, with the selected line marked in both](docs/screenshots/review.png)

| Overview | Thai search |
|---|---|
| ![What needs checking and where every document stands](docs/screenshots/overview.png) | ![Search results for the Thai query กรุงเทพ](docs/screenshots/search-thai.png) |
| **Details and evidence** | **On a phone** |
| ![File hash, engine, pages and correction history](docs/screenshots/details.png) | <img src="docs/screenshots/review-mobile.png" alt="Review on a phone, with the strip of the original above the line" width="260"> |

## Features

- **Input:** JPEG, PNG, WEBP, TIFF, BMP and PDF. The file type is checked from the
  file's contents, not its extension.
- **Output:** plain text, Markdown, JSON and searchable PDF. The JSON has pages,
  blocks and lines, with a confidence score and bounding box for each OCR line. The
  searchable PDF has the same text as the web page, corrections included.
- **Language selection:** `auto` by default, or a fixed language per upload.
- **Review:** the original and its text sit side by side. Selecting a line marks its place
  in the original and shows that strip of the image above the text.
- **Corrections:** I can edit the text of any page in the web UI or over REST. The
  correction is stored separately, so the OCR output is still there to compare or
  go back to.
- **Reading again:** a document can be read again, for example with another engine. The
  earlier OCR result is kept, and saved corrections stay in use.
- **Search:** Thai and English substring search that ignores spacing. It covers
  OCR text, corrections and file names.
- **Quality status:** a finished document is marked `completed`,
  `completed_with_warnings` or `completed_no_text`. Warnings say which page had a
  problem. Pages with a warning, and pages I flag, stay on a "To check" list until a
  person has checked them.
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
4. Other pages go to the selected engine. OpenThai gets the page as it is, and a page it
   cannot read goes to Tesseract with a warning. For Tesseract, small pages are upscaled
   first and noisy ones are denoised. Every page records which engine read it.
5. With Tesseract in `auto` mode, OCR runs as `tha+eng` first. If at least 5% of the Thai and Latin
   letters are Thai, I keep that result. If not, the page is also read as `eng`. The
   English result wins unless its mean confidence is more than 2 points lower.
6. A Tesseract page with no text, or mean confidence below 50, gets one retry at 2x size.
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
without changing the API. OpenThai OCR Text did better on my real images, see below, so
it is the engine I recommend for a local install, with Tesseract as the fallback.

### Everything else

| Part | Choice | Reason |
|---|---|---|
| API | Python 3.11+, FastAPI | Generates the OpenAPI docs from the code |
| Database | PostgreSQL 16 | Holds metadata, results and the job queue, so I don't need Redis or Celery |
| Search | `pg_trgm` on text with spaces removed | Thai has no spaces between words, so word-based search does not work well |
| PDF | pypdfium2, pikepdf, img2pdf | pypdfium2 reads and renders pages; the other two put the stored text behind the original pages |
| Web UI | Plain JavaScript modules and one style sheet | No build step and no packages to update |
| Files | Local disk | Enough for one machine; storage sits behind an interface if that changes |

## OCR benchmark results

I compared engines on two private sets of real images, 30 pages each. The numbers are
the share of characters read wrong, on a PC without a GPU.

| Dataset | Tesseract 5 | OpenThai OCR Text |
|---|---|---|
| RawData: phone screenshots | 13.7% | 9.4% |
| Quant101: photographed slides | 50.1% | 4.7% |

**An AI assistant transcribed the reference text and compared it with the images line by
line. I looked through all 60 pages, but only quickly.** The numbers leave out formulas and
charts. Neither set has invoices, forms or paper scans.
[docs/benchmark.md](docs/benchmark.md) has the method, Typhoon OCR results and limits.

Which engine runs where:

| Setup | Engine |
|---|---|
| Local pilot, from a clone with [`.env.pilot.example`](.env.pilot.example) | OpenThai with formula reading, and Tesseract as the fallback for each page |
| Released image without settings, or running from source | Tesseract. The released image does not contain the OpenThai model |
| Live demo | OpenThai in low-memory mode, with Tesseract as the fallback |

## Local installation

**Recommended, with OpenThai.** You need Docker and Git:

```bash
git clone https://github.com/Ratthabhumi/OCR_Center.git && cd OCR_Center
cp .env.pilot.example .env      # then set the password and keys in it
docker compose up -d --build
```

The [operator guide](docs/operations.md) covers the settings, backups and troubleshooting.

**Quick look, with Tesseract only.** With Docker, download `docker-compose.yml` from the
[releases page](https://github.com/Ratthabhumi/OCR_Center/releases) into an empty folder and run
`docker compose up -d`. [docs/install.md](docs/install.md) covers settings, upgrades and
removal.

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
pytest -q                      # 74 tests, using real PostgreSQL and Tesseract
python scripts/verify_e2e.py   # 24 checks against a running service
python scripts/check_ui.py http://localhost:8000   # the web UI in a real browser (pip install -e '.[ui]')
```

GitHub Actions runs both on every push. It also builds the Docker Compose setup,
processes a file, and checks that the result and a correction are still there after a
restart, after a backup and restore, and after an upgrade from 0.1.0, with two tenants. Then it runs the demo mode with 0.1 CPU and 512 MB, the size of Render's free plan.

The 24 checks cover Thai and English extraction, a 40-page scanned PDF (174 MB peak
server memory), recovery after a crash, MCP over HTTP and stdio, and tenant isolation. A
recorded run is in [docs/VERIFICATION.md](docs/VERIFICATION.md).

These tests use synthetic documents from `scripts/make_samples.py`. They show that
the software works. They do not show how accurate it is on real documents.

## Known limitations and security

- Accuracy on real images is measured on 30 screenshots and 30 slide photos, with reference
  text that an AI assistant checked line by line and I checked only quickly. I have no figures for paper scans, invoices or forms.
- Formulas are read as LaTeX only with `OCR_FORMULAS=true`, which the local pilot settings turn on. In a small test 23 of 24
  were right, but single symbols inside a sentence are often missed. The live demo and Tesseract do not read formulas reliably.
- From a chart you get the printed words and axis numbers, not the values of its lines or bars.
- OpenThai reads a table row by row, so wrapped cells get mixed. Tesseract struggles with small text,
  busy or dark screenshots, and angled photos.
- It does not pick out fields such as invoice number, vendor, date or total. The JSON
  describes where text is on the page, not what it means.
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

HTTPS setup, user accounts, key rotation, monitoring and malware scanning are not in
place. Backups run only when the operator starts or schedules them, and are not encrypted. [SECURITY.md](SECURITY.md) has the full list and explains
how to report a problem.

## Project ownership and credits

I'm Ratthabhumi Peansukmanee ([@Ratthabhumi](https://github.com/Ratthabhumi)), the
project owner and engineering lead. I decide the product scope, architecture and
technology, set the engineering direction, and handle testing and acceptance. I also
run and validate it on my own machine.

I built this with AI assistance. Claude (Anthropic) wrote much of the code under my
direction, which is why it appears in the commit history.

It depends on Tesseract, PDFium, pikepdf, img2pdf, FastAPI, the MCP Python SDK, psycopg and
PostgreSQL. Changes are listed in [CHANGELOG.md](CHANGELOG.md), and the branch naming rules are
in [CONTRIBUTING.md](CONTRIBUTING.md).

Copyright © 2026 Ratthabhumi Peansukmanee. All rights reserved. You can install
and run it to evaluate it. Commercial use and redistribution need my permission. See [LICENSE](LICENSE).

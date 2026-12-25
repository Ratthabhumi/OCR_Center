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

OCR_Center reads Thai and English text from screenshots, photographed slides, chat images,
infographics and PDFs. You check the text next to the original, correct it, search it, and
export it as text, Markdown, JSON or a searchable PDF. It has a web UI, a REST API and MCP
tools for AI assistants.

**[Try the live demo](https://ocr-center-demo.onrender.com)** ·
**[Install it](#install)** ·
**[Read the docs](#documentation)**

The demo reads with OpenThai on free hosting and can take about a minute to wake up. It deletes uploads after
15 minutes, but please do not send it private documents.

**Status:** I use it with Docker Compose on my own machine. It is made for one computer or a
private network and is not ready to be a public service. The
[limits](#what-it-does-not-do) are listed below.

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

## What it does

- **Reads** JPEG, PNG, WEBP, TIFF, BMP and PDF. The file type is checked from the contents, not
  the extension.
- **Reads formulas as LaTeX** when `OCR_FORMULAS=true`, which the recommended install turns on.
- **Uses both engines together** when `OCR_SECOND_READ=true`, also on in the recommended install. OpenThai reads,
  and Tesseract fills in numbers and English words it left out, with a warning on the page.
- **Shows the original beside the text.** Select a line to see where it is on the page.
- **Keeps every version.** The original file never changes, corrections are stored apart from the
  OCR output, and reading a document again keeps the earlier result.
- **Says what to check.** Pages with a warning, and pages you flag, stay on a "To check" list until
  a person has checked them.
- **Searches Thai and English** text, corrections and file names, ignoring spaces.
- **Processes a folder** from the command line and writes a manifest and a quality report.

## Accuracy

I measured two private sets of real images, 30 pages each, on a PC without a GPU. The numbers are
the share of characters read wrong, so lower is better.

| Images | Tesseract 5 | OpenThai OCR Text |
|---|---|---|
| Phone screenshots | 13.7% | **9.4%** |
| Photographed slides | 50.1% | **4.7%** |

**Before you quote these numbers:** an AI assistant transcribed the reference text and compared it
with the images line by line. I looked through all 60 pages, but only quickly. The numbers leave
out formulas and charts, and neither set has invoices, forms or paper scans.

Formula reading was tried on the same pages. It returned 24 formulas, and 23 were right when an AI
assistant compared them with the images. It often misses single symbols inside a sentence, and those
misses are not counted. Check names, dates, numbers and formulas against the original before you use them.

[docs/benchmark.md](docs/benchmark.md) has the method, the timings and the Typhoon OCR results.

## Install

You need Docker with Compose v2.

### Recommended: OpenThai with formula reading

```bash
git clone https://github.com/Ratthabhumi/OCR_Center.git && cd OCR_Center
cp .env.pilot.example .env      # then set the password and keys in it
docker compose up -d --build
```

Open <http://localhost:8000>. The build downloads the models, about 260 MB. Tesseract takes over any page
OpenThai cannot read. The [operator guide](docs/operations.md) covers settings, updates, backups and
troubleshooting.

### Quick look: Tesseract only

Download `docker-compose.yml` from the
[releases page](https://github.com/Ratthabhumi/OCR_Center/releases) into an empty folder and run
`docker compose up -d`. The released image does not contain OpenThai or the formula models.
[docs/install.md](docs/install.md) has the details.

Both installs keep documents in Docker volumes, so they survive `docker compose down` and `up`.

<details>
<summary>Run from source, without Docker</summary>

On Ubuntu or Debian with PostgreSQL already running. This also reads with Tesseract.

```bash
sudo apt-get install tesseract-ocr tesseract-ocr-tha tesseract-ocr-eng
python -m venv .venv && . .venv/bin/activate && pip install -e '.[dev]'
createdb -h 127.0.0.1 -U postgres ocr_center
export OCR_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/ocr_center
ocr-center --port 8000
```

</details>

## Use it from code

### REST API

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

`/result` has the OCR text and the corrected text of each page, with a position and confidence for
each OCR line. `/result.md` and `/result.txt` always return the OCR text. If API keys are set, add
`-H "Authorization: Bearer <key>"`. Every endpoint is in [docs/api.md](docs/api.md), and the running
app has interactive docs at `/docs`.

### AI assistants (MCP)

```bash
# Claude Code, with the service running
claude mcp add --transport http ocr-center http://localhost:8000/mcp
```

The seven tools are `document_upload`, `document_status`, `document_get`, `document_ocr`,
`document_search`, `document_list` and `document_delete`. They use the same documents as the web UI
and the REST API. [docs/mcp.md](docs/mcp.md) also covers stdio and other clients.

### A folder of files

```bash
python scripts/ocr_intake.py /path/to/images --out /path/to/output
```

The script goes through the REST API and does not write to the source folder. Exact duplicates are
processed once, and files it cannot read are listed as skipped. The output contains the extracted
text, so keep it out of Git if the images are private.

## How it works

<p align="center"><img src="docs/assets/architecture.svg" alt="OCR_Center architecture diagram" width="860"></p>

One Python process runs the web UI, REST API, MCP endpoint and OCR worker. PostgreSQL holds the
results and the job queue. After a crash, interrupted jobs are queued again at startup.

1. The upload is stored unchanged with its SHA-256.
2. If a PDF page has a usable text layer, that text is used without OCR. Thai text layers are
   sometimes corrupted, so each page is checked, and a bad one goes to OCR with a warning.
3. Other pages go to the selected engine. OpenThai gets the page as it is. For Tesseract, small pages
   are upscaled and noisy ones denoised first.
4. Every page records which engine read it.

<details>
<summary>How Tesseract picks a language and retries</summary>

In `auto` mode, OCR runs as `tha+eng` first. If at least 5% of the Thai and Latin letters are Thai,
that result is kept. If not, the page is also read as `eng`, and the English result wins unless its
mean confidence is more than 2 points lower.

A page with no text, or mean confidence below 50, gets one retry at 2x size if the image is narrower
than 3000 pixels. The retry replaces the first result if it finds more lines or scores more than 5
points higher.

</details>

| Part | Choice | Reason |
|---|---|---|
| OCR | OpenThai OCR Text, with Tesseract 5 as the fallback | Fewest errors on my images at about the same speed as Tesseract, without a GPU |
| API | Python 3.11+, FastAPI | Generates the OpenAPI docs from the code |
| Database | PostgreSQL 16 | Also runs the job queue, so there is no Redis or Celery |
| Search | `pg_trgm` on text with spaces removed | Thai has no spaces between words, so word-based search does not work well |
| PDF | pypdfium2, pikepdf, img2pdf | pypdfium2 reads and renders pages; the other two build the searchable PDF |
| Web UI | Plain JavaScript modules and one style sheet | No build step and no packages to update |
| Files | Local disk | Enough for one machine |

Without settings, the app reads with Tesseract, which needs no extra model. The engine sits behind a
small adapter in [`ocr_center/engines/`](ocr_center/engines/__init__.py).
[docs/architecture.md](docs/architecture.md) covers the data model and trade-offs.

## What it does not do

- **Charts:** you get the printed words and axis numbers, not the values of lines or bars. Small or
  vertical labels are often wrong.
- **Tables:** they come out as lines of text. OpenThai reads row by row, so wrapped cells get mixed.
- **Fields:** it does not pick out an invoice number, date or total.
- **Handwriting** is not supported.
- **Photos:** there is no deskew, perspective correction or cropping. Tesseract struggles with small
  text, dark or busy screenshots, and angled photos.
- **Corrections** apply to a whole page, not to single lines.
- **Formulas in the live demo** are not read reliably, because the free host has too little memory for the
  models. PDF pages with their own text layer skip formula reading too.
- **ChatGPT connectors** need a public HTTPS endpoint with OAuth, which I have not built.

## Security

**Run a normal install on your own machine or a private network only.** With no API keys set there is
no authentication, so Docker Compose binds to `127.0.0.1`.

- Each API key belongs to one tenant. Asking for another tenant's document returns 404, and tests
  cover this over REST and MCP.
- Uploads have size and page limits. REST and MCP share one rate limit per tenant, kept in memory.
- HTTPS setup, user accounts, key rotation, monitoring and malware scanning are not in place.
- Backups run only when you start or schedule them, and they are not encrypted.

The demo mode is the one setup I made for public access, and [docs/demo.md](docs/demo.md) lists what it
does not protect against. [SECURITY.md](SECURITY.md) has the full list and explains how to report a problem.

## Tests

```bash
pytest -q                      # 95 tests with real PostgreSQL and Tesseract; 3 need the OCR models
python scripts/verify_e2e.py   # 24 checks against a running service
python scripts/check_ui.py http://localhost:8000   # the web UI in a real browser (pip install -e '.[ui]')
```

GitHub Actions runs these on every push. It also builds the Docker setups with Tesseract and with
OpenThai, tests a restart, a backup and restore, and an upgrade from 0.1.0, and runs the demo with
0.1 CPU and 512 MB.

The tests use synthetic documents. They show that the software works, not how accurate it is on real
ones. [docs/VERIFICATION.md](docs/VERIFICATION.md) has a recorded run.

## Documentation

| | |
|---|---|
| [Operator guide](docs/operations.md) | Install, update, back up and restore |
| [Installation](docs/install.md) and [settings](docs/configuration.md) | Other ways to install, and every setting |
| [REST API](docs/api.md) and [MCP](docs/mcp.md) | Endpoints and tools |
| [Architecture](docs/architecture.md) | Data model and trade-offs |
| [Benchmark](docs/benchmark.md) | Method, results and limits |
| [Live demo](docs/demo.md) | How the demo is limited |
| [Changelog](CHANGELOG.md) and [contributing](CONTRIBUTING.md) | Changes, and branch naming rules |

## Project ownership and credits

I'm Ratthabhumi Peansukmanee ([@Ratthabhumi](https://github.com/Ratthabhumi)), the
project owner and engineering lead. I decide the product scope, architecture and
technology, set the engineering direction, and handle testing and acceptance. I also
run and validate it on my own machine.

I built this with AI assistance. Claude (Anthropic) wrote much of the code under my
direction, which is why it appears in the commit history.

It depends on Tesseract, PDFium, pikepdf, img2pdf, FastAPI, the MCP Python SDK, psycopg and
PostgreSQL. The optional models are OpenThai OCR Text, PP-DocLayoutV3 and Pix2Text MFR. Changes are listed in [CHANGELOG.md](CHANGELOG.md), and the branch naming rules are
in [CONTRIBUTING.md](CONTRIBUTING.md).

Copyright © 2026 Ratthabhumi Peansukmanee. All rights reserved. You can install
and run it to evaluate it. Commercial use and redistribution need my permission. See [LICENSE](LICENSE).

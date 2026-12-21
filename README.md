# OCR_Center

A project to make text in images and PDFs easier to work with, mainly in Thai and English.

[![CI](https://github.com/Ratthabhumi/OCR_Center/actions/workflows/ci.yml/badge.svg)](https://github.com/Ratthabhumi/OCR_Center/actions/workflows/ci.yml)

OCR_Center extracts text and structured data from screenshots, photographed
slides, chat and social media images, charts, infographics, and scanned or
digital PDFs. It has a web UI, a REST API and MCP tools.

It works, and I run it with Docker Compose on my own machine. It is not ready to
be exposed to the internet. See [Known limitations](#known-limitations) and
[Security](#security).

## Why I built this

I often needed to extract text from screenshots, photographed slides and PDF
files. Doing it by hand was slow, and existing OCR tools did not always handle
Thai and English content the way I needed.

I built it around a simple idea: keep the original file, make the extracted text
useful, and let people correct mistakes without losing the original OCR result.

## Screenshots

These come from the running app. The document shown is one of the synthetic test
files in `samples/`.

| Document list and OCR text | Lines with confidence scores |
|---|---|
| ![OCR result for a noisy, rotated Thai/English scan](docs/screenshots/ocr-result-text.png) | ![Page lines with confidence scores](docs/screenshots/ocr-lines-confidence.png) |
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

The web UI, REST API, MCP endpoint and OCR worker run in one Python process. REST
and MCP call the same service code, so a document uploaded through one can be read
through the other.

1. An upload is stored unchanged, and its SHA-256 is recorded.
2. The document row in PostgreSQL is also the job. A worker thread claims it, and
   jobs interrupted by a crash are queued again at startup.
3. If a PDF page has a usable text layer, I use that text and skip OCR. Thai PDFs
   sometimes have a corrupted text layer, so each page is checked. A bad page goes
   to OCR with a warning.
4. Other pages are upscaled if they are small, or denoised if they are noisy, and
   then read by Tesseract.
5. In `auto` mode an OCR page is read as `tha+eng` first. If Thai makes up at least
   5% of the Thai and Latin letters found, that result is kept. Otherwise the page
   is also read as `eng`, and the English result is used if its mean confidence is
   no more than 2 points below the `tha+eng` one.
6. An OCR page is retried once at 2x size if it has no text or its mean confidence
   is below 50, and the image is narrower than 3000 pixels at that point. The retry
   uses the language picked in step 5. It is kept only if it finds more lines or its
   confidence is more than 5 points higher.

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

## OCR testing and results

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

## REST API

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

## MCP integration

AI assistants that support MCP can use the same documents through seven tools:
`document_upload`, `document_status`, `document_get`, `document_ocr`,
`document_search`, `document_list` and `document_delete`.

```bash
# Claude Code, with the service running
claude mcp add --transport http ocr-center http://localhost:8000/mcp
```

It also runs over stdio. [docs/mcp.md](docs/mcp.md) has the setup for both.
Corrections are not available over MCP yet: `document_ocr` returns the OCR text.

## Run locally

With Docker Compose:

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

## Configuration

Settings are environment variables, or lines in a `.env` file.

| Variable | Default | Purpose |
|---|---|---|
| `OCR_DATABASE_URL` | `postgresql://postgres@127.0.0.1:5432/ocr_center` | PostgreSQL connection |
| `OCR_DATA_DIR` | `./data` | Where files are stored |
| `OCR_API_KEYS` | empty | `key:tenant` pairs, separated by commas. Empty means no authentication |
| `OCR_ALLOWED_HOSTS` | empty | Extra host names allowed to call `/mcp` |
| `OCR_WORKERS` | `1` | OCR worker threads |
| `OCR_MAX_UPLOAD_MB` | `50` | Upload size limit |
| `OCR_MAX_PAGES` | `300` | Page limit per document |
| `OCR_DEFAULT_LANGUAGE` | `auto` | `auto`, or a Tesseract language such as `eng` or `tha+eng` |
| `OCR_RATE_LIMIT_PER_MIN` | `240` | REST requests per minute per tenant; `0` turns it off |
| `OCR_MAX_ATTEMPTS` | `3` | Attempts before a crashing job is marked failed |
| `OCR_TESSDATA_DIR` | unset | Folder with other Tesseract models |

Two things to know:

- `docker-compose.yml` passes only `OCR_API_KEYS`, `OCR_ALLOWED_HOSTS`,
  `OCR_WORKERS`, `OCR_MAX_UPLOAD_MB` and `OCR_DB_PASSWORD` from `.env`. To change
  another setting in Docker, add it to that file.
- [`.env.example`](.env.example) sets `OCR_DEFAULT_LANGUAGE=tha+eng`. Remove that
  line if you copy the file and want `auto`.

## Testing

```bash
pytest -q                      # 19 tests, using real PostgreSQL and Tesseract
python scripts/verify_e2e.py   # 24 checks against a running service
```

GitHub Actions runs both on every push. It also builds the Docker Compose setup,
processes a file and checks that the result is still there after a restart.

The 24 checks cover Thai and English extraction, a 40-page scanned PDF (152 MB peak
server memory), recovery after a crash, MCP over HTTP and stdio, and tenant isolation. A
recorded run is in [docs/VERIFICATION.md](docs/VERIFICATION.md).

These tests use synthetic documents from `scripts/make_samples.py`. They show that
the software works. They do not show how accurate it is on real documents.

## Known limitations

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

## Security

**Run this on your own machine or a private network only.**

- Each API key maps to a tenant. Document queries and file paths are scoped to that
  tenant, and asking for another tenant's document returns 404. Tests cover this over
  REST and MCP.
- With no API keys set, there is no authentication. Docker Compose binds to
  `127.0.0.1` for that reason.
- Uploads have size and page limits, and original files are never modified.
- The rate limit covers the REST API only. It is kept in memory, so it is not shared
  between processes.

HTTPS setup, user accounts, key rotation, tested backups, monitoring and malware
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
PostgreSQL. Changes are listed in [CHANGELOG.md](CHANGELOG.md).

Copyright © 2026 Ratthabhumi Peansukmanee. All rights reserved. You can read the
source to evaluate it, but no license to use, copy, modify or distribute it is
granted.

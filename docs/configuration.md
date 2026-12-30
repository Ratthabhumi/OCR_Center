# Configuration

Settings are environment variables, or lines in a `.env` file.

| Variable | Default | Purpose |
|---|---|---|
| `OCR_DATABASE_URL` | `postgresql://postgres@127.0.0.1:5432/ocr_center` | PostgreSQL connection |
| `OCR_DATA_DIR` | `./data` | Where files are stored |
| `OCR_API_KEYS` | empty | `key:tenant` pairs, separated by commas. Empty means no authentication |
| `OCR_ALLOWED_HOSTS` | empty | Extra host names allowed to call `/mcp`, and the whole service when there are no API keys |
| `OCR_ENGINE` | `tesseract` | `tesseract`, or `openthai` with Tesseract as the fallback for each page. The app does not start if the OpenThai model is missing |
| `OCR_OPENTHAI_DIR` | `/opt/openthai` | Folder with the OpenThai model |
| `OCR_OPENTHAI_LOW_MEMORY` | `false` | For a host with 512 MB: runs OpenThai on ONNX Runtime with one thread and shrinks pages above 6 megapixels. On Linux also set `MALLOC_ARENA_MAX=2` and `MALLOC_TRIM_THRESHOLD_=100000`, or freed memory is not returned |
| `OCR_FORMULAS` | `false` | Reads formulas as LaTeX and keeps chart labels apart from the text. Needs `OCR_ENGINE=openthai` and the formula models; the app does not start without them |
| `OCR_SECOND_READ` | `false` | Tesseract also reads every page and fills in numbers and English words OpenThai left out, with a warning on the page. Needs `OCR_ENGINE=openthai`. Adds about 1 to 5 seconds a page |
| `OCR_FORMULAS_DIR` | `/opt/formulas` | Folder with the formula models |
| `OCR_WORKERS` | `1` | OCR worker threads |
| `OCR_MAX_UPLOAD_MB` | `50` | Upload size limit |
| `OCR_MAX_PAGES` | `300` | Page limit per document |
| `OCR_DEFAULT_LANGUAGE` | `auto` | `auto`, or a Tesseract language such as `eng` or `tha+eng` |
| `OCR_RATE_LIMIT_PER_MIN` | `240` | REST and MCP requests per minute per tenant; `0` turns it off |
| `OCR_MAX_ATTEMPTS` | `3` | Attempts before a crashing job is given up. Restarts during the job count |
| `OCR_MAX_PAGE_PIXELS` | `60000000` | Larger PDF pages are rendered at a lower resolution |
| `OCR_DEMO_MODE` | `false` | Anonymous public demo, see [demo.md](demo.md) |
| `OCR_CLIENT_IP_HEADER` | empty | Demo only: header with the client IP. Use one the proxy overwrites, not `X-Forwarded-For` |
| `PORT` | `8000` | Listening port when `--port` is not given |
| `OCR_TESSDATA_DIR` | unset | Folder with other Tesseract models |

## Which engine runs where

| Setup | Engine | Why |
|---|---|---|
| Local pilot: [`.env.pilot.example`](../.env.pilot.example) | OpenThai with formula reading, then Tesseract for a page it cannot read | Fewer errors on photos and screenshots in [my benchmark](benchmark.md) |
| No settings: released image or source | Tesseract | Works without a model download |
| Public demo: [`render.yaml`](../render.yaml) | OpenThai in low-memory mode, then Tesseract | Fits the free plan, see [demo.md](demo.md) |

`GET /health` shows the selected engine, and `fallback_engine` when there is one. What read a document is
in its result, page by page. Typhoon OCR was only benchmarked and cannot be selected.

## Two things to know

- `docker-compose.yml` passes only the settings listed in the first two parts of
  [`.env.example`](../.env.example). To change another one in Docker, add it to that file.
- `OCR_DB_PASSWORD`, `OCR_VERSION` and `OCR_PORT` are for Docker Compose only.

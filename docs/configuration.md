# Configuration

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
- [`.env.example`](../.env.example) sets `OCR_DEFAULT_LANGUAGE=tha+eng`. Remove that
  line if you copy the file and want `auto`.

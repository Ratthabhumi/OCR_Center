# Local installation

The [license](../LICENSE) covers evaluation only.

You need Docker with Compose v2. The image is built for `linux/amd64`; Apple Silicon
and other ARM machines run it through emulation, which is slower.

## Install

1. Download `docker-compose.yml` from the [releases page](https://github.com/Ratthabhumi/OCR_Center/releases)
   into an empty folder.
2. Start it there:

   ```bash
   docker compose up -d
   ```

3. Open <http://localhost:8000>. `samples.zip` on the same page has synthetic files to try.

To change settings, download `env.example`, save it as `.env` next to
`docker-compose.yml`, edit it and run `docker compose up -d` again. Set
`OCR_DB_PASSWORD` before the first start, because PostgreSQL stores it in its volume.

To run your own code instead of the released image, clone the repository and use
`docker compose up -d --build`.

## Where the data is

Documents, results and corrections are in two Docker volumes, `pgdata` and `files`.
They survive `docker compose down`, restarts and upgrades.

## Back up and restore

From a clone of the repository (Linux, macOS, or Git Bash on Windows):

```bash
scripts/backup.sh ../ocr-backup      # stops the app for a moment; the folder must be new
scripts/restore.sh ../ocr-backup     # only into an install without documents
```

The backup holds your documents unencrypted. Keep it private, and keep a copy on another disk.

## Use the OpenThai engine (optional)

It read photographed slides and screenshots better than Tesseract in
[my benchmark](benchmark.md). It runs on your machine. In a clone, add this to `.env`:

```
WITH_OPENTHAI=1
OCR_ENGINE=openthai
```

Then run `docker compose up -d --build`. The build downloads the model (about 8 MB) from
Hugging Face and checks its hashes. If the engine fails on a page or finds no text, that
page goes to Tesseract with a warning. To go back, set `OCR_ENGINE=tesseract`. The
searchable PDF always uses Tesseract.

## Upgrade

Download the new `docker-compose.yml`, then:

```bash
docker compose pull && docker compose up -d
```

The database schema is updated at startup. There is no downgrade path, so make a backup first.

## Remove

```bash
docker compose down      # stop, keep the data
docker compose down -v   # stop and delete all documents
```

## Before you open it to other machines

The port is bound to `127.0.0.1` because there is no authentication by default. Read
[SECURITY.md](../SECURITY.md) first.

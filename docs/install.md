# Local installation

**For regular use, follow the [operator guide](operations.md)**: it sets up OpenThai, the recommended engine.
This page starts with the quickest install, which has Tesseract only.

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

## Use the OpenThai engine (recommended)

It read photographed slides and screenshots better than Tesseract in
[my benchmark](benchmark.md). It runs on your machine. In a clone:

```bash
cp .env.pilot.example .env   # keep your own lines if you already have a .env
docker compose up -d --build
```

The released image has no OpenThai model, so this one is built on your machine. The build downloads the model (about 8 MB) from
Hugging Face and checks its hashes. If the engine fails on a page or finds no text, that
page goes to Tesseract with a warning. Documents that are already stored keep their text until you
press **Read again**. To go back, set `OCR_ENGINE=tesseract` and run `docker compose up -d`.

### Formulas and charts

The pilot settings also turn on formula reading (`OCR_FORMULAS=true` and `WITH_FORMULAS=1`). The build then downloads two more
models, about 250 MB: PP-DocLayoutV3 (Apache-2.0) and Pix2Text MFR 1.5 (MIT). A formula comes out as LaTeX between
`$` signs, and the review screen draws it. Without the two lines everything else works as before.

## Upgrade

With OpenThai, follow the [operator guide](operations.md#6-update) instead. Otherwise, download the new `docker-compose.yml`, then:

```bash
docker compose pull && docker compose up -d
```

The database schema is updated at startup. There is no downgrade path, so make a
[backup](operations.md#4-back-up) first.

## Remove

```bash
docker compose down      # stop, keep the data
docker compose down -v   # stop and delete all documents
```

## Before you open it to other machines

The port is bound to `127.0.0.1` because there is no authentication by default. Read
[SECURITY.md](../SECURITY.md) first.

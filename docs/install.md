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

## Upgrade

Download the new `docker-compose.yml`, then:

```bash
docker compose pull && docker compose up -d
```

The database schema is updated at startup. There is no downgrade path, and I have not
tested a backup and restore procedure, so keep your original files.

## Remove

```bash
docker compose down      # stop, keep the data
docker compose down -v   # stop and delete all documents
```

## Before you open it to other machines

The port is bound to `127.0.0.1` because there is no authentication by default. Read
[SECURITY.md](../SECURITY.md) first.

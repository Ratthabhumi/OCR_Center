# Security policy

## Status

OCR_Center is a pre-release MVP. A normal install is **not hardened for public internet
exposure**. The only setup meant for that is the [demo mode](docs/demo.md), which has
anonymous sessions, hard limits and automatic deletion. Run it on localhost or a private network until the items under
"Not implemented yet" are done and verified.

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use GitHub's private
reporting: **Security → Report a vulnerability** on
<https://github.com/Ratthabhumi/OCR_Center/security/advisories/new>.

Include what you found, how to reproduce it, and the affected version or commit.
Expect an acknowledgement within a few days; this is a solo-maintained project
and there is no formal SLA.

## What is in place

- API-key authentication on REST and MCP, compared in constant time.
- Each key maps to exactly one tenant; tenant ID is enforced in every SQL query
  and in the storage path. Cross-tenant access returns 404. Covered by tests over
  REST and MCP.
- Uploads: file type detected from content, size limit (`OCR_MAX_UPLOAD_MB`),
  page limit (`OCR_MAX_PAGES`), per-page OCR timeout. Request bodies over the limit are cut off
  while they are being read.
- Original files are never modified or executed.
- MCP over HTTP validates the `Host` header (`OCR_ALLOWED_HOSTS`) against DNS
  rebinding; local-path uploads are refused over HTTP.
- One per-tenant rate limit for REST and MCP (default 240 per minute, in memory).
- Without API keys, only local host names are answered (DNS rebinding).
- Docker Compose binds the app to `127.0.0.1`.
- Repository: secret scanning and push protection enabled.

## Not implemented yet

- Per-tenant quotas, and a rate limiter shared between replicas (a per-process request limit exists)
- HTTPS termination / reverse-proxy deployment configuration
- User accounts, OAuth, key rotation and management (keys live in an environment variable)
- Backup encryption, and backups that schedule themselves (the scripts are tested in CI; the
  [operator guide](docs/operations.md) shows how to schedule them)
- Structured audit logging, metrics and alerting
- Malware scanning of uploads, automatic retention limits
- Independent security review

## Configuration advice

- Set `OCR_API_KEYS` to long random values before exposing the port to anything
  other than your own machine. Never commit `.env`.
- Change the default `OCR_DB_PASSWORD` in `docker-compose.yml` environments you
  share with others.
- An API key identifies a team, not a person. It does not expire. To withdraw one, remove it from
  `OCR_API_KEYS` and run `docker compose up -d`.
- Use HTTPS (a reverse proxy) as soon as the service is reachable from another machine.

## Documents and personal data

Documents stay on the machine that runs OCR_Center, unencrypted, until someone deletes them. Deleting a
document removes its file, all results and corrections, but not copies in backups. Backups are not
encrypted either. See [the operator guide](docs/operations.md#personal-data).

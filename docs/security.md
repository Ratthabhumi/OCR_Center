# Security status (not production-ready)

Verified by tests or by running the Docker Compose stack on the owner's machine:
- API-key auth (constant-time compare), one tenant per key; other tenants get 404 on REST and MCP (tests).
- Upload size limit (413) and magic-byte type check (415); filenames are never used as paths.
- Per-tenant rate limit, `OCR_RATE_LIMIT_PER_MIN` (default 240, 0 = off), in memory, single process (test).
- Delete removes DB rows and files (test). Human corrections are tenant-scoped and cascade-deleted.
- Compose binds the port to 127.0.0.1; dev mode (no keys) is announced in logs and `/health`.

Not done (blockers before any public exposure):
- No HTTPS/reverse-proxy config. API keys live in an environment variable; no rotation or per-user accounts. MCP has no OAuth.
- No tested backup/restore for PostgreSQL and the file volume. No metrics or alerting; logs are plain stdout.
- The rate limiter is per process (not shared across replicas). No upload virus scanning or retention policy.
- Web UI does not yet show corrections or quality status (API only).

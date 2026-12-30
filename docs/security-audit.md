# Security audit, December 2026

Scope: this repository at the commit of the final validation pull request. I read all of `ocr_center/`, ran the tests below, and checked the Docker Compose setup with two tenants. This is a self-review by the project's AI-assisted workflow, not an independent audit or a certification.

**Result: no open critical or high finding for a private pilot** (one machine or a private network, API keys set). A public deployment is still NO-GO; see the last section.

Severity assumes a private install. "Reproduced" means a test failed on the old code in [CI run 51147581864](https://github.com/Ratthabhumi/OCR_Center/actions/runs/51147581864) and passes now ([`tests/test_hardening.py`](../tests/test_hardening.py)).

## Fixed

| Severity | Finding | Impact | Fix |
|---|---|---|---|
| High | Without API keys, the REST API answered any `Host` name. Reproduced | A web page open in the user's browser could point its own name at 127.0.0.1 (DNS rebinding) and read, change or delete every document | Without keys, only `localhost`, `127.0.0.1`, `[::1]` and `OCR_ALLOWED_HOSTS` are answered |
| Medium | MCP calls were not rate limited. Reproduced | One key could flood the service through `/mcp` and get around the REST limit | REST and MCP share one budget per tenant |
| Medium | Saving a correction overwrote the previous one, and removing it left no trace. Reproduced | Nobody could tell what a "human verified" text had been before | Append-only `correction_events` table and `GET /corrections/history` |
| Medium | A result PostgreSQL could not store left the document in `processing` until a restart. Reproduced | A crafted PDF could leave jobs stuck | The job is retried and then marked failed; NUL is removed from extracted text |
| Medium | Images under 1600 px wide were enlarged 2x or 3x whatever their height. Reproduced | A small, very tall image could use gigabytes of memory | No enlargement above 60 megapixels |
| Low | Security headers were sent in demo mode only. Reproduced | Framing and MIME sniffing were possible; document responses could stay in a browser cache | `nosniff`, `X-Frame-Options`, `Referrer-Policy`, `no-store` on every response, and a CSP on the web page, without inline scripts or styles |
| Low | NUL or invalid Unicode in a correction or search caused a 500. Reproduced | Noise in the logs, no data exposure | 400 `invalid_text` |

## Checked, no finding

| Area | Evidence |
|---|---|
| Tenant isolation, REST | Tenant B gets 404 on all 8 document reads, and on correct, reprocess and delete; list and search are empty. Checked on Docker Compose after start, restart and restore (`scripts/check_deployment.py`) |
| Tenant isolation, MCP | Tenant B gets an error from get, status, ocr and delete. Same script |
| Authentication | No key and a wrong key give 401 on REST and an error on MCP. Keys are compared in constant time |
| SQL injection | Every value is a bound parameter; search wildcards are escaped. Test uses `' OR '1'='1` |
| Path traversal, storage isolation | Files are stored under tenant and document ID, never the uploaded name, and the resolved path must stay inside the storage folder. Test uses `../../etc/passwd` |
| File type and size | Type comes from the content, not the name or header (415). Oversized bodies are cut off while being read (413) |
| MCP local paths | Refused over HTTP; allowed over stdio, where the caller already has the user's access |
| Script injection in the web page | Text is inserted as text nodes; no `innerHTML` with document data |
| Logs | Log calls write IDs, types and counts, not document text or keys. Exception traces can contain file paths |
| CORS | No CORS headers, so other sites cannot read responses |
| Containers | The app runs as a normal user; PostgreSQL has no port on the host; the app port is bound to 127.0.0.1 |
| Secrets in Git | No `.env`, private data or known key pattern in tracked files |

## Open, accepted for a private pilot

| Severity | Finding | What to do |
|---|---|---|
| Medium | API keys are plain text in an environment variable, with no expiry or rotation. Anyone who can read `.env` or run `docker inspect` can read them | Protect the machine account. Hashed keys and rotation before public use |
| Medium | No HTTPS. Keys and documents cross the network unencrypted if the port is opened | Keep it on localhost, or put a TLS proxy in front |
| Medium | Images up to Pillow's limit (about 179 megapixels) are accepted outside demo mode, and Compose sets no memory limit | Only trusted users in the pilot |
| Low | The rate limit is in memory, per process; there is no quota on storage or number of documents | Watch disk use |
| Low | Without API keys, another site can still send a blind upload form to localhost. It cannot read, change or delete anything | Set API keys, also on one machine |
| Low | The web page keeps the API key in `localStorage` | Use it on a personal browser profile |
| Low | Uploads are not scanned for malware; files are never executed, but a user can download the original | Upload trusted files |
| Low | Pillow 13.0.0 has CVE-2026-137940 (crash in `ImageMath`), with no fixed release on 23 December 2026. This project does not call `ImageMath` | Dependabot will offer the update |
| Info | The optional OpenThai engine runs third-party Python code from its model repository | Pinned to one commit, every file hash-checked. I searched it for network, subprocess, `eval` and pickle use and found none |

`pip-audit` found only the Pillow entry above among the installed packages.

### Checked again for 0.2.0

- The new `GET /result/history` is tenant-scoped: another tenant gets 404 (tests and `scripts/check_deployment.py`).
- The searchable PDF is now written in-process by pikepdf and img2pdf instead of a separate OCRmyPDF process. A damaged file ends in a 422 response. Cached copies live in the document's own folder and are deleted with it.
- A document that keeps crashing the service is given up after `OCR_MAX_ATTEMPTS` starts. Before, it was tried again at every start.
- `scripts/verify_reference.py` shows private benchmark pages in a browser. It listens on 127.0.0.1 and refuses other host names (test).
- `backup.sh` makes its folder readable by its owner only (not on Windows). Backups are not encrypted.

## Before public use

Needed and not done: user accounts or OAuth, key management, HTTPS, quotas, monitoring and alerting, encrypted off-machine backups, a retention and privacy policy (PDPA), and an independent review.

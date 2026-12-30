# Deployment verification, December 2026

**Result: a clean Docker Compose install works, survives restarts, and can be backed up and restored.** Verified on the owner's Windows 11 PC (Docker Desktop 4.97.0, engine 29.9.2, scripts run in Git Bash) and on GitHub's Ubuntu 24.04 machines.

On the PC I used a clean clone, a separate project name and port 8200, so the owner's existing install was not touched. It covered the build, start, two tenants, restart, backup, volume removal and restore. The upgrade from 0.1.0 was checked there on 24 December, with the pilot settings and OpenThai. Crash recovery runs in CI, and ran on the PC in a test container.

Every push repeats these steps in [CI](../.github/workflows/ci.yml). First full pass: [run 51149502899](https://github.com/Ratthabhumi/OCR_Center/actions/runs/51149502899).

| Step | How | Result |
|---|---|---|
| Clean build and start, empty volumes | `docker compose up -d --build` | Pass |
| Database created, schema applied at startup | first request succeeds; restart applies it again without error | Pass |
| Health | `GET /health` | Pass |
| Image and scanned 2-page PDF, Thai and English | `scripts/smoke_test.sh`, `scripts/check_deployment.py seed` | Pass |
| REST and MCP return the same text and correction | `check_deployment.py` | Pass |
| `docker compose down`, then `up` | `smoke_test.sh`: text and correction unchanged | Pass |
| `docker compose restart` | `check_deployment.py verify`: originals byte-identical, OCR text unchanged, latest correction applied, full correction history, searchable PDF | Pass |
| Backup, delete all volumes, restore into an empty install | `backup.sh`, `down -v`, `restore.sh`, `verify` | Pass |
| Restore over an install that has documents | `restore.sh` | Refused, as intended |
| Upgrade an install of the released 0.1.0 in place, then read a document again | `scripts/check_upgrade.sh`, CI and the PC | Pass |
| Restore a 0.1.0 backup into the new version | `scripts/check_upgrade.sh`, CI and the PC | Pass |
| Configuration through `.env` variables | API keys, port and engine set from the environment | Pass |
| Crash recovery (`SIGKILL` during a job) | `scripts/verify_e2e.py` | Pass |
| Build with OpenThai | the settings in `.env.pilot.example` | Pass |

## Limits

- The released image has Tesseract only. A pilot with OpenThai is built from the repository, see the [operator guide](operations.md).
- Backups contain documents in plain form and stop the app while they run. The operator schedules them.
- Not tested: ARM machines, macOS, more than one app container.
- Windows clones used to get CRLF line endings, which would break the shell scripts in bash. `.gitattributes` now keeps them LF.

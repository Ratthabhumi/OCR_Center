# Final acceptance, December 2026

## Private pilot: GO, with conditions

A small group of trusted users can use OCR_Center on one machine or a private network if:

1. **It is built from this branch or from `main` after the merge**, not from the published 0.1.0 image, which lacks the fixes.
2. **`OCR_ENGINE=openthai` is on.** With Tesseract alone, slide photos are not usable (47% error).
3. **`OCR_API_KEYS` is set** to long random values and `.env` is kept private.
4. **People check amounts, names and dates against the image** before relying on them.
5. **Backups are made regularly** with `scripts/backup.sh` and copied to another disk.

| Criterion | Result | Evidence |
|---|---|---|
| One engine works reliably on the tested datasets | Pass, provisional | OpenThai: 3.3% error on slides, 9.9% on screenshots, no page above 30%. The reference text is not human-verified. [benchmark.md](benchmark.md) |
| Method and limits documented | Pass | [benchmark.md](benchmark.md) |
| Originals stay intact | Pass | SHA-256 checked after OCR, correction, restart and restore |
| Output traceable to its source | Pass | File hash, page, engine and line boxes in every result |
| Corrections persistent and auditable | Pass | History with time, status and OCR text. It does not record which person made the change |
| Storage and retrieval across restarts | Pass | [deployment-verification.md](deployment-verification.md) |
| Tenant isolation | Pass | Two tenants over REST and MCP |
| No open critical or high security finding | Pass | [security-audit.md](security-audit.md) |
| Docker Compose install reproducible | Pass | Windows 11 PC and Ubuntu CI |
| Tests and CI | Pass | See the pull request |
| Known limitations documented | Pass | [quality-report.md](quality-report.md) |

## Public or commercial production: NO-GO

Still missing: user accounts or OAuth, key management, HTTPS, monitoring and alerting, scheduled off-machine backups, quotas, a privacy and retention policy, an independent security review, and accuracy checked by a person on real invoices, forms and paper scans.

## What the owner needs to do

- Check a sample of the reference text, so the accuracy numbers stop being provisional.
- Decide whether OpenThai becomes the default.
- Review and merge the pull request, then publish a new release.

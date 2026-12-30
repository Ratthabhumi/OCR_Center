# Final acceptance, 24 December 2026

| Use | Verdict |
|---|---|
| **Core product** | **GO.** The whole workflow runs and is tested |
| **Private pilot**, one machine or a private network, trusted users | **CONDITIONAL GO**, see [the conditions](#conditions-for-the-private-pilot) |
| **Public or commercial production** | **NO-GO**, see [what is missing](#public-or-commercial-production-no-go) |

## What the product is

OCR_Center turns Thai and English documents into text that can be checked, corrected, searched and exported. It has a web page, a REST API and an MCP server for AI assistants, over the same stored documents.

- **Input:** PDF, PNG, JPEG, WebP, TIFF and BMP.
- **Output:** text, Markdown, JSON with pages, lines, boxes and scores, and a searchable PDF.
- **Workflow:** upload, read, compare each line with the original, correct, mark as checked, search and export. The original file, the OCR text and the correction are stored apart, and reading again keeps all three.

## Which engine reads

| Setup | Engine | If a page fails or comes back empty |
|---|---|---|
| Local pilot, [`.env.pilot.example`](../.env.pilot.example) | OpenThai OCR Text 2.2, with PP-DocLayoutV3 and Pix2Text MFR 1.5 for formulas | Tesseract 5 reads the page, with a warning on it |
| Public demo, [`render.yaml`](../render.yaml) | OpenThai OCR Text 2.2, low-memory mode | Tesseract 5 reads the page, with a warning on it |
| App without settings | Tesseract 5 | No second engine |

- A PDF page with usable text of its own is not read by any engine, and names none.
- The engine is recorded for every page. The document names every engine that read a page.
- OpenThai ignores the language choice. Only the Tesseract fallback uses it.
- Typhoon was benchmarked and is not in the product.

## Evidence

**Automated** means a test in the repository. **Run** means a script or a browser check on a real install on the owner's PC on 23 and 24 December 2026, with synthetic samples only.

| Criterion | Status | Evidence |
|---|---|---|
| Tests | 82 passed, none skipped | `pytest` with PostgreSQL 16, Tesseract 5.3.0 and the real OpenThai and formula models |
| End to end | Run, 24 of 24 | `verify_e2e.py`, Tesseract: REST, MCP over HTTP and stdio, a 40-page PDF, recovery after `kill -9` |
| Engine and fallback recorded correctly | Automated | [`test_hardening.py`](../tests/test_hardening.py). The new tests fail on the code before this review |
| Originals and OCR text unchanged by corrections | Automated and run | SHA-256 and text compared after correction, restart and restore |
| Corrections and earlier readings kept | Automated and run | `check_deployment.py`, OpenThai |
| Two tenants cannot see each other | Automated and run | REST and MCP |
| Restart, backup and restore | Run with OpenThai | Restored into an empty install. A damaged backup and an install with documents are refused |
| Upgrade from 0.1.0 | Run | `check_upgrade.sh` to the pilot settings: upgraded in place, and a 0.1.0 backup restored |
| Web page | Run with both engines | `check_ui.py`: 9 screens, 5 widths, Thai and English, axe rules for WCAG 2.2 AA. No screen reader or real phone was used |
| Demo mode | Run locally | `check_demo.py`, including session isolation and limits |
| Accuracy | Measured on 60 pages | [benchmark.md](benchmark.md): OpenThai 9.4% error on screenshots and 4.7% on slide photos. An AI assistant compared the reference text with the images line by line on 25 December. The owner looked through it quickly. That excludes formulas and charts |
| Formulas and charts | Small test on the same pages | 23 of the 24 formulas returned were right, compared with the images by an AI assistant; missed ones are not counted. Charts give their printed words and axis numbers, not values. Off in the demo ([details](benchmark.md#formulas-and-charts)) |
| Security | Reviewed in the project, not independently | [security-audit.md](security-audit.md) |

These results are from the PC, not from GitHub CI. CI runs on the pull request. The published 0.2.0 does not contain these changes.

## Known limitations

- **Not implemented:** fields such as invoice number, date or total, tables as structure, handwriting support, user accounts.
- **Not measured:** invoices, forms and paper scans from real use, and the accuracy of names, dates, ID numbers and amounts on their own.
- **A high score is not accuracy.** It says how sure the engine is, and a wrong number can score high.
- The history says when a page was corrected, not by whom.
- One app container only. ARM machines and macOS were not tested.

More in the [quality report](quality-report.md).

## Conditions for the private pilot

1. Use the settings in `.env.pilot.example`, with a random key for every team. Keep `.env` private.
2. Keep the port on the machine or a private network. There is no HTTPS.
3. A person checks names, dates, ID numbers and amounts against the image before anyone relies on them.
4. Back up regularly to another disk and try one restore. Backups are not encrypted.
5. The licence covers evaluation only. Other use needs the owner's permission.

Install: [install.md](install.md). Running it, backup, restore and upgrade: [operations.md](operations.md).

## Public or commercial production: NO-GO

Blockers, most important first:

1. Accuracy checked by a person, on real documents of the kind it will be used for.
2. User accounts or OAuth, and a way to change and withdraw keys.
3. HTTPS.
4. A privacy and retention policy.
5. An independent security review.
6. Encrypted backups off the machine, monitoring and alerts.
7. Quotas, and running more than one app container.

## What the owner does next

1. Review these changes and approve the commit and pull request.
2. Back up the existing install and move it to the pilot settings ([operations.md](operations.md)).
3. For final numbers, compare the reference text line by line with `scripts/verify_reference.py` ([how](benchmark.md#checking-the-reference-text)).

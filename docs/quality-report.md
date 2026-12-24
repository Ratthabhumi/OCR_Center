# Quality report, December 2026

What the validation found in the document pipeline, what was fixed, and what still does not work. OCR accuracy is in [benchmark.md](benchmark.md), security in [security-audit.md](security-audit.md).

## Pipeline check

| Stage | Status | Evidence |
|---|---|---|
| Upload and validation | Pass | Type from content, size and page limits, damaged files rejected or marked failed |
| Original file unchanged | Pass | SHA-256 compared after OCR, corrections, restart and restore |
| PDF pages and page references | Pass | Every result has page numbers; 2-page and 40-page scans tested |
| Empty and failed documents | Pass | `completed_no_text` and `failed` with a reason |
| Boxes and confidence per line | Pass | Present and inside the page. Box accuracy against hand-drawn boxes was not measured |
| Search, Thai and English | Pass | Covers OCR text and corrections |
| Correction kept after restart | Pass | REST, Docker Compose and restore |
| Correction history and verification status | **Was missing, fixed** | Each save or removal is logged with time, status and the OCR text it applied to |
| OCR text unchanged by corrections | Pass | Stored separately |
| Export: TXT, Markdown, JSON, searchable PDF | Pass | TXT, JSON and searchable PDF tested with corrections |
| Reading again keeps the earlier result | **Was missing, fixed** | REST, web page, upgrade from 0.1.0 and restore |
| Tables as structure | **Not supported** | Cells come out as lines of text |

## Defects fixed

Each one has a test that failed before the fix ([run with 11 failures](https://github.com/Ratthabhumi/OCR_Center/actions/runs/51147581864)).

1. Correcting a page twice lost the first correction; removing one lost it completely.
2. A result that could not be saved left the document in `processing` until a restart.
3. A NUL character in a PDF's text triggered defect 2.
4. NUL or invalid Unicode in a correction or search returned a 500 error.
5. MCP returned only the raw OCR text, so an assistant could quote text a person had already corrected. `document_ocr` now also returns `final_text` and `corrected_pages`.
6. Very tall narrow images were enlarged without a limit.
7. Three security defects: host names, MCP rate limit, headers. See the security audit.

Fixed after the validation, for 0.2.0 ([`tests/test_integrity.py`](../tests/test_integrity.py)):

8. Reprocessing replaced the stored result. The earlier one is now kept in `result_history` and shown under Details.
9. A re-read that failed made the document unreadable, corrections included. The earlier result now stays in use, with the reason.
10. The searchable PDF ran Tesseract again whatever engine was selected, and left out corrections. It kept a broken Thai text layer that the app itself had rejected. It is now written from the stored result and the corrections.
11. A document that crashed the service was tried again at every start, without a limit.
12. An older backup could not be restored after a newer version had created its tables.

Fixed in the closure review ([`tests/test_hardening.py`](../tests/test_hardening.py)):

13. A document named the selected engine, not the one that read it. A PDF read only from its own text said "tesseract", and a document that Tesseract had read as the fallback said "openthai". The pages were right, the document was not.
14. An OpenThai result with only blank lines counted as text, so the page did not go to Tesseract.

## Known limitations

- The history records when and what, not who: an API key identifies a team, not a person.
- In the searchable PDF, a line a person added has no position of its own and sits next to the line before it. Spacing between words is approximate.
- A PDF page that already had its own text, and that text was wrong or was corrected, becomes a picture of itself (200 dpi) in the searchable PDF. Otherwise a search would also find the old text. The original file is not changed.
- A PDF with a password or usage restrictions cannot be exported as a searchable PDF.
- Markdown and `/result.txt` are the plain OCR output, without corrections. The text export in the web page and `final_text` have them.
- No fields: invoice number, vendor, date, totals and line items are not picked out. The JSON describes pages, blocks, lines, boxes and scores.
- Corrections cover a whole page of text.
- With Tesseract, a page can look successful and still miss most of its text. On the slide photos no page was empty, yet about half of the text was missing or wrong.
- A high confidence score does not prove that numbers are right. Check amounts against the image.

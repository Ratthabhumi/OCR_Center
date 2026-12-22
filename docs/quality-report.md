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
| Export: TXT, Markdown, JSON, searchable PDF | Pass | TXT and JSON tested with corrections |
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

## Known limitations

- **Reprocessing replaces the stored OCR result.** The earlier OCR text survives only in the history of pages that were corrected.
- The history records when and what, not who: an API key identifies a team, not a person.
- The searchable PDF's text layer always comes from Tesseract and does not include corrections, whichever engine is selected.
- Corrections cover a whole page of text.
- With Tesseract, a page can look successful and still miss most of its text. On the slide photos no page was empty, yet about half of the text was missing or wrong.
- A high confidence score does not prove that numbers are right. Check amounts against the image.

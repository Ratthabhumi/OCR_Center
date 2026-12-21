# Real-data benchmark (RawData screenshots)

**Scope warning.** The owner's RawData folder holds 985 JPGs (966 are 1206x2622 phone screenshots of social posts, trading charts, AI infographics, video frames, Thai/English) and 2 MP4s. It has **no receipts, invoices, forms, scanned PDFs or photographed paper**. These results measure screenshot OCR only. They say nothing about invoices or forms; those categories are untested. 20 exact-duplicate groups (967 unique files) and 22 near-duplicate pairs were found.

**Set.** 30 pages, seeded random sample of unique files (seed 20261221): 22 portrait screenshots, 3 landscape video frames, 5 other sizes. Ground truth is my manual transcription of the main text (UI chrome and tiny text partly omitted), so it is unverified by the owner. Pages, ground truth and outputs are private and stay outside git (`data/benchmark/`, git-ignored). Harness: `scripts/benchmark.py`.

**Engine:** Tesseract 5.3.0 `tha+eng` (Docker image, fast tessdata), CPU, 6 cores.

| Run | Line CER | Thai-line CER | Latin word miss | Reading order | Median s/page |
|---|---|---|---|---|---|
| psm 3, upscale to 1600px (current default) | 0.147 | 0.121 | 0.160 | 0.863 | 5.4 |
| psm 11 | 0.170 | 0.186 | 0.173 | 0.837 | 5.6 |
| psm 3, no upscale | 0.160 | 0.144 | 0.177 | 0.884 | 3.7 |
| psm 3 + auto-invert dark pages | 0.149 | 0.120 | 0.162 | 0.872 | not comparable (parallel runs) |

Line CER = edit distance of each ground-truth line against its best-aligned OCR window / GT characters (robust to untranscribed text). Whole-page CER is 0.66 because of untranscribed text; do not read it as accuracy. Peak memory about 100 MB (tesseract child) plus 81 MB (python). Best pages: clean Thai text cards CER 0.004 to 0.04; worst: tiny-text notebook/chart screenshots and video overlays (0.3 to 0.76).

**Decision.** Keep Tesseract with the current preprocessing; psm 3 beat psm 11, and dark-page inversion gave no gain so it is left off (`AUTO_INVERT=False`). No other engine was retested; PaddleOCR's earlier result is synthetic-only.

**Not measured:** table extraction (no table model exists; the one Thai table page comes out as separate text blocks), bounding-box accuracy (no box ground truth), non-screenshot documents.

## Language selection (`language=auto`, now the default)

For each image the pipeline runs `tha+eng`; if fewer than 5% of the letters are Thai it also runs `eng` and uses that result if its mean confidence is no more than 2 points below the `tha+eng` one (OSD is not used). The language and rationale are stored per page in the result JSON; an explicit `language` overrides it.

| Run (same 30 pages, same settings) | Line CER | Thai-line CER |
|---|---|---|
| fixed `tha+eng` | 0.149 | 0.120 |
| `auto` | 0.148 | 0.120 |

No regression and no measurable gain on this set (it has few English-only text-heavy pages). The owner's slide set (Dataset B, 113 photos) was not available to me, so the claimed benefit on English slides is unmeasured here. A low-confidence/empty page gets one 2x-upscale retry and keeps it only if clearly better; the harness `--invert` option (default off) showed no gain.

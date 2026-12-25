# OCR benchmark: Tesseract 5, OpenThai and Typhoon

**Result, December 2026: OpenThai 2.2 OCR Text is the best fit for a machine without a GPU.** It made fewer errors than Tesseract on both private datasets at about the same speed. Typhoon OCR V2 0.8B was more accurate on screenshots but took 2 to 14 minutes per page on this CPU.

**These numbers are provisional.** The reference text was transcribed by an AI assistant from the images. On 25 December 2026 the owner looked through all 60 pages, but quickly, not line by line ([details](#checking-the-reference-text)). Use them to compare engines, not as a guaranteed accuracy.

## All 60 pages

Error is line CER: wrong characters divided by reference characters. The two datasets are never combined.

| | Tesseract 5.5.6 | OpenThai OCR Text |
|---|---|---|
| **Dataset A: RawData screenshots, 30 pages** | | |
| Line CER | 15.4% | **9.9%** |
| Thai lines / other lines | 14.7% / 15.6% | **8.7% / 10.4%** |
| English pages (13) / mixed pages (17) | 15.2% / 15.5% | **8.9% / 10.6%** |
| Latin words missed | 16.9% | **14.1%** |
| Reading order | **0.88** | 0.86 |
| Median / p95 seconds per page | 2.7 / 8.3 | 3.0 / 15.9 |
| **Dataset B: Quant101 slide photos, 30 pages** | | |
| Line CER | 47.4% | **3.3%** |
| Thai lines (one page only) / other lines | 4.4% / 48.3% | **1.0% / 3.4%** |
| Latin words missed | 52.7% | **6.4%** |
| Reading order | 0.83 | **0.89** |
| Median / p95 seconds per page | 3.1 / 7.6 | **2.3 / 6.1** |
| **Both** | | |
| Empty pages / failed pages | 0 / 0 | 0 / 0 |
| Peak memory | **about 170 MB** | about 815 MB |
| Model size | 5 MB | 8 MB |

OpenThai was better on 23 of 30 pages in A (worse on 6) and on 28 of 30 in B (worse on 2). Resampling the pages gives a 95% interval for the gap of 1.8 to 9.0 points in A and 34 to 55 points in B. Tesseract had 5 pages in A and 20 in B with more than 30% error; OpenThai had none.

Run through the product's own pipeline, the OpenThai adapter gave the same 9.9% and 3.3%. In low-memory mode (ONNX Runtime instead of OpenVINO) it gave 9.6% and 3.0%.

## Typhoon, on 16 pages

At several minutes per page I ran Typhoon on 8 pages of each dataset, chosen before seeing its results: the table pages, and in A a random draw. All engines are compared on those same pages.

| Line CER | Tesseract | OpenThai | Typhoon 0.8B |
|---|---|---|---|
| A, 8 pages | 15.6% | 13.0% | **6.1%** |
| A, Thai lines | 18.6% | 14.4% | **10.1%** |
| B, 8 pages | 52.2% | **2.9%** | 3.6% |
| Median seconds per page, A / B | 2.8 / 3.7 | 2.5 / 2.3 | 475 / 354 |

- Typhoon used about 2.4 GB of memory for a 0.8B model. It had no failures and no cut-off answers.
- On one slide it skipped the labels inside a picture (27% error against OpenThai's 1%).
- Its times are pessimistic: the PC was in use and Docker containers were running. A GPU would change the picture.

## Tables, boxes and models not run

- **Table structure:** three table-like pages. Typhoon returned the slide table as HTML with the right 7 rows and 3 columns, and the other two as plain text. Tesseract and OpenThai return text only. OpenThai reads a table row by row, so wrapped cells are interleaved; most of its 29% error on the Thai table page comes from that order, not from wrong characters.
- **Box accuracy was not measured**, because there are no hand-drawn boxes. As a cross-check, on lines both engines read alike, 88% of the Tesseract and OpenThai boxes overlap by at least half.
- **Typhoon OCR V2 2B: not run.** The 0.8B model already took about 6 to 8 minutes per page here, and the PC had 1 to 4 GB of free memory.
- **OpenThai OCR Markdown: not run.** It needs a custom llama.cpp build, and this PC has no C++ compiler installed.

## Formulas and charts

On 16 of the 60 pages the owner noted that formulas, equations, symbols or charts are not covered or not read correctly. I compared the stored OpenThai output with the image on two of them: a simple formula such as max(S_T − K, 0) came out nearly right, the Black–Scholes formulas came out garbled with parts missing, and numbers on chart axes were mixed up. This was not measured, because the reference leaves these parts out. Reading them well would need a model made for formulas.

## Recommendation

1. **Use OpenThai for the pilot**, with Tesseract as the automatic fallback for a page it cannot read. Turn it on with `OCR_ENGINE=openthai` ([install.md](install.md)).
2. **On 23 December 2026 the owner chose OpenThai for the local pilot** ([`.env.pilot.example`](../.env.pilot.example)), knowing that these numbers are provisional. The app without settings stays on Tesseract, which needs no model and little memory. The public demo uses OpenThai in a low-memory mode.
3. Typhoon is benchmark-only and cannot be selected in the app. Reconsider it if a GPU becomes available, or for pages where table structure matters.

| | Licence |
|---|---|
| Tesseract | Apache-2.0 |
| OpenThai 2.2 OCR Text | Apache-2.0 |
| Typhoon OCR V2 | Apache-2.0, plus the OpenTyphoon terms, which I have not reviewed |

## Method

- **Machine:** Intel i5-9500 (6 cores), 24 GB RAM, no usable GPU, Windows 11. All inference was local. No document left the machine.
- **Data:** A is a seeded random sample of unique RawData images (seed 20261221). B is a sample of 30 of the 113 slides (seed 20261223) that deliberately includes 5 slides Tesseract had returned empty before. A contains no paper scans, invoices or forms.
- **Reference text:** the main text of each image. Axis numbers, formulas and tiny interface text are mostly left out, so CER is measured per reference line against the best-matching output, and extra output is not penalised. An engine that invents text is therefore scored too well, and **the numbers say nothing about formulas and charts**.
- **Reproducibility:** the private pages, outputs and a manifest with anonymous IDs and SHA-256 hashes stay in the git-ignored `data/benchmark/`. Manifest SHA-256: `4eb40c9c3b61083651fd174d52a15bcc174cc93af743052e2bb46f4dbf64e30f`.

| Engine | Version and settings |
|---|---|
| Tesseract | 5.5.6 from conda-forge, fast `tha` and `eng` models, product preprocessing, language `auto` |
| OpenThai | `iapp/OpenThai2.2-OCR-Text-20261127` at `81237a7`, OpenVINO, 4 threads, original image |
| Typhoon | `typhoon-ai/typhoon-ocr2-0.8b-GGUF` at `14d8f99`, Q8_0, llama.cpp b13633, 3 to 4 threads, the model card's prompt, temperature 0, at most 4096 output tokens |

```bash
cd scripts
python benchmark_engines.py --engine tesseract --set ../data/benchmark --out ../data/benchmark/out/tesseract-A
python benchmark_engines.py --engine openthai --model <model folder> --set ../data/benchmark/setB --out ../data/benchmark/out/openthai-B
python benchmark_engines.py --engine typhoon --url http://127.0.0.1:8099 --pages 1,6,8 --set ../data/benchmark/setB --out ../data/benchmark/out/typhoon-B
```

## Checking the reference text

The numbers above stop being provisional when a person has compared the reference text with the images line by line. This needs no new OCR run:

```bash
python scripts/verify_reference.py --set data/benchmark          # dataset A, then --set data/benchmark/setB
```

It opens a page on your own machine with the image next to its reference text. Correct the text, then
press **Verified**. A page nobody can judge stays unverified, with a note; it is not removed from the
set. A page counts as verified only while its image and text are exactly what was checked.

Then run the `benchmark_engines.py` commands above again with the same `--out`. Finished pages are not
read again, only scored against the corrected reference. `summary.json` has one block for verified and
one for unverified pages, never a mix, each by language and category, with empty pages, failures, missing
lines and time. Failed and empty pages count as fully wrong.

**State on 25 December 2026:** the owner marked all 60 pages as verified and corrected one line. That took about 9 minutes for 1,041 lines, with many pages at 1 to 5 seconds, so it counts as a quick look and the numbers stay provisional. Scored again against that text, OpenThai stays at 9.9% on A and 3.3% on B, and Tesseract at 15.4% and 47.4%.

If the verified block does not support OpenThai, the choice for the pilot should be made again.

## Earlier Tesseract-only runs

These used Tesseract 5.3.0 in Docker on dataset A.

| Run | Line CER | Thai-line CER | Latin word miss | Reading order | Median s/page |
|---|---|---|---|---|---|
| psm 3, upscale to 1600px (current default) | 0.147 | 0.121 | 0.160 | 0.863 | 5.4 |
| psm 11 | 0.170 | 0.186 | 0.173 | 0.837 | 5.6 |
| psm 3, no upscale | 0.160 | 0.144 | 0.177 | 0.884 | 3.7 |
| psm 3 + auto-invert dark pages | 0.149 | 0.120 | 0.162 | 0.872 | not comparable (parallel runs) |

With `auto` language selection the result was 0.148 (Thai lines 0.120), against 0.149 for fixed `tha+eng`.

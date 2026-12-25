# OCR benchmark: Tesseract 5, OpenThai and Typhoon

**Result, December 2026: OpenThai 2.2 OCR Text is the best fit for a machine without a GPU.** It made fewer errors than Tesseract on both private datasets at about the same speed. Typhoon OCR V2 0.8B was more accurate on screenshots but took 2 to 14 minutes per page on this CPU.

**How far to trust the numbers.** On 25 December 2026 an AI assistant compared the reference text of all 60 pages with the images line by line and corrected 25 pages. The owner had looked through all 60 pages before that, quickly. No person has compared every line ([details](#checking-the-reference-text)). You can cite the numbers for these 60 pages with that note. They do not predict the accuracy on other kinds of documents.

## All 60 pages

Error is line CER: wrong characters divided by reference characters. The two datasets are never combined.

| | Tesseract 5.5.6 | OpenThai OCR Text |
|---|---|---|
| **Dataset A: RawData screenshots, 30 pages** | | |
| Line CER | 13.7% | **9.4%** |
| Thai lines / other lines | 16.4% / 13.0% | **8.0% / 9.8%** |
| English pages (13) / mixed pages (17) | 16.6% / 12.0% | **11.9% / 7.9%** |
| Latin words missed | 14.4% | **12.7%** |
| Reading order | **0.86** | 0.85 |
| Median / p95 seconds per page | 2.7 / 8.3 | 3.0 / 15.9 |
| **Dataset B: Quant101 slide photos, 30 pages** | | |
| Line CER | 50.1% | **4.7%** |
| Thai lines (one page only) / other lines | 4.2% / 51.0% | **0.9% / 4.7%** |
| Latin words missed | 56.6% | **8.0%** |
| Reading order | 0.81 | **0.88** |
| Median / p95 seconds per page | 3.1 / 7.6 | **2.3 / 6.1** |
| **Both** | | |
| Empty pages / failed pages | 0 / 0 | 0 / 0 |
| Peak memory | **about 170 MB** | about 815 MB |
| Model size | 5 MB | 8 MB |

OpenThai was better on 22 of 30 pages in A (worse on 7) and on 28 of 30 in B (worse on 2). Resampling the pages gives a 95% interval for the gap of 1.1 to 8.7 points in A and 35 to 55 points in B. Tesseract had 6 pages in A and 20 in B with more than 30% error; OpenThai had none.

Run through the product's own pipeline, the OpenThai adapter gave the same 9.4% and 4.7%. In low-memory mode (ONNX Runtime instead of OpenVINO), which the public demo uses, it gave 9.2% and 4.5%.

## Typhoon, on 16 pages

At several minutes per page I ran Typhoon on 8 pages of each dataset, chosen before seeing its results: the table pages, and in A a random draw. All engines are compared on those same pages.

| Line CER | Tesseract | OpenThai | Typhoon 0.8B |
|---|---|---|---|
| A, 8 pages | 15.3% | 12.0% | **5.8%** |
| A, Thai lines | 19.1% | 12.3% | **10.5%** |
| B, 8 pages | 52.4% | **2.9%** | 3.6% |
| Median seconds per page, A / B | 2.8 / 3.7 | 2.5 / 2.3 | 475 / 354 |

- Typhoon used about 2.4 GB of memory for a 0.8B model. It had no failures and no cut-off answers.
- On one slide it skipped the labels inside a picture (27% error against OpenThai's 1%).
- Its times are pessimistic: the PC was in use and Docker containers were running. A GPU would change the picture.

## Tables, boxes and models not run

- **Table structure:** three table-like pages. Typhoon returned the slide table as HTML with the right 7 rows and 3 columns, and the other two as plain text. Tesseract and OpenThai return text only. OpenThai reads a table row by row, so wrapped cells are interleaved; most of its 29% error on the Thai table page comes from that order, not from wrong characters.
- **Box accuracy was not measured**, because there are no hand-drawn boxes. As a cross-check, on lines both engines read alike, 88% of the Tesseract and OpenThai boxes overlap by at least half.
- **Typhoon OCR V2 2B: not run.** The 0.8B model already took about 6 to 8 minutes per page here, and the PC had 1 to 4 GB of free memory.
- **OpenThai OCR Markdown: not run.** It needs a custom llama.cpp build, and this PC has no C++ compiler installed.

## Both engines together

On the synthetic sample invoice, OpenThai left out the quantities 1 and 2 in every version (clean, small, scanned, PDF),
without a warning. Its detector does not see a single digit standing alone, and lower thresholds did not bring both back.
Tesseract read them. With `OCR_SECOND_READ=true` it now fills such gaps:

| | OpenThai alone | With the second read |
|---|---|---|
| Quantities on 5 invoice pages (one synthetic invoice) | 0 of 10 | 10 of 10 |
| Line error, A | 9.4% | 9.3% |
| Line error, B | 4.65% | 4.64% |

It added 27 numbers and words on 11 of the 60 pages. Most were really on the page, a few were misread ("bolow") or stray.
The gain in A is too small to count as an improvement, and the rules were chosen while looking at these same pages.
Formula reading was off. The second read took 2.5 seconds a page on average, against 0.4 to 0.7 for OpenThai. It does not catch
a number that both engines miss, a whole missing line, a missing Thai word, or a digit OpenThai read wrongly. Real
invoices are still not measured.

## Formulas and charts

**Update, 25 December 2026: the local pilot now reads formulas** with two extra models, PP-DocLayoutV3 and Pix2Text MFR 1.5
(`OCR_FORMULAS=true`). I ran all 60 pages again with the product's own pipeline.

| | Without | With formula reading |
|---|---|---|
| Line CER of ordinary text, A / B | 9.4% / 4.7% | 9.3% / 4.4% |
| Formulas returned in A | – | 0 |
| Formulas returned in B, compared with the images by an AI assistant | – | 24 on 9 pages, 23 right |
| Peak memory, Windows | about 1.1 GB | about 1.9 GB |

- The wrong one reads r as Γ. Three of the right ones are cut short: a "ν <" or the word after a semicolon is not in the formula. The Black–Scholes formulas and the CAPM equation came out right.
- **Missed:** single symbols inside a sentence (a Θ at the end of a line), S_T in small print, and equations made of words. There is no
  count of these, so 23 of 24 is not a detection rate.
- The settings were chosen on these same pages. Expect a somewhat lower result on new ones.
- **Time varies with what else the PC does.** The median was 2 to 6 seconds for a page of A and 4 to 11 for a page of B. In Docker,
  five slides with formulas or charts took 6 to 18 seconds each.
- **Charts:** the printed words and axis numbers are read from an enlarged copy and kept apart from the text. Small or
  vertical labels are still often wrong, and no values are read from lines or bars.
- A PDF page with its own text layer does not go through this.
- The public demo leaves it off: it has 512 MB of memory and a tenth of a CPU.

I also tried PP-FormulaNet_plus-L on seven slides. It took about 5 to 10 times as long and made more mistakes on them.

What follows is the finding from before this change.

On 16 of the 60 pages the owner noted that formulas, equations, symbols or charts are not covered or not read correctly. I compared the stored OpenThai output with the image on two of them: a simple formula such as max(S_T − K, 0) came out nearly right, the Black–Scholes formulas came out garbled with parts missing, and numbers on chart axes were mixed up. This was not measured, because the reference leaves these parts out. Reading them well would need a model made for formulas.

## PaddleOCR, on synthetic files only

Before this benchmark I compared Tesseract 5 with PaddleOCR (PP-OCRv5 Thai, on CPU) on synthetic Thai files. Tesseract's character error rate was 0 to 3.3%. PaddleOCR measured 63 to 70% on the synthetic invoices, so I kept Tesseract. PaddleOCR ran with a reduced input size to fit in memory, which may have hurt it, and I have not compared the two on real images. Read it as a result for my setup, not a verdict on PaddleOCR.

## Recommendation

1. **Use OpenThai for the pilot**, with Tesseract as the automatic fallback for a page it cannot read. Turn it on with `OCR_ENGINE=openthai` ([install.md](install.md)).
2. **On 23 December 2026 the owner chose OpenThai for the local pilot** ([`.env.pilot.example`](../.env.pilot.example)), when the reference text had not been checked yet. The check did not change the ranking. The app without settings stays on Tesseract, which needs no model and little memory. The public demo uses OpenThai in a low-memory mode.
3. Typhoon is benchmark-only and cannot be selected in the app. Reconsider it if a GPU becomes available, or for pages where table structure matters.

| | Licence |
|---|---|
| Tesseract | Apache-2.0 |
| OpenThai 2.2 OCR Text | Apache-2.0 |
| PP-DocLayoutV3 | Apache-2.0 |
| Pix2Text MFR 1.5 | MIT |
| Typhoon OCR V2 | Apache-2.0, plus the OpenTyphoon terms, which I have not reviewed |

## Method

- **Machine:** Intel i5-9500 (6 cores), 24 GB RAM, no usable GPU, Windows 11. All inference was local. No document left the machine.
- **Data:** A is a seeded random sample of unique RawData images (seed 20261221). B is a sample of 30 of the 113 slides (seed 20261223) that deliberately includes 5 slides Tesseract had returned empty before. A contains no paper scans, invoices or forms.
- **Reference text:** the readable text of each image. Left out: the phone's status bar, axis numbers, formulas and Greek symbols, slide numbers, the presentation program's own controls, some counters, and text that is blurred, covered or cut off. CER is measured per reference line against the best-matching output, and extra output is not penalised. An engine that invents text is therefore scored too well, and **the numbers say nothing about formulas and charts**.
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

To check the reference text yourself, or to correct it, use this. It needs no new OCR run:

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

**State on 25 December 2026**

1. The owner marked all 60 pages as verified in about 9 minutes and corrected one line. That is a quick look.
2. An AI assistant then compared every line with the image. It corrected 25 pages: two misread Thai words, words that had been guessed under an icon or beyond the edge, and text that was missing, such as two whole emails and a book description. The reference grew from 1,041 to 1,206 lines.
3. Afterwards, reference lines on which both engines agreed with each other but not with the reference were looked at again. None needed a change.

| Line CER | Before | After |
|---|---|---|
| A, Tesseract / OpenThai | 15.4% / 9.9% | 13.7% / 9.4% |
| B, Tesseract / OpenThai | 47.4% / 3.3% | 50.1% / 4.7% |

The 25 corrected pages count as unverified in `summary.json`, because no person has confirmed their new text.

## Earlier Tesseract-only runs

These used Tesseract 5.3.0 in Docker on dataset A, scored against the reference text before it was corrected. Compare them with each other only.

| Run | Line CER | Thai-line CER | Latin word miss | Reading order | Median s/page |
|---|---|---|---|---|---|
| psm 3, upscale to 1600px (current default) | 0.147 | 0.121 | 0.160 | 0.863 | 5.4 |
| psm 11 | 0.170 | 0.186 | 0.173 | 0.837 | 5.6 |
| psm 3, no upscale | 0.160 | 0.144 | 0.177 | 0.884 | 3.7 |
| psm 3 + auto-invert dark pages | 0.149 | 0.120 | 0.162 | 0.872 | not comparable (parallel runs) |

With `auto` language selection the result was 0.148 (Thai lines 0.120), against 0.149 for fixed `tha+eng`.

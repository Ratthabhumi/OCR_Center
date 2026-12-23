"""Repeatable OCR benchmark against a private page set.

The page set lives OUTSIDE git. Layout of --set:

    pages/pNN.png          working copies of the selected pages (never the originals)
    gt.json                {"NN": "ground truth text, one line per text line", ...}
    meta.json  (optional)  {"NN": {"category": "...", "lang": "th|en|mixed"}, ...}

Usage (inside the app container, or anywhere tesseract + the package are installed):

    python scripts/benchmark.py --set /bench --out /out/run1 [--psm 3] [--invert auto|off]

Nothing here uploads anything; outputs go to --out and contain OCR text of the
private pages, so keep --out out of git.

Metrics (all computed here, nothing hand-entered):
  * line_cer     ground-truth lines are matched to the best-aligned window of the OCR
                 text (rapidfuzz partial alignment); CER = edit distance / GT characters,
                 whitespace ignored. Robust to text we did not transcribe.
  * page_cer     whole-page CER against the transcription (penalises extra text, so it
                 is only meaningful where the transcription is complete).
  * wer          word error rate on Latin-only ground truth lines.
  * thai_cer     CER restricted to ground-truth lines that contain Thai.
  * order        fraction of matched GT line pairs that appear in the same order in the OCR.
  * time / peak memory per page.
"""

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

from PIL import Image
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

from ocr_center import pipeline
from ocr_center.engines.tesseract import TesseractEngine
from verify_reference import statuses

THAI = re.compile("[\u0e00-\u0e7f]")
MATCH_MIN = 50  # a GT line counts as "found" for ordering when its alignment score is >= this


def squash(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def line_metrics(gt: str, ocr: str):
    """Return (edits, gt_chars, thai_edits, thai_chars, wer_edits, wer_words, positions)."""
    o = squash(ocr)
    edits = chars = t_edits = t_chars = w_edits = w_words = 0
    positions = []
    for line in gt.split("\n"):
        g = squash(line)
        if len(g) < 2:
            continue
        al = fuzz.partial_ratio_alignment(g, o) if o else None
        window = o[al.dest_start:al.dest_end] if al else ""
        e = Levenshtein.distance(g, window)
        e = min(e, len(g))
        edits += e
        chars += len(g)
        if THAI.search(line):
            t_edits += e
            t_chars += len(g)
        elif re.search("[A-Za-z]", line):
            gw = line.lower().split()
            ow = " ".join(ocr.lower().split())
            # word-level: each GT word found (as a whole word) in the OCR text
            found = sum(1 for w in gw if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", ow))
            w_edits += len(gw) - found
            w_words += len(gw)
        if al and al.score >= MATCH_MIN:
            positions.append(al.dest_start)
    return edits, chars, t_edits, t_chars, w_edits, w_words, positions


def order_score(positions: list[int]) -> tuple[int, int]:
    ok = tot = 0
    for i in range(len(positions)):
        for j in range(i + 1, len(positions)):
            tot += 1
            ok += positions[i] <= positions[j]
    return ok, tot


def main() -> int:
    import resource  # Unix only; the metric functions above are also used on Windows

    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--lang", default="tha+eng")
    ap.add_argument("--psm", type=int, default=3)
    ap.add_argument("--tessdata", default=None)
    ap.add_argument("--label", default="")
    ap.add_argument("--invert", choices=["auto", "off"], default="off")
    ap.add_argument("--min-width", type=int, default=None, help="override pipeline.MIN_OCR_WIDTH (0 = never upscale)")
    ap.add_argument("--dark-mean", type=int, default=None)
    args = ap.parse_args()

    gt = json.loads((args.set / "gt.json").read_text(encoding="utf-8"))
    meta_path = args.set / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    pipeline.AUTO_INVERT = args.invert == "auto"
    if args.min_width is not None:
        pipeline.MIN_OCR_WIDTH = args.min_width
    if args.dark_mean is not None:
        pipeline.DARK_MEAN = args.dark_mean
    engine = TesseractEngine(tessdata_dir=args.tessdata, psm=args.psm)
    args.out.mkdir(parents=True, exist_ok=True)

    rows, totals = [], dict(e=0, c=0, te=0, tc=0, we=0, ww=0, oo=0, ot=0, pe=0, pc=0)
    for key in sorted(gt):
        path = args.set / "pages" / f"p{int(key):02d}.png"
        t0 = time.perf_counter()
        res = pipeline.process_file(path, "image/png", args.lang, engine)
        secs = time.perf_counter() - t0
        text = res.text
        (args.out / f"p{int(key):02d}.txt").write_text(text, encoding="utf-8")
        (args.out / f"p{int(key):02d}.json").write_text(json.dumps(res.pages, ensure_ascii=False), encoding="utf-8")
        e, c, te, tc, we, ww, pos = line_metrics(gt[key], text)
        oo, ot = order_score(pos)
        pe = Levenshtein.distance(squash(gt[key]), squash(text))
        pc = len(squash(gt[key]))
        page = res.pages[0]
        rows.append(dict(page=int(key), category=meta.get(key, {}).get("category", ""), lang=meta.get(key, {}).get("lang", ""),
                         line_cer=round(e / c, 4) if c else None, page_cer=round(pe / pc, 4) if pc else None,
                         thai_cer=round(te / tc, 4) if tc else None, order=round(oo / ot, 3) if ot else None,
                         conf=page["mean_confidence"], lines=sum(len(b["lines"]) for b in page["blocks"]),
                         steps=",".join(page["preprocessing"]), seconds=round(secs, 2)))
        for k, v in zip(("e", "c", "te", "tc", "we", "ww", "oo", "ot", "pe", "pc"), (e, c, te, tc, we, ww, oo, ot, pe, pc)):
            totals[k] += v

    t = totals
    secs = [r["seconds"] for r in rows]
    summary = dict(
        label=args.label, pages=len(rows), engine=f"tesseract {engine.version()}", psm=args.psm, invert=args.invert, min_width=pipeline.MIN_OCR_WIDTH, lang=args.lang,
        line_cer=round(t["e"] / t["c"], 4), thai_line_cer=round(t["te"] / t["tc"], 4) if t["tc"] else None,
        latin_word_recall_error=round(t["we"] / t["ww"], 4) if t["ww"] else None,
        page_cer_micro=round(t["pe"] / t["pc"], 4), reading_order=round(t["oo"] / t["ot"], 4) if t["ot"] else None,
        median_page_cer=round(statistics.median(r["page_cer"] for r in rows if r["page_cer"] is not None), 4),
        median_line_cer=round(statistics.median(r["line_cer"] for r in rows if r["line_cer"] is not None), 4),
        seconds_median=round(statistics.median(secs), 2), seconds_max=max(secs), seconds_total=round(sum(secs), 1),
        peak_rss_mb_python=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024),
        peak_rss_mb_tesseract_child=round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024),
        gt_chars=t["c"], reference_pages_verified_by_a_person=sum(v == "verified" for v in statuses(args.set).values()),
    )
    (args.out / "summary.json").write_text(json.dumps(dict(summary=summary, pages=rows), ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    for r in rows:
        print(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Compare OCR engines on the same private page set (see docs/benchmark.md).

    python scripts/benchmark_engines.py --engine tesseract|openthai|typhoon --set DIR --out DIR [--limit N | --pages 1,6]

DIR holds pages/pNN.png, gt.json and meta.json, as in scripts/benchmark.py, whose metrics
are reused. Everything stays on this machine; `typhoon` talks to a llama-server on localhost.
Outputs contain private text, so keep --out out of git.

Pages whose reference a person checked (scripts/verify_reference.py) and the others are summed up
apart and never together. Run it again with the same --out after checking more pages: finished
pages are not read again, only scored against the current reference.
"""

import argparse
import base64
import html
import io
import json
import math
import re
import statistics
import sys
import threading
import time
from pathlib import Path

import psutil
from benchmark import THAI, line_metrics, order_score, squash
from PIL import Image
from verify_reference import statuses

# Prompt from the Typhoon OCR V2 model card, unchanged.
TYPHOON_PROMPT = """- Extract layout information from the provided PDF image.
- For each layout element, output its bbox, category, and the text content within the bbox.
- Bbox format: [x1, y1, x2, y2].
- Allowed layout categories: ['header', 'title', 'text', 'figure', 'table', 'formula', 'figure_caption', 'table_caption', 'formula_caption', 'figure_footnote', 'table_footnote', 'page_footnote', 'footer'].
- Text extraction and formatting:
  1) For 'figure', the text field must be an empty string.
  2) For 'formula', format text as LaTeX.
  3) For 'table', format text as HTML.
  4) For all other categories (e.g., text, title), format text as Markdown.
- The output text must be exactly the original text from the image, with no translation or rewriting.
- Sort all layout elements in human reading order.
- Final output must be a single JSON object."""


def plain(text: str) -> str:
    """Drop HTML tags and Markdown marks so every engine is scored on text only."""
    text = html.unescape(re.sub(r"<[^>]+>", "\n", text))
    return re.sub(r"\*\*|^#+ |^[-*] ", "", text, flags=re.M)


def make_tesseract(args):
    from ocr_center import pipeline
    from ocr_center.engines.tesseract import TesseractEngine

    engine = TesseractEngine(tessdata_dir=args.tessdata)

    def run(path):
        page = pipeline.process_file(path, "image/png", "auto", engine).pages[0]
        w, h = page["width"], page["height"]
        boxes = [[ln["text"], [ln["bbox"][0] / w, ln["bbox"][1] / h, ln["bbox"][2] / w, ln["bbox"][3] / h]]
                 for b in page["blocks"] for ln in b["lines"]]
        return page["text"], boxes, None

    return run, f"tesseract {engine.version()} (pipeline default, language auto)", None


def make_openthai(args):
    sys.path.insert(0, str(args.model))
    from runtime.line_engine import LineOCR

    ocr = LineOCR(str(args.model), threads=args.threads)

    def run(path):
        w, h = Image.open(path).size
        r = ocr.read(str(path))
        boxes = []
        for ln in r["lines"]:
            pts = ln["box"]
            flat = [float(v) for p in pts for v in (p if hasattr(p, "__len__") else [p])]
            xs, ys = flat[0::2], flat[1::2]
            boxes.append([ln["text"], [min(xs) / w, min(ys) / h, max(xs) / w, max(ys) / h]])
        return r["text"], boxes, None

    return run, f"OpenThai2.2-OCR-Text ({args.threads} threads)", None


def parse_elements(raw: str) -> tuple[list[dict], bool]:
    m = re.search(r"```json\n(.*?)(?:\n```|$)", raw, re.S)
    text = (m.group(1) if m else raw).strip()
    try:
        return json.loads(text), False
    except json.JSONDecodeError:
        cut = text.rfind('{"bbox":')
        try:
            return json.loads(text[:cut].rstrip().rstrip(",") + "]"), True
        except json.JSONDecodeError:
            return [], True


def make_typhoon(args):
    import httpx

    def run(path):
        im = Image.open(path).convert("RGB")
        scale = 1600 / max(im.size)
        if scale > 1:
            im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        r = httpx.post(f"{args.url}/v1/chat/completions", timeout=args.timeout, json={
            "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}, {"type": "text", "text": TYPHOON_PROMPT}]}],
            "temperature": 0.0, "max_tokens": args.max_tokens})
        r.raise_for_status()
        raw = r.json()["choices"][0]["message"]["content"]
        items, cut = parse_elements(raw)
        items = [e for e in items if isinstance(e, dict)]
        text = "\n".join(plain(str(e.get("text") or "")) for e in items)
        boxes = [[plain(str(e.get("text") or "")), [v / 1000 for v in e["bbox"]]] for e in items if len(e.get("bbox") or []) == 4]
        return text, boxes, {"raw": raw, "cut": cut}

    return run, args.label or "Typhoon OCR V2 (llama.cpp)", args.server_pid


class PeakRSS(threading.Thread):
    """Peak resident memory of a process and its children, sampled every 50 ms."""

    def __init__(self, pid=None):
        super().__init__(daemon=True)
        self.proc, self.peak, self.stop = psutil.Process(pid), 0, False

    def run(self):
        while not self.stop:
            total = 0
            for p in [self.proc, *self.proc.children(recursive=True)]:
                try:
                    total += p.memory_info().rss
                except psutil.Error:
                    pass
            self.peak = max(self.peak, total)
            time.sleep(0.05)


def ratio(a, b):
    return round(a / b, 4) if b else None


def score(reference: str, text: str) -> dict:
    e, c, te, tc, we, ww, pos = line_metrics(reference, text)
    oo, ot = order_score(pos)
    lines = sum(len(squash(ln)) >= 2 for ln in reference.split("\n"))
    return dict(line_cer=ratio(e, c), order=ratio(oo, ot), chars=len(squash(text)), thai=bool(THAI.search(reference)),
                n=dict(e=e, c=c, te=te, tc=tc, we=we, ww=ww, oo=oo, ot=ot, missing=lines - len(pos), lines=lines))


def report(rows: list[dict]) -> dict:
    """One block per verification status, each split by language and by category."""
    out = {}
    for status in ("verified", "unverified"):
        mine = [r for r in rows if r["reference"] == status]
        out[status] = dict(summarise(mine), **{f"by_{by}": {g: summarise([r for r in mine if r[by] == g]) for g in sorted({r[by] for r in mine})}
                                               for by in ("lang", "category")}) if mine else {"pages": 0}
    return out


def summarise(rows: list[dict]) -> dict:
    t = {k: sum(r["n"][k] for r in rows) for k in ("e", "c", "te", "tc", "we", "ww", "oo", "ot", "missing", "lines")}
    secs = sorted(r["seconds"] for r in rows)
    out = {
        "pages": len(rows), "line_cer": ratio(t["e"], t["c"]), "thai_line_cer": ratio(t["te"], t["tc"]),
        "non_thai_line_cer": ratio(t["e"] - t["te"], t["c"] - t["tc"]), "latin_word_miss": ratio(t["we"], t["ww"]),
        "reading_order": ratio(t["oo"], t["ot"]), "median_page_line_cer": statistics.median([r["line_cer"] for r in rows if r["line_cer"] is not None] or [0]),
        "missing_lines": ratio(t["missing"], t["lines"]),
        "empty_rate": ratio(sum(r["chars"] == 0 for r in rows), len(rows)), "failure_rate": ratio(sum(bool(r["error"]) for r in rows), len(rows)),
        "output_to_gt_chars": ratio(sum(r["chars"] for r in rows), t["c"]),
        "seconds_median": round(statistics.median(secs), 2), "seconds_p95": secs[math.ceil(0.95 * len(secs)) - 1],
    }
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", required=True, choices=["tesseract", "openthai", "typhoon"])
    ap.add_argument("--set", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--pages", default="")
    ap.add_argument("--model", type=Path)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--tessdata", default=None)
    ap.add_argument("--url", default="http://127.0.0.1:8099")
    ap.add_argument("--server-pid", type=int, default=None)
    ap.add_argument("--timeout", type=float, default=900)
    ap.add_argument("--max-tokens", type=int, default=4096)
    ap.add_argument("--label", default="")
    args = ap.parse_args()
    if args.engine == "typhoon" and not re.match(r"http://(127\.0\.0\.1|localhost)[:/]", args.url):
        ap.error("--url must be this machine: private pages are never sent elsewhere")

    gt = json.loads((args.set / "gt.json").read_text(encoding="utf-8"))
    meta = json.loads((args.set / "meta.json").read_text(encoding="utf-8"))
    keys = sorted(args.pages.split(",") if args.pages else gt, key=int)
    run, label, pid = {"tesseract": make_tesseract, "openthai": make_openthai, "typhoon": make_typhoon}[args.engine](args)
    args.out.mkdir(parents=True, exist_ok=True)
    mem = PeakRSS(pid)
    mem.start()
    rows, status = [], statuses(args.set)
    for k in keys:
        f = args.out / f"p{int(k):02d}.json"
        if f.exists():  # resume an interrupted run
            old = json.loads(f.read_text(encoding="utf-8"))
            rows.append({**old["row"], **score(gt[k], old["text"]), "reference": status[k], "scored_only": True})
            continue
        text, boxes, extra, error = "", [], None, ""
        t0 = time.perf_counter()
        try:
            text, boxes, extra = run(args.set / "pages" / f"p{int(k):02d}.png")
        except Exception as e:
            error = f"{type(e).__name__}: {e}"[:300]
        secs = round(time.perf_counter() - t0, 2)
        row = dict(page=int(k), lang=meta[k]["lang"], category=meta[k]["category"], seconds=secs, error=error, reference=status[k],
                   **score(gt[k], text))
        rows.append(row)
        f.write_text(json.dumps(dict(row=row, text=text, boxes=boxes, extra=extra), ensure_ascii=False, indent=1), encoding="utf-8")
        print(k, row["line_cer"], secs, error, flush=True)
    mem.stop = True
    last = args.out / "summary.json"
    ran = any(not r.pop("scored_only", False) for r in rows)
    peak = round(mem.peak / 2**20) if ran or not last.exists() else json.loads(last.read_text(encoding="utf-8")).get("peak_rss_mb")
    summary = dict(engine=label, set=args.set.name, peak_rss_mb=peak, reference=report(rows))
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    print(f"reference checked by a person: {summary['reference']['verified']['pages']} of {len(rows)} pages. No person has confirmed the text of the others.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

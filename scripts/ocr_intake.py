"""Batch intake: OCR every image/PDF under SOURCE through the running REST API.

    python scripts/ocr_intake.py SOURCE --out OUT [--url http://localhost:8000] [--api-key KEY] [--language auto]

Only the REST API is used (no database access, no second pipeline). SOURCE is read
only. OUT receives manifest.json, _OCR_Index.md, _OCR_Quality_Report.md,
_All_Extracted_Text.md, topics.json and one <n>_<name>.md per file. OUT contains the
extracted text of private documents: keep it out of git.
"""

import argparse
import hashlib
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import httpx
from PIL import Image

EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}
STOP = set("the and for with that this from you your are was not but can will have has its into about more than what when which"
           " และ ที่ ใน ของ เป็น ได้ มี การ ไม่ จะ ให้ ว่า กับ แต่ หรือ ก็ นี้".split())


def scan(src: Path) -> tuple[list[dict], list[dict]]:
    items, skipped = [], []
    for p in sorted(src.rglob("*")):
        if not p.is_file():
            continue
        if p.suffix.lower() not in EXTS:
            skipped.append({"path": str(p), "reason": "unsupported extension"})
            continue
        data = p.read_bytes()
        item = {"path": str(p), "name": p.name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        if p.suffix.lower() != ".pdf":
            try:
                with Image.open(p) as im:
                    im.verify()
                with Image.open(p) as im:
                    item["width"], item["height"] = im.size
            except Exception as e:  # corrupt image
                skipped.append({"path": str(p), "reason": f"cannot open image: {e}"})
                continue
        items.append(item)
    return items, skipped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--api-key", default=None)
    ap.add_argument("--language", default=None, help="default: server default (auto)")
    ap.add_argument("--timeout", type=int, default=900, help="seconds to wait per file")
    ap.add_argument("--limit", type=int, default=0, help="only process the first N unique files")
    args = ap.parse_args()
    if args.out.resolve() == args.source.resolve() or args.source.resolve() in args.out.resolve().parents:
        sys.exit("--out must not be inside SOURCE (SOURCE is never written to)")
    args.out.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {args.api_key}"} if args.api_key else {}
    c = httpx.Client(base_url=args.url, headers=headers, timeout=120)

    items, skipped = scan(args.source)
    groups = defaultdict(list)
    for it in items:
        groups[it["sha256"]].append(it["name"])
    dup_groups = [v for v in groups.values() if len(v) > 1]
    seen, todo = set(), []
    for it in items:  # exact duplicates are recorded but OCR'd once; no file is discarded from the manifest
        it["duplicate_of"] = None if it["sha256"] not in seen else next(x["name"] for x in items if x["sha256"] == it["sha256"])
        if it["sha256"] not in seen:
            seen.add(it["sha256"])
            todo.append(it)
    if args.limit:
        todo = todo[: args.limit]
    print(f"{len(items)} files, {len(todo)} unique to process, {len(skipped)} skipped", flush=True)

    results: dict[str, dict] = {}
    for n, it in enumerate(todo, 1):
        t0 = time.monotonic()
        rec = {"file": it["name"], "path": it["path"], "sha256": it["sha256"]}
        try:
            with open(it["path"], "rb") as fh:
                r = c.post("/api/documents", files={"file": (it["name"], fh)}, data={"language": args.language} if args.language else None)
            r.raise_for_status()
            doc = r.json()
            while doc["status"] in ("uploaded", "processing") and time.monotonic() - t0 < args.timeout:
                time.sleep(1)
                doc = c.get(f"/api/documents/{doc['id']}").json()
            rec.update(document_id=doc["id"], status=doc["status"], quality=doc.get("quality"), attempts=doc["attempts"],
                       warnings=doc["warnings"], error=doc["error"], seconds=round(time.monotonic() - t0, 1))
            if doc["status"] == "completed":
                res = c.get(f"/api/documents/{doc['id']}/result").json()
                pages = res["result"]["pages"]
                rec.update(text=res["final_text"], pages=len(pages), languages=sorted({p["language"] for p in pages}),
                           confidence=[p["mean_confidence"] for p in pages])
        except Exception as e:
            rec.update(status="failed", error=f"{type(e).__name__}: {e}", seconds=round(time.monotonic() - t0, 1))
        results[it["sha256"]] = rec
        print(f"[{n}/{len(todo)}] {it['name']}: {rec['status']} {rec.get('quality') or ''} {rec['seconds']}s", flush=True)

    # --- outputs
    manifest, words = [], Counter()
    idx = ["# OCR index", "", "| # | File | Status | Pages | Language | Mean conf. | Source SHA-256 |", "|---|---|---|---|---|---|---|"]
    alltext = ["# All extracted text", ""]
    for i, it in enumerate(items, 1):
        rec = results.get(it["sha256"])
        entry = {**{k: it[k] for k in ("name", "path", "size", "sha256") + (("width", "height") if "width" in it else ())},
                 "duplicate_of": it["duplicate_of"], "result": {k: v for k, v in (rec or {}).items() if k != "text"} if rec else None}
        manifest.append(entry)
        if not rec:
            continue
        text = rec.get("text") or ""
        out = args.out / f"{i:04d}_{re.sub(r'[^A-Za-z0-9._-]+', '_', it['name'])}.md"
        out.write_text(f"# {it['name']}\n\nSource: `{it['path']}`  \nSHA-256: `{it['sha256']}`  \nStatus: {rec['status']} / {rec.get('quality')}  \n"
                       f"Label: OCR_DERIVED unless a page was human-corrected (see API)\n\n{text}\n", encoding="utf-8")
        confs = [x for x in rec.get("confidence", []) if x is not None]
        mc = round(sum(confs) / len(confs), 1) if confs else "-"
        idx.append(f"| {i} | [{it['name']}]({out.name}) | {rec.get('quality') or rec['status']} | {rec.get('pages', '-')} | {', '.join(rec.get('languages', [])) or '-'} | {mc} | `{it['sha256'][:12]}` |")
        alltext += [f"## {it['name']} (`{it['sha256'][:12]}`)", "", text or "_(no text)_", ""]
        for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}|[\u0e00-\u0e7f]{4,}", text.lower()):
            if w not in STOP:
                words[w] += 1
    (args.out / "manifest.json").write_text(json.dumps({"source": str(args.source), "files": manifest, "skipped": skipped}, ensure_ascii=False, indent=1), encoding="utf-8")
    (args.out / "_OCR_Index.md").write_text("\n".join(idx) + "\n", encoding="utf-8")
    (args.out / "_All_Extracted_Text.md").write_text("\n".join(alltext), encoding="utf-8")
    (args.out / "topics.json").write_text(json.dumps([{"term": w, "count": n} for w, n in words.most_common(50)], ensure_ascii=False, indent=1), encoding="utf-8")

    recs = list(results.values())
    q = Counter((r.get("quality") or r["status"]) for r in recs)
    low = [r["file"] for r in recs if any(x is not None and x < 60 for x in r.get("confidence", []))]
    secs = sorted(r["seconds"] for r in recs)
    report = ["# OCR quality report", "",
              f"Files found: {len(items)}; skipped (unsupported/corrupt): {len(skipped)}; unique processed: {len(recs)}; "
              f"exact-duplicate groups: {len(dup_groups)}", "",
              "| Outcome | Count |", "|---|---|", *[f"| {k} | {v} |" for k, v in sorted(q.items())], "",
              f"Low-confidence pages (<60) in {len(low)} files. Retried attempts: {sum(max((r.get('attempts') or 1) - 1, 0) for r in recs)}.",
              f"Seconds per file: median {secs[len(secs) // 2] if secs else '-'}, max {secs[-1] if secs else '-'}.", "",
              "Confidence is the engine's own score, not accuracy: a high score can still hide wrong digits or symbols.",
              "", "## Duplicate groups (same SHA-256)", *[f"- {', '.join(g)}" for g in dup_groups],
              "", "## Failed", *[f"- {r['file']}: {r.get('error')}" for r in recs if r["status"] == "failed"],
              "", "## Skipped", *[f"- {s['path']}: {s['reason']}" for s in skipped]]
    (args.out / "_OCR_Quality_Report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps(dict(q), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

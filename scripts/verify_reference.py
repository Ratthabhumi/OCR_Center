"""Check benchmark reference text against the page images, one page at a time, in a local browser.

    python scripts/verify_reference.py --set DIR [--port 8090]

DIR is a private page set (see scripts/benchmark.py): pages/pNN.png, gt.json, optional meta.json.
Compare the image with the text, fix the text, then press "Verified". Results go into DIR:

    gt.json            the reference text, with your fixes
    gt.original.json   the text before the first fix
    verification.json  {"NN": {"status": "verified" | "unverified", "note", "checked_at", hashes}}

A page counts as verified only while its image and text are exactly what was checked; editing
either one makes it unverified again. scripts/benchmark_engines.py reports verified and
unverified pages apart. The server answers this machine only and sends nothing anywhere.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _image(folder: Path, key: str) -> Path:
    return folder / "pages" / f"p{int(key):02d}.png"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _write(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def statuses(folder: Path) -> dict[str, str]:
    """Every page of the set: "verified" only if a person checked exactly this image and this text."""
    gt, seen = _read(folder / "gt.json"), _read(folder / "verification.json")
    out = {}
    for key, text in gt.items():
        v = seen.get(key, {})
        same = v.get("status") == "verified" and v.get("text_sha256") == _sha(text.encode()) \
            and v.get("image_sha256") == _sha(_image(folder, key).read_bytes())
        out[key] = "verified" if same else "unverified"
    return out


def record(folder: Path, key: str, text: str, status: str, note: str) -> None:
    gt = _read(folder / "gt.json")
    if key not in gt or status not in ("verified", "unverified"):
        raise ValueError("unknown page or status")
    text = text.replace("\r\n", "\n")
    if text != gt[key]:
        if not (folder / "gt.original.json").exists():
            shutil.copyfile(folder / "gt.json", folder / "gt.original.json")
        gt[key] = text
        _write(folder / "gt.json", gt)
    seen = _read(folder / "verification.json")
    seen[key] = {"status": status, "note": note, "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
                 "text_sha256": _sha(text.encode()), "image_sha256": _sha(_image(folder, key).read_bytes())}
    _write(folder / "verification.json", seen)


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><title>Check reference text</title>
<style>body{margin:0;font:16px/1.6 system-ui,sans-serif;display:grid;grid-template:auto 1fr/1fr 1fr;height:100vh}
header{grid-column:1/3;display:flex;flex-wrap:wrap;gap:12px;align-items:center;padding:8px 16px;border-bottom:1px solid #ccc}
#view{overflow:auto;background:#eee}#view img{width:100%}#view.full img{width:auto}
section{display:flex;flex-direction:column;padding:8px 16px;gap:8px;min-width:0}textarea{flex:1;font:17px/1.8 system-ui,sans-serif}
button,select,input{font:inherit;padding:4px 12px}.verified{color:#176b2c}.unverified{color:#8f1709}</style>
<header><button id="prev">Previous</button><select id="page" aria-label="Page"></select><button id="next">Next</button>
<strong id="state" role="status"></strong><span id="count"></span><button id="zoom">Full size</button></header>
<div id="view" tabindex="0" aria-label="Page image"><img id="image" alt="Page image"></div>
<section><label for="text">Reference text. One line per line in the image. Leave out only what you would not expect OCR to read.</label>
<textarea id="text" spellcheck="false"></textarea><label>Note <input id="note" size="40" placeholder="for example: blurred, left column cut off"></label>
<div><button id="ok">Verified, go to the next page</button> <button id="no">Save as unverified</button></div></section>
<script>
const $ = id => document.getElementById(id); let pages = [], at = 0, saved = "";
const dirty = () => pages.length && $("text").value + "\\n" + $("note").value !== saved;
async function load(keep) { pages = await (await fetch("/pages")).json(); if (!keep) at = Math.max(0, pages.findIndex(p => p.status !== "verified")); show(); }
function show() { const p = pages[at]; $("text").value = p.text; $("note").value = p.note; saved = p.text + "\\n" + p.note; $("image").src = "/image/" + p.key; $("view").scrollTop = 0;
  $("state").textContent = p.status; $("state").className = p.status; $("count").textContent = pages.filter(p => p.status === "verified").length + " of " + pages.length + " verified";
  $("page").replaceChildren(...pages.map((p, i) => new Option(p.key + (p.category ? " " + p.category : "") + (p.status === "verified" ? " (verified)" : ""), i, false, i === at))); }
function go(i) { if (i < 0 || i >= pages.length || (dirty() && !confirm("Leave without saving?"))) return show_select(); at = i; show(); }
function show_select() { $("page").value = at; }
async function save(status) { const r = await fetch("/save", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({key: pages[at].key, text: $("text").value, note: $("note").value, status})});
  if (!r.ok) { $("state").textContent = "NOT SAVED: " + await r.text(); return; } if (status === "verified" && at < pages.length - 1) at++; await load(true); }
$("ok").onclick = () => save("verified"); $("no").onclick = () => save("unverified"); $("prev").onclick = () => go(at - 1); $("next").onclick = () => go(at + 1);
$("page").onchange = e => go(+e.target.value); $("zoom").onclick = () => $("view").classList.toggle("full"); onbeforeunload = e => { if (dirty()) e.preventDefault(); }; load();
</script></html>"""


def serve(folder: Path, port: int) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY")):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def local(self) -> bool:  # other web sites must not reach the private pages through this server
            ok = self.headers.get("Host", "").rsplit(":", 1)[0] in ("localhost", "127.0.0.1")
            if not ok:
                self.reply(403, b"local only", "text/plain")
            return ok

        def do_GET(self):
            if not self.local():
                return
            if self.path == "/":
                return self.reply(200, PAGE.encode(), "text/html; charset=utf-8")
            gt = _read(folder / "gt.json")
            if self.path == "/pages":
                meta, seen, now = _read(folder / "meta.json"), _read(folder / "verification.json"), statuses(folder)
                pages = [{"key": k, "text": gt[k], "status": now[k], "note": seen.get(k, {}).get("note", ""),
                          "category": meta.get(k, {}).get("category", "")} for k in sorted(gt, key=int)]
                return self.reply(200, json.dumps(pages).encode(), "application/json")
            m = re.fullmatch(r"/image/(\d+)", self.path)
            if m and m[1] in gt:
                return self.reply(200, _image(folder, m[1]).read_bytes(), "image/png")
            self.reply(404, b"not found", "text/plain")

        def do_POST(self):
            if not self.local():
                return
            if self.path != "/save" or self.headers.get("Content-Type") != "application/json":
                return self.reply(400, b"bad request", "text/plain")
            try:
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                record(folder, b["key"], b["text"], b["status"], b["note"])
            except (ValueError, KeyError, OSError) as e:
                return self.reply(400, str(e).encode(), "text/plain")
            self.reply(200, b"saved", "text/plain")

        def log_message(self, *args):
            pass

    return HTTPServer(("127.0.0.1", port), Handler)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True, type=Path)
    ap.add_argument("--port", type=int, default=8090)
    args = ap.parse_args()
    now = statuses(args.set)  # also stops here when gt.json and the images do not match
    if not now:
        ap.error(f"no gt.json in {args.set}")
    print(f"{sum(s == 'verified' for s in now.values())} of {len(now)} pages verified. Open http://localhost:{args.port} (Ctrl+C to stop)")
    try:
        serve(args.set, args.port).serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())

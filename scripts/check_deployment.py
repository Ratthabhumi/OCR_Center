"""Checks a running install that has two API keys (key-a:tenant-a,key-b:tenant-b), standard library only.

    check_deployment.py seed   <base URL> <state.json>   create documents and corrections as tenant A
    check_deployment.py verify <base URL> <state.json>   everything is still there, and tenant B sees none of it

Run `verify` again after a restart or a restore. REST and MCP are both used.
"""

import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
mode, base, state = sys.argv[1], sys.argv[2].rstrip("/"), Path(sys.argv[3])


def http(method, path, key=None, body=None, ctype="application/json", accept="*/*"):
    req = urllib.request.Request(base + path, method=method, data=body, headers={"Accept": accept})
    if body is not None:
        req.add_header("Content-Type", ctype)
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def upload(name, key):
    data = (SAMPLES / name).read_bytes()
    body = b'--x\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n\r\n' % name.encode() + data + b"\r\n--x--\r\n"
    status, r = http("POST", "/api/documents", key, body, "multipart/form-data; boundary=x")
    assert status == 202, (status, r)
    return json.loads(r)["id"], hashlib.sha256(data).hexdigest()


def mcp(tool, key, **args):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}).encode()
    status, r = http("POST", "/mcp", key, body, accept="application/json, text/event-stream")
    assert status == 200, (status, r)
    text = r.decode()
    msg = json.loads(next(ln[5:] for ln in text.splitlines() if ln.startswith("data:")) if "data:" in text[:200] else text)
    return msg["result"]


def check(name, ok):
    print("PASS" if ok else "FAIL", name, flush=True)
    if not ok:
        sys.exit(1)


for _ in range(60):
    try:
        if http("GET", "/health")[0] == 200:
            break
    except OSError:
        pass
    time.sleep(2)

if mode == "seed":
    docs = {}
    for name in ("invoice_scan.jpg", "invoice_scanned_2p.pdf"):
        doc, sha = upload(name, "key-a")
        for _ in range(90):
            status = json.loads(http("GET", f"/api/documents/{doc}/status", "key-a")[1])["status"]
            if status in ("completed", "failed"):
                break
            time.sleep(1)
        check(f"{name} processed", status == "completed")
        for text in ("first correction", "ตรวจแล้ว corrected by hand"):
            r = http("PUT", f"/api/documents/{doc}/pages/1/correction", "key-a", json.dumps({"text": text}).encode())
            assert r[0] == 200, r
        text = json.loads(http("GET", f"/api/documents/{doc}/result", "key-a")[1])["text"]
        assert http("POST", f"/api/documents/{doc}/reprocess", "key-a", b"")[0] == 202
        for _ in range(90):
            if json.loads(http("GET", f"/api/documents/{doc}/status", "key-a")[1])["status"] == "completed":
                break
            time.sleep(1)
        docs[doc] = {"sha256": sha, "text": text}
    state.write_text(json.dumps(docs), encoding="utf-8")

docs = json.loads(state.read_text(encoding="utf-8"))
for doc, want in docs.items():
    status, body = http("GET", f"/api/documents/{doc}/original", "key-a")
    check("original file is byte-identical", hashlib.sha256(body).hexdigest() == want["sha256"])
    res = json.loads(http("GET", f"/api/documents/{doc}/result", "key-a")[1])
    check("OCR text unchanged by corrections", res["text"] == want["text"] and len(want["text"]) > 50)
    check("latest correction applied", res["final_text"].startswith("ตรวจแล้ว corrected by hand"))
    history = json.loads(http("GET", f"/api/documents/{doc}/corrections/history", "key-a")[1])
    check("both corrections in the history", [h["text"] for h in history] == ["first correction", "ตรวจแล้ว corrected by hand"])
    earlier = json.loads(http("GET", f"/api/documents/{doc}/result/history", "key-a")[1])
    check("the result from before reprocessing is kept", ["\n\n".join(p["text"] for p in e["result"]["pages"]).strip() for e in earlier] == [want["text"]])
    check("searchable PDF", http("GET", f"/api/documents/{doc}/searchable.pdf", "key-a")[1][:5] == b"%PDF-")
    got = mcp("document_ocr", "key-a", document_id=doc)["structuredContent"]
    check("MCP returns the same text and correction", got["text"] == want["text"] and got["corrected_pages"] == [1])
    paths = ("", "/status", "/result", "/result.md", "/result.txt", "/original", "/searchable.pdf", "/corrections/history", "/result/history")
    check("tenant B gets 404 on every REST read", all(http("GET", f"/api/documents/{doc}{p}", "key-b")[0] == 404 for p in paths))
    check("tenant B cannot correct, reprocess or delete", [
        http("PUT", f"/api/documents/{doc}/pages/1/correction", "key-b", b'{"text":"x"}')[0],
        http("POST", f"/api/documents/{doc}/reprocess", "key-b", b"")[0], http("DELETE", f"/api/documents/{doc}", "key-b")[0]] == [404] * 3)
    check("tenant B gets an MCP error", all(mcp(t, "key-b", document_id=doc)["isError"] for t in ("document_get", "document_ocr", "document_status", "document_delete")))
check("tenant B lists nothing", json.loads(http("GET", "/api/documents", "key-b")[1]) == [])
check("no key and wrong key are refused", [http("GET", "/api/documents", k)[0] for k in (None, "wrong")] == [401, 401])
check("MCP without a key is refused", mcp("document_list", None)["isError"])

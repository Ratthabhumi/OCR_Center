"""Check a running public demo from the outside: check_demo.py https://<demo host>

Standard library only. Runs the synthetic samples and never prints session tokens.
"""

import json
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1].rstrip("/")
failed = 0


def call(method, path, cookie=None, data=None, headers=None):
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=dict(headers or {}))
    if cookie:
        req.add_header("Cookie", cookie)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}", flush=True)


def wait_healthy():
    t = time.monotonic()
    while time.monotonic() - t < 180:
        try:
            if call("GET", "/health")[0] == 200:
                return time.monotonic() - t
        except OSError:
            pass
        time.sleep(1)
    sys.exit("FAIL  demo did not answer /health within 180 s")


def session():
    _, _, h = call("GET", "/")
    raw = h.get("Set-Cookie", "")
    return raw.split(";")[0], raw.lower()


def ocr(cookie, sample):
    t = time.monotonic()
    code, body, _ = call("POST", f"/api/samples/{sample}", cookie, b"")
    if code != 202:
        return None, "", f"HTTP {code} {body[:200]!r}"
    doc = json.loads(body)["id"]
    while time.monotonic() - t < 240:
        d = json.loads(call("GET", f"/api/documents/{doc}", cookie)[1])
        if d["status"] in ("completed", "failed"):
            break
        time.sleep(1)
    text = call("GET", f"/api/documents/{doc}/result.txt", cookie)[1].decode()
    return doc, text, f"{d['status']} in {time.monotonic() - t:.1f} s"


print(f"healthy after {wait_healthy():.1f} s")
health = json.loads(call("GET", "/health")[1])
check("demo mode is on", "demo" in health and health["auth"] == "demo session")
a, flags = session()
b, _ = session()
check("session cookie", "httponly" in flags and a != b and ("secure" in flags) == BASE.startswith("https"))
check("API needs a session", call("GET", "/api/documents")[0] == 401)
check("MCP endpoint is off", call("POST", "/mcp", a, b"{}")[0] in (404, 405))

doc, text, how = ocr(a, "thai-invoice")
check("Thai image", "ใบแจ้งหนี้" in text and "55,640.00" in text, how)
_, text, how = ocr(a, "english-letter")
check("English image", "DC-88412" in text, how)
_, text, how = ocr(a, "thai-pdf")
check("Thai PDF, 2 pages", text.count("ใบแจ้งหนี้") >= 2, how)

url = f"/api/documents/{doc}"
result = json.loads(call("GET", url + "/result", a)[1])
line = result["result"]["pages"][0]["blocks"][0]["lines"][0]
check("confidence and boxes", line["confidence"] > 50 and len(line["bbox"]) == 4)
put = call("PUT", url + "/pages/1/correction", a, json.dumps({"text": "corrected"}).encode(), {"Content-Type": "application/json"})
result = json.loads(call("GET", url + "/result", a)[1])
check("correction is kept apart from OCR text", put[0] == 200 and result["final_text"] == "corrected" and "ใบแจ้งหนี้" in result["text"])
check("Markdown export", call("GET", url + "/result.md", a)[0] == 200)
others = [call("GET", url + p, b)[0] for p in ("", "/result", "/result.txt", "/original")] + [call("DELETE", url, b)[0]]
check("another session gets 404", others == [404] * 5 and call("GET", "/api/documents", b)[1] == b"[]", str(others))
try:
    code = call("POST", "/api/documents", a, b"0" * 7_000_000, {"Content-Type": "multipart/form-data; boundary=x"})[0]
except OSError:  # refused before the whole body was sent
    code = 413
check("7 MB upload is refused", code == 413, str(code))
check("delete", call("DELETE", url, a)[0] == 204 and call("GET", url, a)[0] == 404)
print("all checks passed" if not failed else f"{failed} check(s) failed")
sys.exit(bool(failed))

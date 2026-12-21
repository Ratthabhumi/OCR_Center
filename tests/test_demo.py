import re
import time

import psycopg
import pytest

from conftest import SAMPLES, upload, wait_done
from ocr_center import demo
from ocr_center.config import Settings


@pytest.fixture
def demo_client(make_client):
    def _make(**kw):
        return make_client(demo_mode=True, **kw)
    return _make


def session(client) -> dict:
    """A separate browser: fetch the page without cookies, return the new session's header."""
    client.cookies.clear()
    token = client.get("/").cookies[demo.COOKIE]
    client.cookies.clear()
    return {"Cookie": f"{demo.COOKIE}={token}"}


def test_demo_limits_cannot_be_widened():
    s = Settings(demo_mode=True, max_upload_mb=500, max_pages=999, workers=8, rate_limit_per_min=0)
    assert (s.max_upload_mb, s.max_pages, s.workers, s.rate_limit_per_min) == (5, 3, 1, 180)
    assert not s.dev_mode
    with pytest.raises(ValueError):
        Settings(demo_mode=True, api_keys="k:t")


def test_session_cookie_and_headers(demo_client):
    c = demo_client()
    r = c.get("/", headers={"X-Forwarded-Proto": "https"})
    cookie = r.headers["set-cookie"].lower()
    assert all(x in cookie for x in ("httponly", "secure", "samesite=lax"))
    assert r.headers["cache-control"] == "no-store" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "set-cookie" not in c.get("/", headers={"Cookie": f"{demo.COOKIE}={'a' * 43}"}).headers
    c.cookies.clear()
    for headers in ({}, {"Cookie": f"{demo.COOKIE}=short"}, {"Authorization": "Bearer x"}):
        assert c.get("/api/documents", headers=headers).status_code == 401
    assert c.get("/health").json()["auth"] == "demo session"
    assert c.post("/mcp", json={}).status_code in (404, 405)


def test_samples_run_real_ocr_and_sessions_are_isolated(demo_client):
    c = demo_client()
    a, b = session(c), session(c)
    thai = wait_done(c, c.post("/api/samples/thai-invoice", headers=a).json()["id"], a)
    english = wait_done(c, c.post("/api/samples/english-letter", headers=a).json()["id"], a)
    r = c.get(f"/api/documents/{thai['id']}/result", headers=a).json()
    assert "ใบแจ้งหนี้" in r["text"] and r["result"]["pages"][0]["blocks"][0]["lines"][0]["bbox"]
    assert "DC-88412" in c.get(f"/api/documents/{english['id']}/result.txt", headers=a).text
    assert c.post("/api/samples/nope", headers=a).status_code == 404

    url = f"/api/documents/{thai['id']}"
    for path in ("", "/status", "/result", "/result.md", "/result.txt", "/original"):
        assert c.get(url + path, headers=b).status_code == 404, path
    assert c.put(url + "/pages/1/correction", json={"text": "x"}, headers=b).status_code == 404
    assert c.post(url + "/reprocess", headers=b).status_code == 404
    assert c.delete(url, headers=b).status_code == 404
    assert c.get("/api/documents", headers=b).json() == []
    assert c.get("/api/documents/search", params={"q": "ใบแจ้งหนี้"}, headers=b).json() == []

    assert c.put(url + "/pages/1/correction", json={"text": "corrected"}, headers=a).status_code == 200
    assert c.get(url + "/result", headers=a).json()["final_text"] == "corrected"
    assert c.get(url + "/searchable.pdf", headers=a).status_code == 403


def test_upload_limits(demo_client, tmp_path):
    from PIL import Image

    c = demo_client(demo_docs_per_session=4)
    a = session(c)
    assert c.post("/api/documents", files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"0" * 5_300_000)}, headers=a).status_code == 413
    assert c.post("/api/documents", files={"file": ("big.png", b"0" * 7_000_000)}, headers=a).status_code == 413

    def chunks():  # no Content-Length
        for _ in range(10):
            yield b"0" * 1_000_000
    r = c.put("/api/documents/x/pages/1/correction", content=chunks(), headers={**a, "Content-Type": "application/json"})
    assert r.status_code == 413

    page = Image.new("L", (300, 300), 255)
    page.save(tmp_path / "4p.pdf", save_all=True, append_images=[page] * 3)
    Image.new("L", (5000, 5000), 255).save(tmp_path / "huge.png")
    for name, error in (("4p.pdf", "limit is 3"), ("huge.png", "16 megapixels")):
        d = c.post("/api/documents", files={"file": (name, (tmp_path / name).read_bytes())}, headers=a).json()
        d = wait_done(c, d["id"], a)
        assert d["status"] == "failed" and error in d["error"], d


def test_job_and_request_limits(demo_client):
    c = demo_client(demo_docs_per_session=1, demo_jobs_per_hour=2, rate_limit_per_min=30, client_ip_header="cf-connecting-ip")
    ip = {"CF-Connecting-IP": "203.0.113.1"}
    a, b, d = ({**session(c), **ip} for _ in range(3))
    wait = lambda r, h: wait_done(c, r.json()["id"], {**h, "CF-Connecting-IP": "203.0.113.99"})
    doc = wait(c.post("/api/samples/english-letter", headers=a), a)
    r = c.post("/api/samples/english-letter", headers=a)
    assert (r.status_code, r.json()["error"]["code"]) == (429, "session_full")
    assert c.post(f"/api/documents/{doc['id']}/reprocess", headers=a).status_code == 429
    wait(c.post("/api/samples/english-letter", headers=b), b)
    # a new session does not reset the per-IP allowance, another address has its own
    assert c.post("/api/samples/english-letter", headers=d).json()["error"]["code"] == "rate_limited"
    assert c.post("/api/samples/english-letter", headers={**d, "CF-Connecting-IP": "203.0.113.2"}).status_code == 202
    assert 429 in [c.get("/api/documents", headers=a).status_code for _ in range(40)]


def test_queue_is_capped(demo_client):
    c = demo_client(demo_max_queue=0)
    assert c.post("/api/samples/english-letter", headers=session(c)).status_code == 503


def test_expiry_deletes_demo_rows_and_files_only(demo_client, make_client, database_url):
    private = make_client()
    kept = wait_done(private, upload(private, "invoice_lowres.jpg")["id"])
    c = demo_client(demo_cleanup_s=0.2)
    a = session(c)
    doc = wait_done(c, c.post("/api/samples/english-letter", headers=a).json()["id"], a)
    with psycopg.connect(database_url) as conn:
        tenant = conn.execute("SELECT tenant_id FROM documents WHERE id = %s", (doc["id"],)).fetchone()[0]
        folder = c.app.state.service.storage.local_path(tenant)
        time.sleep(1)
        assert folder.exists() and re.fullmatch(r"demo-[0-9a-f]{40}", tenant)
        conn.execute("UPDATE documents SET created_at = now() - interval '16 minutes' WHERE id = %s", (doc["id"],))
        conn.commit()
        time.sleep(1)
        assert not folder.exists()
        assert c.get(f"/api/documents/{doc['id']}", headers=a).status_code == 404
        assert conn.execute("SELECT count(*) FROM results WHERE document_id = %s", (doc["id"],)).fetchone()[0] == 0
    assert private.get(f"/api/documents/{kept['id']}/original").status_code == 200


def test_restart_deletes_demo_documents(demo_client, database_url):
    c = demo_client()
    a = session(c)
    wait_done(c, c.post("/api/samples/english-letter", headers=a).json()["id"], a)
    c.__exit__(None, None, None)
    with psycopg.connect(database_url) as conn:
        assert conn.execute("SELECT count(*) FROM documents WHERE tenant_id LIKE 'demo-%'").fetchone()[0] == 0


def test_stuck_job_is_detected(demo_client, database_url):
    c = demo_client()
    a = session(c)
    doc = wait_done(c, c.post("/api/samples/english-letter", headers=a).json()["id"], a)
    guard = demo.DemoGuard(c.app.state.service, Settings(demo_mode=True, database_url=database_url))
    assert not guard.job_is_stuck()
    with psycopg.connect(database_url) as conn:
        conn.execute("UPDATE documents SET status = 'processing', started_at = now() - interval '6 minutes' WHERE id = %s", (doc["id"],))
        conn.commit()
        assert guard.job_is_stuck()
        conn.execute("UPDATE documents SET status = 'completed' WHERE id = %s", (doc["id"],))


def test_window_limiter_is_bounded():
    lim = demo.WindowLimiter(1, 60, max_keys=2)
    assert lim.allow("a") and not lim.allow("a") and lim.allow("b")
    assert not lim.allow("c") and len(lim._hits) == 2

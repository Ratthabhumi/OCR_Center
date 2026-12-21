import hashlib
import re
import time

from rapidfuzz.distance import Levenshtein

from conftest import SAMPLES, upload, wait_done

GT = (SAMPLES / "invoice_th_en.txt").read_text(encoding="utf-8")


def cer(text: str, truth: str) -> float:
    strip = lambda s: re.sub(r"\s+", "", s)
    return Levenshtein.normalized_distance(strip(text), strip(truth))


def test_health(client):
    j = client.get("/health").json()
    assert j["status"] == "ok" and "tha" in j["languages"]


def test_image_thai_english_ocr(client):
    doc = upload(client, "invoice_scan.jpg")
    assert doc["status"] == "uploaded"
    assert doc["sha256"] == hashlib.sha256((SAMPLES / "invoice_scan.jpg").read_bytes()).hexdigest()
    done = wait_done(client, doc["id"])
    assert done["status"] == "completed", done
    r = client.get(f"/api/documents/{doc['id']}/result").json()
    for phrase in ["ใบแจ้งหนี้", "สยามดิจิทัล", "กรุงเทพมหานคร", "INV-2026-00123", "55,640.00", "Payment due within 30 days"]:
        assert phrase in r["text"], phrase
    assert cer(r["text"], GT) < 0.05
    page = r["result"]["pages"][0]
    assert page["source"] == "ocr" and page["mean_confidence"] > 80
    assert page["blocks"][0]["lines"][0]["bbox"]
    assert r["result"]["source"]["sha256"] == doc["sha256"]
    md = client.get(f"/api/documents/{doc['id']}/result.md")
    assert md.status_code == 200 and "ใบแจ้งหนี้" in md.text


def test_english_letter(client):
    d = wait_done(client, upload(client, "letter_en.jpg", language="eng")["id"])
    text = client.get(f"/api/documents/{d['id']}/result.txt").text
    assert cer(text, (SAMPLES / "letter_en.txt").read_text()) < 0.03


def test_pdf_paths(client):
    scanned = wait_done(client, upload(client, "invoice_scanned_2p.pdf")["id"])
    assert scanned["status"] == "completed" and scanned["page_count"] == 2
    r = client.get(f"/api/documents/{scanned['id']}/result").json()
    assert [p["source"] for p in r["result"]["pages"]] == ["ocr", "ocr"]
    assert "## Page 2" in r["markdown"]

    digital = wait_done(client, upload(client, "letter_en_digital.pdf")["id"])
    r = client.get(f"/api/documents/{digital['id']}/result").json()
    assert r["result"]["pages"][0]["source"] == "pdf-text-layer"
    assert "DC-88412" in r["text"]

    broken = wait_done(client, upload(client, "invoice_digital_broken_textlayer.pdf")["id"])
    r = client.get(f"/api/documents/{broken['id']}/result").json()
    assert r["result"]["pages"][0]["source"] == "ocr"  # garbled text layer detected -> OCR fallback
    assert any("corrupted" in w for w in broken["warnings"])
    assert cer(r["text"], GT) < 0.05


def test_validation_errors(client):
    r = client.post("/api/documents", files={"file": ("x.exe", b"MZ\x90\x00binary")})
    assert r.status_code == 415 and r.json()["error"]["code"] == "unsupported_type"
    r = client.post("/api/documents", files={"file": ("e.pdf", b"")})
    assert r.status_code == 400
    r = client.post("/api/documents", files={"file": ("x.png", b"x")}, data={"language": "klingon"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_language"
    assert client.get("/api/documents/not-a-uuid").status_code == 404
    assert client.get("/api/documents/00000000-0000-0000-0000-000000000000").json()["error"]["code"] == "not_found"


def test_upload_size_limit(make_client):
    c = make_client(max_upload_mb=1)
    with open(SAMPLES / "invoice_scanned_2p.pdf", "rb") as fh:
        big = fh.read() * 3
    r = c.post("/api/documents", files={"file": ("big.pdf", big)})
    assert r.status_code == 413


def test_failed_processing_keeps_original(client):
    doc = upload(client, "corrupt.pdf")
    done = wait_done(client, doc["id"])
    assert done["status"] == "failed" and "cannot open PDF" in done["error"]
    orig = client.get(f"/api/documents/{doc['id']}/original")
    assert orig.status_code == 200 and orig.content == (SAMPLES / "corrupt.pdf").read_bytes()
    assert hashlib.sha256(orig.content).hexdigest() == doc["sha256"]
    assert client.get(f"/api/documents/{doc['id']}/result").status_code == 409
    # retry is safe: same outcome, original untouched
    assert client.post(f"/api/documents/{doc['id']}/reprocess").json()["status"] == "uploaded"
    assert wait_done(client, doc["id"])["status"] == "failed"


def test_search_thai_and_english(client):
    d = wait_done(client, upload(client, "invoice_clean.png")["id"])
    hits = client.get("/api/documents/search", params={"q": "คลองเตย"}).json()
    assert d["id"] in [h["document"]["id"] for h in hits]
    assert "คลองเตย" in next(h for h in hits if h["document"]["id"] == d["id"])["snippet"]
    # whitespace in the query is ignored (Thai has no word spacing)
    hits = client.get("/api/documents/search", params={"q": "สยาม ดิจิทัล"}).json()
    assert d["id"] in [h["document"]["id"] for h in hits]
    hits = client.get("/api/documents/search", params={"q": "inv-2026-00123"}).json()
    assert d["id"] in [h["document"]["id"] for h in hits]
    assert client.get("/api/documents/search", params={"q": "ไม่มีคำนี้แน่นอน"}).json() == []


def test_delete(client):
    d = wait_done(client, upload(client, "invoice_lowres.jpg")["id"])
    path = client.app.state.service.storage.local_path(f"dev/{d['id']}")
    assert path.exists()
    assert client.delete(f"/api/documents/{d['id']}").status_code == 204
    assert not path.exists()
    assert client.get(f"/api/documents/{d['id']}").status_code == 404
    assert client.get(f"/api/documents/{d['id']}/original").status_code == 404


def test_restart_persistence(make_client):
    c1 = make_client()
    d = wait_done(c1, upload(c1, "invoice_lowres.jpg")["id"])
    text1 = c1.get(f"/api/documents/{d['id']}/result").json()["text"]
    c1.__exit__(None, None, None)
    c2 = make_client()  # brand-new app instance, same database and storage
    assert c2.get(f"/api/documents/{d['id']}").json()["status"] == "completed"
    assert c2.get(f"/api/documents/{d['id']}/result").json()["text"] == text1
    assert hashlib.sha256(c2.get(f"/api/documents/{d['id']}/original").content).hexdigest() == d["sha256"]


def test_interrupted_job_is_requeued(make_client, database_url):
    import psycopg

    c1 = make_client(workers=1)
    doc = upload(c1, "invoice_lowres.jpg")
    wait_done(c1, doc["id"])
    with psycopg.connect(database_url) as conn:  # simulate a crash mid-processing
        conn.execute("UPDATE documents SET status='processing' WHERE id=%s", (doc["id"],))
    c1.__exit__(None, None, None)
    c2 = make_client()
    assert wait_done(c2, doc["id"])["status"] == "completed"


def test_tenant_isolation(make_client):
    c = make_client(api_keys="key-a:tenant-a,key-b:tenant-b")
    A, B = {"Authorization": "Bearer key-a"}, {"X-API-Key": "key-b"}
    assert c.get("/api/documents").status_code == 401
    assert c.get("/api/documents", headers={"Authorization": "Bearer nope"}).status_code == 401
    d = wait_done(c, upload(c, "invoice_lowres.jpg", headers=A)["id"], headers=A)
    assert c.get(f"/api/documents/{d['id']}", headers=A).status_code == 200
    for path in ["", "/result", "/original", "/status", "/searchable.pdf"]:
        assert c.get(f"/api/documents/{d['id']}{path}", headers=B).status_code == 404, path
    assert c.delete(f"/api/documents/{d['id']}", headers=B).status_code == 404
    assert d["id"] not in [x["id"] for x in c.get("/api/documents", headers=B).json()]
    assert c.get("/api/documents/search", params={"q": "คลองเตย"}, headers=B).json() == []
    assert c.get("/api/documents/search", params={"q": "คลองเตย"}, headers=A).json()


def test_searchable_pdf(client):
    d = wait_done(client, upload(client, "invoice_scanned_2p.pdf")["id"])
    t = time.monotonic()
    r = client.get(f"/api/documents/{d['id']}/searchable.pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    import io

    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(io.BytesIO(r.content))
    assert len(pdf) == 2
    assert "INVOICE" in pdf[0].get_textpage().get_text_bounded()
    # second request is served from cache
    t2 = time.monotonic()
    assert client.get(f"/api/documents/{d['id']}/searchable.pdf").status_code == 200
    assert time.monotonic() - t2 < (t2 - t)


def test_corrections_persist_and_stay_separate(client):
    d = wait_done(client, upload(client, "invoice_lowres.jpg")["id"])
    before = client.get(f"/api/documents/{d['id']}/result").json()
    assert before["pages"][0]["label"] == "OCR_DERIVED" and d["quality"] == "completed"
    r = client.put(f"/api/documents/{d['id']}/pages/1/correction", json={"text": "แก้ไขโดยมนุษย์ ZEBRA99"})
    assert r.status_code == 200
    after = client.get(f"/api/documents/{d['id']}/result").json()
    assert after["pages"][0]["label"] == "HUMAN_VERIFIED" and "ZEBRA99" in after["final_text"]
    assert after["text"] == before["text"] and after["result"] == before["result"]  # machine output untouched
    hits = client.get("/api/documents/search", params={"q": "zebra99"}).json()
    assert d["id"] in [h["document"]["id"] for h in hits]
    assert client.put(f"/api/documents/{d['id']}/pages/9/correction", json={"text": "x"}).status_code == 404
    assert client.put(f"/api/documents/{d['id']}/pages/1/correction", json={"text": "x", "status": "bad"}).status_code == 400
    client.delete(f"/api/documents/{d['id']}/pages/1/correction")
    assert client.get(f"/api/documents/{d['id']}/result").json()["pages"][0]["label"] == "OCR_DERIVED"


def test_correction_tenant_isolation_and_rate_limit(make_client):
    c = make_client(api_keys="key-a:tenant-a,key-b:tenant-b", rate_limit_per_min=40)
    A, B = {"Authorization": "Bearer key-a"}, {"Authorization": "Bearer key-b"}
    d = wait_done(c, upload(c, "invoice_lowres.jpg", headers=A)["id"], headers=A)
    assert c.put(f"/api/documents/{d['id']}/pages/1/correction", json={"text": "x"}, headers=B).status_code == 404
    codes = [c.get("/api/documents", headers=B).status_code for _ in range(45)]
    assert 429 in codes and codes[0] == 200
    assert c.get("/api/documents", headers=A).status_code in (200, 429)

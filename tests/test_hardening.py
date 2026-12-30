"""Regression tests for defects confirmed in the December 2026 validation (docs/quality-report.md,
docs/security-audit.md)."""

import io
import json
import os

import psycopg
import pytest
from fpdf import FPDF
from PIL import Image

from conftest import SAMPLES, upload, wait_done
from ocr_center import mcp_server, pipeline
from ocr_center.engines import Block, Line, PageOCR


def test_correction_history_is_kept(client):
    d = wait_done(client, upload(client, "invoice_lowres.jpg")["id"])
    url = f"/api/documents/{d['id']}/pages/1/correction"
    machine = client.get(f"/api/documents/{d['id']}/result").json()["text"]
    client.put(url, json={"text": "first"})
    client.put(url, json={"text": "second", "status": "NEEDS_SOURCE_VERIFICATION"})
    client.delete(url)
    client.delete(url)  # nothing left to remove: not an event
    r = client.get(f"/api/documents/{d['id']}/corrections/history")
    assert r.status_code == 200
    events = r.json()
    assert [(e["action"], e["text"], e["status"]) for e in events] == [
        ("saved", "first", "HUMAN_VERIFIED"), ("saved", "second", "NEEDS_SOURCE_VERIFICATION"), ("removed", None, None)]
    assert all(e["page"] == 1 and e["created_at"] and e["machine_text"] == machine for e in events)


def test_correction_history_survives_restart_and_is_tenant_scoped(make_client):
    keys = "key-a:tenant-a,key-b:tenant-b"
    A, B = {"Authorization": "Bearer key-a"}, {"Authorization": "Bearer key-b"}
    c1 = make_client(api_keys=keys)
    d = wait_done(c1, upload(c1, "invoice_lowres.jpg", headers=A)["id"], headers=A)
    c1.put(f"/api/documents/{d['id']}/pages/1/correction", json={"text": "kept"}, headers=A)
    c1.__exit__(None, None, None)
    c2 = make_client(api_keys=keys)
    path = f"/api/documents/{d['id']}/corrections/history"
    assert [e["text"] for e in c2.get(path, headers=A).json()] == ["kept"]
    assert c2.get(f"/api/documents/{d['id']}/result", headers=A).json()["final_text"] == "kept"
    assert c2.get(path, headers=B).status_code == 404


@pytest.mark.parametrize("text", ["a\x00b", "a\ud800b"])
def test_unstorable_text_is_a_client_error(client, text):
    d = wait_done(client, upload(client, "letter_en.jpg")["id"])
    r = client.put(f"/api/documents/{d['id']}/pages/1/correction", content=json.dumps({"text": text}),
                   headers={"Content-Type": "application/json"})
    assert r.status_code == 400, r.text
    assert client.get("/api/documents/search", params={"q": "a\x00b"}).status_code == 400


def test_unstorable_ocr_text_does_not_wedge_the_document(client, monkeypatch):
    """A NUL in the extracted text used to leave the document 'processing' until a restart."""
    page = PageOCR(width=10, height=10, blocks=[Block(bbox=(0, 0, 1, 1), lines=[Line(text="nul\x00here", confidence=90.0, bbox=(0, 0, 1, 1))])])
    monkeypatch.setattr(client.app.state.service.engine, "recognize", lambda img, lang: page)
    d = wait_done(client, upload(client, "letter_en.jpg")["id"], timeout=20)
    assert d["status"] == "completed"
    assert client.get(f"/api/documents/{d['id']}/result").json()["text"] == "nulhere"


def test_storage_failure_after_ocr_is_reported(client, monkeypatch):
    def broken(*a, **k):
        raise psycopg.DataError("cannot store")
    monkeypatch.setattr("ocr_center.service.Jsonb", broken)
    d = wait_done(client, upload(client, "letter_en.jpg")["id"], timeout=60)
    assert d["status"] == "failed" and d["attempts"] == 3


def test_tall_image_is_not_upscaled_without_limit():
    img, steps = pipeline.preprocess(Image.new("L", (1599, 60_000), 255))
    assert img.size == (1599, 60_000) and steps == []


def test_mcp_calls_are_rate_limited(make_client):
    c = make_client(api_keys="key-a:tenant-a,key-b:tenant-b", rate_limit_per_min=5)

    class Ctx:
        def __init__(self, key):
            self.headers = {"authorization": f"Bearer {key}"}

    for _ in range(5):
        mcp_server.document_list(Ctx("key-a"))
    with pytest.raises(Exception, match="too many requests"):
        mcp_server.document_list(Ctx("key-a"))
    assert c.get("/api/documents", headers={"Authorization": "Bearer key-a"}).status_code == 429  # one shared budget
    mcp_server.document_list(Ctx("key-b"))


def test_mcp_returns_human_corrections(client):
    class Ctx:
        headers = None

    d = wait_done(client, upload(client, "letter_en.jpg")["id"])
    before = mcp_server.document_ocr(Ctx(), d["id"])
    assert before["corrected_pages"] == [] and before["final_text"] == before["text"]
    client.put(f"/api/documents/{d['id']}/pages/1/correction", json={"text": "fixed by hand"})
    after = mcp_server.document_ocr(Ctx(), d["id"])
    assert after["text"] == before["text"] and after["final_text"] == "fixed by hand" and after["corrected_pages"] == [1]


def test_dev_mode_refuses_foreign_host_names(client, make_client):
    """Without keys, a web page could reach the API through DNS rebinding."""
    assert client.get("/api/documents").status_code == 200
    r = client.get("/api/documents", headers={"Host": "attacker.example"})
    assert r.status_code == 403
    assert client.get("/health", headers={"Host": "127.0.0.1:8000"}).status_code == 200
    assert client.get("/health", headers={"Host": "[::1]:8000"}).status_code == 200
    named = make_client(allowed_hosts="ocr.lan")
    assert named.get("/api/documents", headers={"Host": "ocr.lan:8000"}).status_code == 200


def test_security_headers_on_a_normal_install(client):
    for path in ("/", "/api/documents"):
        h = client.get(path).headers
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer" and h["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]


def test_mime_is_taken_from_content_and_names_stay_out_of_paths(client):
    html = client.post("/api/documents", files={"file": ("x.png", b"<html><script>1</script>", "image/png")})
    assert html.status_code == 415
    buf = io.BytesIO()
    Image.new("L", (50, 50), 255).save(buf, "PNG")
    d = client.post("/api/documents", files={"file": ("../../etc/passwd' OR 1=1 --.exe", buf.getvalue(), "text/html")}).json()
    assert d["mime_type"] == "image/png" and "/" not in d["filename"]
    svc = client.app.state.service
    path, _ = svc.original_file("dev", d["id"])
    assert path.is_relative_to(svc.storage.root) and path.name == "original.png"
    assert client.get("/api/documents/search", params={"q": "%' OR '1'='1"}).json() == []


def test_digital_pdf_uses_its_text_layer(client):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    pdf.cell(0, 10, "A plain digital page with enough text to be used as is.")
    r = client.post("/api/documents", files={"file": ("d.pdf", bytes(pdf.output()))}).json()
    d = wait_done(client, r["id"])
    assert d["status"] == "completed"
    result = client.get(f"/api/documents/{d['id']}/result").json()["result"]
    page = result["pages"][0]
    assert page["source"] == "pdf-text-layer" and page["engine"] is None and page["engine_version"] is None
    # No engine read this document, so none is named.
    assert d["engine"] == result["engine"]["name"] == "pdf-text-layer" and d["engine_version"] is None


class FakeOriginalEngine:
    name, reads_original = "fake", True

    def __init__(self, result, fallback):
        self.result, self.fallback, self.sizes = result, fallback, []

    def version(self):
        return "1"

    def recognize(self, image, language):
        self.sizes.append(image.size)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.mark.parametrize("result, engine, warning", [
    (PageOCR(9, 9, [Block((0, 0, 9, 9), [Line("ok", 95.0, (0, 0, 9, 9))])]), "fake", None),
    (PageOCR(9, 9, []), "tesseract", "found no text"),
    (PageOCR(9, 9, [Block((0, 0, 9, 9), [Line(" ", 95.0, (0, 0, 9, 9))])]), "tesseract", "found no text"),
    (RuntimeError("model crashed"), "tesseract", "failed"),
])
def test_second_engine_falls_back_to_tesseract_per_page(result, engine, warning):
    from ocr_center.engines import get_engine

    fake = FakeOriginalEngine(result, get_engine("tesseract", tessdata_dir=os.environ.get("OCR_TESSDATA_DIR")))
    path = SAMPLES / "letter_en.jpg"
    page = pipeline.process_file(path, "image/jpeg", "auto", fake).pages[0]
    assert fake.sizes == [Image.open(path).size]  # the untouched original
    assert page["engine"] == engine
    assert (page["text"] == "ok") if warning is None else (warning in page["warnings"][0] and len(page["text"]) > 100)


def test_the_document_names_the_engines_that_read_it(client, monkeypatch):
    """It used to name the selected engine, also when Tesseract had read every page."""
    svc = client.app.state.service
    tesseract, page = svc.engine, PageOCR(9, 9, [Block((0, 0, 9, 9), [Line("ok", 95.0, (0, 0, 9, 9))])])
    monkeypatch.setattr(svc, "engine", FakeOriginalEngine(RuntimeError("model crashed"), tesseract))
    d = wait_done(client, upload(client, "letter_en.jpg")["id"])
    url = f"/api/documents/{d['id']}"
    assert (d["engine"], d["engine_version"], d["review"]) == ("tesseract", tesseract.version(), "needs_review")
    client.put(url + "/pages/1/correction", json={"text": "typed by a person"})

    svc.engine.result = page  # the engine works again: read it once more
    client.post(url + "/reprocess")
    d = wait_done(client, d["id"])
    result = client.get(url + "/result").json()
    assert (d["engine"], d["engine_version"], d["warnings"]) == ("fake", "1", [])
    assert result["text"] == "ok" and result["final_text"] == "typed by a person"
    old, = client.get(url + "/result/history").json()
    assert old["engine"]["name"] == old["result"]["pages"][0]["engine"] == "tesseract"

    answers = iter([page, PageOCR(9, 9, [])])
    monkeypatch.setattr(svc.engine, "recognize", lambda img, lang: next(answers))
    d = wait_done(client, upload(client, "invoice_scanned_2p.pdf")["id"])
    assert d["engine"] == "fake + tesseract" and d["warnings"][0] == "page 2: fake found no text; used tesseract"
    health = client.get("/health").json()
    assert (health["engine"]["name"], health["fallback_engine"]["name"]) == ("fake", "tesseract")


@pytest.mark.skipif(not os.environ.get("OCR_OPENTHAI_DIR"), reason="the optional OpenThai model is not installed")
@pytest.mark.parametrize("low_memory", [False, True])
def test_openthai_reads_the_thai_sample(make_client, monkeypatch, low_memory):
    monkeypatch.setattr("ocr_center.engines.openthai.LOW_MEMORY_PIXELS", 1_500_000)  # the sample is larger, so it is shrunk
    c = make_client(engine="openthai", openthai_low_memory=low_memory, openthai_dir=os.environ["OCR_OPENTHAI_DIR"])
    d = wait_done(c, upload(c, "invoice_scan.jpg")["id"])
    assert d["status"] == "completed" and d["engine"] == "openthai"
    page = c.get(f"/api/documents/{d['id']}/result").json()["result"]["pages"][0]
    assert "ใบแจ้งหนี้" in page["text"] and "55,640.00" in page["text"] and page["engine"] == "openthai"
    assert (page["width"], page["height"]) == (2498, 912)  # boxes are in pixels of the original
    assert max(ln["bbox"][2] for b in page["blocks"] for ln in b["lines"]) > 1000  # about 1115; 900 without scaling back
    assert all(0 <= x0 < x1 <= page["width"] and 0 <= y0 < y1 <= page["height"]
               for b in page["blocks"] for ln in b["lines"] for x0, y0, x1, y1 in [ln["bbox"]])

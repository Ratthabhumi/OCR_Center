"""Reprocessing never loses a result or a correction, and the searchable PDF holds the current text."""

import io

import pikepdf
import psycopg
import pypdfium2 as pdfium
import pytest
from fpdf import FPDF
from PIL import Image, ImageChops, ImageStat

from conftest import SAMPLES, upload, wait_done
from ocr_center import searchable
from ocr_center.engines import Block, Line, PageOCR
from ocr_center.pipeline import process_file


def page_of(*texts):
    lines = [Line(t, 90.0, (10, 10 + 20 * i, 90, 25 + 20 * i)) for i, t in enumerate(texts)]
    return PageOCR(100, 100, [Block((10, 10, 90, 90), lines)] if lines else [])


def post(client, name, data, headers=None):
    return wait_done(client, client.post("/api/documents", files={"file": (name, data)}, headers=headers or {}).json()["id"], headers)


def reread(client, doc, headers=None):
    r = client.post(f"/api/documents/{doc['id']}/reprocess", headers=headers or {})
    assert r.status_code == 202, r.text
    return wait_done(client, doc["id"], headers)


# ------------------------------------------------------------------ reprocessing

def test_reprocessing_keeps_the_old_result_and_the_correction(client, monkeypatch):
    engine = client.app.state.service.engine
    monkeypatch.setattr(engine, "recognize", lambda img, lang: page_of("first reading", "of the page"))
    d = wait_done(client, upload(client, "letter_en.jpg")["id"])
    url = f"/api/documents/{d['id']}"
    before = client.get(url + "/result").json()
    client.put(url + "/pages/1/correction", json={"text": "typed by a person"})
    assert client.get(url + "/result/history").json() == []

    monkeypatch.setattr(engine, "recognize", lambda img, lang: page_of("second reading"))
    assert reread(client, d)["review"] == "verified"
    after = client.get(url + "/result").json()
    assert after["text"] == "second reading" and after["final_text"] == "typed by a person"
    old, = client.get(url + "/result/history").json()
    assert old["version"] == 1 and old["result"] == before["result"] and old["engine"] == before["result"]["engine"]
    assert old["created_at"] < old["replaced_at"]
    assert client.get("/api/documents/search", params={"q": "typed by a person"}).json()[0]["document"]["id"] == d["id"]

    reread(client, d)
    assert [h["version"] for h in client.get(url + "/result/history").json()] == [1, 2]
    client.delete(url + "/pages/1/correction")
    events = client.get(url + "/corrections/history").json()
    assert [(e["action"], e["machine_text"]) for e in events] == [("saved", "first reading\nof the page"), ("removed", "second reading")]
    assert client.get(url + "/result").json()["final_text"] == "second reading"
    assert client.delete(url).status_code == 204
    assert client.get(url + "/result/history").status_code == 404


def test_a_failed_reread_keeps_the_result(client, monkeypatch):
    d = wait_done(client, upload(client, "letter_en.jpg")["id"], timeout=60)
    url = f"/api/documents/{d['id']}"
    before = client.get(url + "/result").json()
    client.put(url + "/pages/1/correction", json={"text": "kept"})

    def broken(img, lang):
        raise RuntimeError("engine crashed")
    monkeypatch.setattr(client.app.state.service.engine, "recognize", broken)
    client.post(url + "/reprocess", params={"language": "tha"})
    again = wait_done(client, d["id"])
    assert again["status"] == "completed" and "engine crashed" in again["error"]
    assert {k: again[k] for k in ("language", "engine", "warnings", "quality", "page_count")} == {
        k: d[k] for k in ("language", "engine", "warnings", "quality", "page_count")}
    after = client.get(url + "/result").json()
    assert after["result"] == before["result"] and after["final_text"] == "kept"
    assert client.get(url + "/result/history").json() == []
    monkeypatch.undo()
    assert reread(client, d)["error"] is None


def test_an_older_database_is_upgraded_in_place(make_client, database_url):
    A, B = {"Authorization": "Bearer key-a"}, {"Authorization": "Bearer key-b"}
    keys = "key-a:tenant-a,key-b:tenant-b"
    c = make_client(api_keys=keys)
    d = wait_done(c, upload(c, "invoice_lowres.jpg", headers=A)["id"], A)
    text = c.get(f"/api/documents/{d['id']}/result", headers=A).json()["text"]
    c.put(f"/api/documents/{d['id']}/pages/1/correction", json={"text": "kept"}, headers=A)
    c.__exit__(None, None, None)
    with psycopg.connect(database_url) as conn:  # as version 0.1.0 left it
        conn.execute("DROP TABLE result_history, correction_events")
    c = make_client(api_keys=keys)
    reread(c, d, A)
    path = f"/api/documents/{d['id']}/result/history"
    assert [h["result"]["pages"][0]["text"] for h in c.get(path, headers=A).json()] == [text]
    assert c.get(f"/api/documents/{d['id']}/result", headers=A).json()["final_text"] == "kept"
    assert c.get(path, headers=B).status_code == 404


def test_a_document_that_keeps_stopping_the_service_is_given_up(client, make_client, database_url):
    done = wait_done(client, upload(client, "letter_en.jpg")["id"])
    fresh = wait_done(client, upload(client, "corrupt.pdf")["id"])
    client.__exit__(None, None, None)
    with psycopg.connect(database_url) as conn:
        conn.execute("UPDATE documents SET status = 'processing', attempts = 3 WHERE id = ANY(%s::uuid[])", ([done["id"], fresh["id"]],))
    c = make_client()
    assert c.get(f"/api/documents/{done['id']}").json()["status"] == "completed"  # its earlier result is still good
    d = c.get(f"/api/documents/{fresh['id']}").json()
    assert d["status"] == "failed" and "stopped every time" in d["error"]


# ------------------------------------------------------------------ searchable PDF

def read_pdf(data):
    with pikepdf.open(io.BytesIO(data)) as p:
        assert not p.check_pdf_syntax()
    return pdfium.PdfDocument(io.BytesIO(data))


def text_of(pdf, page=0):
    return pdf[page].get_textpage().get_text_range().replace("\r\n", "\n")


def squash(s):
    return "".join(s.split())


def box_of(pdf, needle, page=0):
    """Where `needle` is on the displayed page, as shares from the top left."""
    tp = pdf[page].get_textpage()
    found = tp.search(needle).get_next()
    assert found, needle
    boxes = [tp.get_charbox(i) for i in range(found[0], found[0] + found[1])]
    with pikepdf.open(io.BytesIO(pdf.raw_bytes)) as p:
        g = searchable._Geometry(p.pages[page])
    return g.share(min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def export(client, doc):
    r = client.get(f"/api/documents/{doc['id']}/searchable.pdf")
    assert r.status_code == 200, r.text
    pdf = read_pdf(r.content)
    pdf.raw_bytes = r.content
    return pdf


def look(pdf, page=0):
    return pdf[page].render(scale=1).to_pil().convert("L")


def difference(a, b):
    assert a.size == b.size
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


@pytest.mark.parametrize("name", ["invoice_scan.jpg", "invoice_scanned_2p.pdf"])
def test_searchable_pdf_has_the_ocr_text_in_place_and_follows_corrections(client, name):
    d = wait_done(client, upload(client, name)["id"])
    url = f"/api/documents/{d['id']}"
    res = client.get(url + "/result").json()
    pdf = export(client, d)
    assert len(pdf) == d["page_count"]
    for i, p in enumerate(res["pages"]):
        assert squash(text_of(pdf, i)) == squash(p["machine_text"])
    page = res["result"]["pages"][0]
    line = next(ln for b in page["blocks"] for ln in b["lines"] if "INV-2026-00123" in ln["text"])
    want = [v / s for v, s in zip(line["bbox"], (page["width"], page["height"]) * 2)]
    got, place = box_of(pdf, line["text"]), box_of(pdf, "INV-2026-00123")
    assert got[0] == pytest.approx(want[0], abs=0.01) and got[2] == pytest.approx(want[2], abs=0.01)
    assert want[1] - 0.01 < (got[1] + got[3]) / 2 < want[3] + 0.01
    if name.endswith(".pdf"):
        assert difference(look(pdf), look(pdfium.PdfDocument(SAMPLES / name))) < 0.5

    fixed = res["pages"][0]["final_text"].replace("INV-2026-00123", "INV-2026-00999") + "\nเพิ่มบรรทัดนี้ added"
    client.put(url + "/pages/1/correction", json={"text": fixed})
    pdf = export(client, d)
    assert squash(text_of(pdf)) == squash(fixed)
    assert box_of(pdf, "INV-2026-00999") == pytest.approx(place, abs=0.01)
    client.delete(url + "/pages/1/correction")
    assert "INV-2026-00123" in text_of(export(client, d))
    svc = client.app.state.service
    assert len(list((svc.storage.root / "dev" / d["id"] / "searchable").iterdir())) == 1  # old versions are removed


def test_searchable_pdf_drops_a_broken_text_layer(client):
    d = wait_done(client, upload(client, "invoice_digital_broken_textlayer.pdf")["id"])
    res = client.get(f"/api/documents/{d['id']}/result").json()
    assert res["result"]["pages"][0]["source"] == "ocr"
    original = pdfium.PdfDocument(SAMPLES / "invoice_digital_broken_textlayer.pdf")
    pdf = export(client, d)
    assert squash(text_of(pdf)) == squash(res["text"]) != squash(text_of(original))
    assert difference(look(pdf), look(original)) < 2


@pytest.mark.parametrize("rotate", [0, 90, 180, 270])
def test_a_corrected_digital_page_keeps_its_look_and_loses_the_old_text(client, rotate):
    doc = FPDF()
    doc.set_font("Helvetica", size=14)
    for text in ("Total amount is 1000 baht", "Second page stays as it is, untouched"):
        doc.add_page()
        doc.text(30, 60, "A digital page with enough text to be used")
        doc.text(30, 90, text)
    buf = io.BytesIO()
    with pikepdf.open(io.BytesIO(bytes(doc.output()))) as p:
        for page in p.pages:
            w, h = 595, 842  # how the page looks; a rotated page stores its content sideways
            page.obj.MediaBox = pikepdf.Array([0, 0, h, w] if rotate in (90, 270) else [0, 0, w, h])
            page.obj.Rotate = rotate
            matrix = searchable._Geometry(page).matrix
            page.contents_add(p.make_stream(f"q {searchable._nums(*matrix)} cm\n".encode()), prepend=True)
            page.contents_add(p.make_stream(b"\nQ"))
            page.obj.CropBox = pikepdf.Array([20, 30, page.mediabox[2] - 40, page.mediabox[3] - 50])
        p.save(buf)
    d = post(client, "digital.pdf", buf.getvalue())
    url = f"/api/documents/{d['id']}"
    original = pdfium.PdfDocument(buf.getvalue())
    original.raw_bytes = buf.getvalue()
    assert text_of(export(client, d)) == text_of(original)
    unchanged = client.get(url + "/result").json()["pages"][0]["final_text"]
    client.put(url + "/pages/1/correction", json={"text": unchanged})  # checked, nothing to replace
    assert text_of(export(client, d)) == text_of(original)

    client.put(url + "/pages/1/correction", json={"text": unchanged.replace("1000", "2500")})
    pdf = export(client, d)
    assert "2500" in text_of(pdf) and "1000" not in text_of(pdf)
    assert difference(look(pdf), look(original)) < 2
    a, b = box_of(pdf, "Total amount"), box_of(original, "Total amount")
    middle = lambda box: ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    assert middle(a) == pytest.approx(middle(b), abs=0.03)
    assert text_of(pdf, 1) == text_of(original, 1)
    images = [len(pg.get_images()) for pg in pikepdf.open(io.BytesIO(pdf.raw_bytes)).pages]
    assert images == [1, 0]


def test_searchable_pdf_from_rotated_transparent_and_multi_page_images(tmp_path):
    scan = Image.open(SAMPLES / "letter_en.jpg").convert("RGB").resize((600, 800))
    exif = Image.Exif()
    exif[0x0112] = 6  # the camera was held sideways
    scan.rotate(90, expand=True).save(tmp_path / "phone.jpg", exif=exif)
    scan.convert("RGBA").save(tmp_path / "alpha.png")
    scan.save(tmp_path / "two.tif", save_all=True, append_images=[scan])
    scan.save(tmp_path / "w.webp")

    class Engine:
        name = "fake"

        def version(self):
            return "1"

        def recognize(self, img, language):
            assert img.height > img.width
            return PageOCR(img.width, img.height, [Block((0, 0, 1, 1), [
                Line("ข้อความ 😀 text", 99.0, (img.width // 10, img.height // 4, img.width // 2, img.height // 4 + 20))])])

    for name, mime, pages in (("phone.jpg", "image/jpeg", 1), ("alpha.png", "image/png", 1), ("two.tif", "image/tiff", 2), ("w.webp", "image/webp", 1)):
        res = process_file(tmp_path / name, mime, "tha+eng", Engine())
        texts = searchable.page_texts({"pages": res.pages}, {p["page"]: p["text"] for p in res.pages}, set())
        searchable.build(tmp_path / name, mime, texts, tmp_path / "out.pdf")
        pdf = read_pdf((tmp_path / "out.pdf").read_bytes())
        pdf.raw_bytes = (tmp_path / "out.pdf").read_bytes()
        assert len(pdf) == pages
        w, h = pdf[0].get_size()
        assert h > w
        for i in range(pages):
            assert text_of(pdf, i).strip() == "ข้อความ 😀 text"
            box = box_of(pdf, "text", i)
            assert 0.35 < box[0] < box[2] < 0.51 and 0.24 < box[1] < 0.29
            assert difference(look(pdf, i).resize((300, 400)), scan.convert("L").resize((300, 400))) < 12


def test_added_and_removed_lines_keep_the_reading_order():
    known = [("a", (0, .1, 1, .2)), ("b", (0, .3, 1, .4)), ("c", (0, .5, 1, .6))]
    placed = searchable.place_lines("new top\na\nB fixed\nc\nend 1\nend 2", known)
    assert [t for t, _ in placed] == ["new top", "a", "B fixed", "c", "end 1", "end 2"]
    assert placed[2][1] == (0, .3, 1, .4)
    tops = [b[1] for _, b in placed]
    assert tops == sorted(tops) and len(set(tops)) == len(tops)
    assert [t for t, _ in searchable.place_lines("a\nc", known)] == ["a", "c"]
    assert len(searchable.place_lines("x\ny", [])) == 2
    assert searchable.place_lines("", known) == []

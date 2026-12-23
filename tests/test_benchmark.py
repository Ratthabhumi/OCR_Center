"""Accuracy is only called verified for pages a person checked."""

import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from PIL import Image

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import verify_reference  # noqa: E402


@pytest.fixture
def page_set(tmp_path):
    (tmp_path / "pages").mkdir()
    for n in (1, 2, 10):
        Image.new("L", (40, 40), n).save(tmp_path / "pages" / f"p{n:02d}.png")
    (tmp_path / "gt.json").write_text(json.dumps({"1": "สวัสดี\nhello", "2": "second page", "10": "tenth page"}), encoding="utf-8")
    (tmp_path / "meta.json").write_text(json.dumps({k: {"lang": "en", "category": c} for k, c in (("1", "chat"), ("2", "chat"), ("10", "slide"))}))
    return tmp_path


def test_verification_is_bound_to_the_image_and_the_text(page_set):
    assert set(verify_reference.statuses(page_set).values()) == {"unverified"}
    verify_reference.record(page_set, "1", "สวัสดี\nhello world", "verified", "")
    verify_reference.record(page_set, "2", "second page", "verified", "")
    assert verify_reference.statuses(page_set) == {"1": "verified", "2": "verified", "10": "unverified"}
    assert json.loads((page_set / "gt.original.json").read_text(encoding="utf-8"))["1"] == "สวัสดี\nhello"
    Image.new("L", (40, 40), 99).save(page_set / "pages" / "p02.png")
    gt = json.loads((page_set / "gt.json").read_text(encoding="utf-8"))
    (page_set / "gt.json").write_text(json.dumps({**gt, "1": "changed later"}), encoding="utf-8")
    assert set(verify_reference.statuses(page_set).values()) == {"unverified"}


def test_the_review_page_is_local_and_saves(page_set):
    server = verify_reference.serve(page_set, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"

    def call(path, body=None, **headers):
        req = urllib.request.Request(base + path, data=body and json.dumps(body).encode(), headers=headers)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
    try:
        assert [p["key"] for p in json.loads(call("/pages")[1])] == ["1", "2", "10"]
        assert call("/image/10")[1].startswith(b"\x89PNG") and call("/image/3")[0] == 404
        assert call("/pages", Host="attacker.example")[0] == 403
        entry = {"key": "10", "text": "tenth", "note": "blurred", "status": "verified"}
        assert call("/save", entry, **{"Content-Type": "text/plain"})[0] == 400
        assert call("/save", {**entry, "status": "maybe"}, **{"Content-Type": "application/json"})[0] == 400
        assert call("/save", entry, **{"Content-Type": "application/json"})[0] == 200
        assert verify_reference.statuses(page_set)["10"] == "verified"
    finally:
        server.shutdown()
        server.server_close()


def test_the_report_keeps_verified_and_unverified_apart(page_set):
    pytest.importorskip("psutil")
    verify_reference.record(page_set, "1", "สวัสดี\nhello", "verified", "")
    out = page_set / "out"
    out.mkdir()
    for n, text in ((1, "สวัสดี hexlo"), (2, ""), (10, "tenth page")):  # finished pages: only scored
        row = {"page": n, "lang": "en", "category": "slide" if n == 10 else "chat", "seconds": 1.0, "error": "", "line_cer": 0}
        (out / f"p{n:02d}.json").write_text(json.dumps({"row": row, "text": text}), encoding="utf-8")
    run = subprocess.run([sys.executable, SCRIPTS / "benchmark_engines.py", "--engine", "tesseract", "--set", page_set, "--out", out],
                         capture_output=True, text=True, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    ref = json.loads((out / "summary.json").read_text(encoding="utf-8"))["reference"]
    assert ref["verified"]["pages"] == 1 and ref["verified"]["line_cer"] == round(1 / 11, 4)
    assert ref["unverified"]["pages"] == 2 and ref["unverified"]["empty_rate"] == 0.5
    assert ref["unverified"]["by_category"]["chat"]["line_cer"] == 1  # the empty page counts in full
    assert ref["unverified"]["by_category"]["chat"]["missing_lines"] == 1
    assert "1 of 3 pages" in run.stdout

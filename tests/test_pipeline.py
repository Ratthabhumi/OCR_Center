from ocr_center.engines.tesseract import normalize_thai
from ocr_center.pipeline import sniff_mime, text_layer_is_usable


def test_normalize_thai_sara_am():
    assert normalize_thai("จํานวน") == "จำนวน"
    assert normalize_thai("น\u0e4d\u0e49\u0e32") == "น\u0e49\u0e33"  # น้ำ with tone mark in between


def test_sniff_mime():
    assert sniff_mime(b"%PDF-1.7\n") == "application/pdf"
    assert sniff_mime(b"\x89PNG\r\n\x1a\n....") == "image/png"
    assert sniff_mime(b"\xff\xd8\xff\xe0") == "image/jpeg"
    assert sniff_mime(b"MZ\x90\x00") is None


def test_text_layer_check():
    assert text_layer_is_usable("ใบแจ้งหนี้ บริษัท สยามดิจิทัล โซลูชั่น จำกัด ยอดรวมทั้งสิ้น")[0]
    assert text_layer_is_usable("Delivery Confirmation No. DC-88412 received")[0]
    # producer moved the vowel mark after a space: typical broken Thai text layer
    ok, why = text_layer_is_usable("บริษท สยามดิจิทัล โซลูชั ั น จำ$กัด ่ เลขประจำตัวผู้เสียภาษ 0105561234567 ี")
    assert not ok and "corrupted" in why
    assert not text_layer_is_usable("   \n ")[0]

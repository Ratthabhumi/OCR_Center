"""Formulas and charts in the OpenThai adapter. The last test needs the real models."""

import os

import pytest

pytest.importorskip("cv2", reason="the optional OpenThai runtime is not installed")
pytest.importorskip("onnxruntime", reason="the optional OpenThai runtime is not installed")
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ocr_center.config import Settings
from ocr_center.engines import Block, Line, PageOCR
from ocr_center.engines.formulas import is_formula, tidy, whole_symbols
from ocr_center.engines.openthai import Part, chart_rows, cover, place
from ocr_center.pipeline import _page_dict


def part(text, *box):
    return Part(text, 90.0, box)


def texts(rows):
    return [" ".join(p.text for p in row) for row in rows]


def test_latex_spacing_and_checks():
    assert tidy(r"\sigma _ { r e a l } > \alpha x , \qquad \ln ( S / K )") == r"\sigma_{real}>\alpha x,\qquad\ln(S/K)"
    assert tidy(r"a \  = \, b") == r"a\ =\,b"
    assert is_formula(r"\frac{1}{2}\Gamma") and is_formula("S_{T}") and is_formula(r"\Theta>0")
    assert not is_formula(r"\mathrm{Vega<0:}") and not is_formula("pays")  # ordinary OCR reads these
    assert not is_formula(r"\frac{1}{2") and not is_formula(r"\begin{array}{c}x_{1}")


def test_formula_goes_into_its_line():
    rows = [[part("Title", 0, 0, 90, 20)], [part("Gamma risk accumulated over", 0, 40, 400, 60)], [part("End", 0, 120, 50, 140)]]
    place(rows, Part("$x^{2}$", 99.0, (150, 38, 250, 62), "x^{2}"))
    place(rows, Part("$y_{1}$", 99.0, (0, 80, 60, 100), "y_{1}"))
    assert texts(rows) == ["Title", "Gamma risk $x^{2}$ accumulated over", "$y_{1}$", "End"]


def test_chart_axes_are_not_mixed():
    parts = [(0, part("Spot price", 60, 0, 160, 10)), (1, part("40", 0, 20, 15, 30)), (2, part("20", 0, 60, 15, 70)), (3, part("0", 5, 100, 15, 110)),
             (4, part("60", 20, 118, 35, 128)), (4, part("80", 80, 119, 95, 129)), (4, part("100", 140, 121, 160, 131))]
    assert texts(chart_rows(parts)) == ["Spot price", "40 20 0", "60 80 100"]


def test_covering_and_widening():
    page = np.full((60, 300, 3), 240, np.uint8)
    page[20:40, 100:104] = page[20:40, 107:111] = page[20:40, 114:118] = 10  # three strokes of one word
    assert whole_symbols(page, (109, 18, 130, 42)) [0] == 100
    cover(page, (98, 18, 120, 42))
    assert page.min() == 240


def test_result_marks_charts_and_formulas():
    ocr = PageOCR(100, 100, [Block((0, 0, 9, 9), [Line("$x^{2}$", 99.0, (0, 0, 9, 9), ["x^{2}"])]), Block((0, 20, 9, 29), [Line("0 1 2", 90.0, (0, 20, 9, 29))], "chart")])
    page = _page_dict(1, "ocr", [], ocr, [])
    assert [b["type"] for b in page["blocks"]] == ["text", "chart"]
    assert page["blocks"][0]["lines"][0]["formulas"] == ["x^{2}"] and "formulas" not in page["blocks"][1]["lines"][0]


def test_formulas_need_openthai():
    with pytest.raises(ValueError, match="OCR_ENGINE=openthai"):
        Settings(formulas=True, engine="tesseract")


@pytest.mark.skipif(not (os.environ.get("OCR_OPENTHAI_DIR") and os.environ.get("OCR_FORMULAS_DIR")), reason="the optional models are not installed")
def test_real_models_read_a_formula():
    from ocr_center.engines import get_engine

    page = Image.new("RGB", (1200, 700), "white")
    draw = ImageDraw.Draw(page)
    big, small = ImageFont.load_default(44), ImageFont.load_default(28)
    draw.text((80, 60), "The payoff of a call option at expiry", fill="black", font=big)
    x = 420
    for text, font, dy in (("C = (S", big, 0), ("T", small, 26), (" - K)", big, 0), ("2", small, -8)):
        draw.text((x, 260 + dy), text, fill="black", font=font)
        x += draw.textlength(text, font=font)
    draw.text((80, 460), "The buyer pays a premium for this right.", fill="black", font=big)
    engine = get_engine("openthai", model_dir=os.environ["OCR_OPENTHAI_DIR"], fallback=None, formulas_dir=os.environ["OCR_FORMULAS_DIR"])
    lines = engine.recognize(page, "auto").lines
    formula, = [ln for ln in lines if ln.formulas]
    assert "_{" in formula.formulas[0] and formula.formulas[0].endswith("^{2}"), formula  # S with a low T, squared
    assert any("payoff of a call option" in ln.text for ln in lines) and any("buyer pays a premium" in ln.text for ln in lines)

"""The second engine fills gaps in the first one's lines and changes nothing else."""

import copy

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from ocr_center import pipeline
from ocr_center.config import Settings
from ocr_center.engines import Block, Line, PageOCR, Word
from ocr_center.engines.pair import fill_gaps


def line(*words):
    ws = [Word(t, c, b) for t, c, b in words]
    box = min(w.bbox[0] for w in ws), min(w.bbox[1] for w in ws), max(w.bbox[2] for w in ws), max(w.bbox[3] for w in ws)
    return Line(" ".join(w.text for w in ws), 95.0, box, words=ws)


def page(*lines, size=1000):
    return PageOCR(size, size, [Block((0, 0, size, size), list(lines))])


ROW = line(("Hosting", 98, (100, 100, 300, 140)), ("3,500.00", 98, (700, 100, 850, 140)))


@pytest.mark.parametrize("word, box, conf, expected", [
    ("2", (500, 108, 515, 134), 95, "Hosting 2 3,500.00"),
    ("Total", (500, 105, 580, 135), 95, "Hosting Total 3,500.00"),
    ("2", (500, 108, 515, 134), 40, None),        # Tesseract is not sure
    ("9", (250, 108, 265, 134), 95, None),        # OpenThai read something here
    ("2", (500, 300, 515, 326), 95, None),        # not in a line
    ("๐", (500, 108, 515, 134), 95, None),        # often an icon
    ("|", (500, 108, 515, 134), 95, None),
])
def test_only_gaps_are_filled(word, box, conf, expected):
    first = page(copy.deepcopy(ROW))
    doubled = tuple(v * 2 for v in box)  # Tesseract saw an enlarged page
    added = fill_gaps(first, page(line((word, conf, doubled)), size=2000))
    assert (first.lines[0].text, added) == ((expected, [word]) if expected else (ROW.text, []))


def test_numbers_on_a_chart_are_left_alone():
    first = page(copy.deepcopy(ROW))
    first.blocks.append(Block((480, 90, 540, 150), [], "chart"))
    assert fill_gaps(first, page(line(("2", 95, (500, 108, 515, 134))))) == []


class Fake:
    name, reads_original, second_read = "first", True, True

    def __init__(self, result, fallback=None):
        self.result, self.fallback = result, fallback

    def version(self):
        return "1"

    def recognize(self, image, language):
        if isinstance(self.result, Exception):
            raise self.result
        return copy.deepcopy(self.result)


@pytest.mark.parametrize("second, text, warning", [
    (page(line(("2", 95, (500, 108, 515, 134)))), "Hosting 2 3,500.00", ["first left out 1; added from second: 2"]),
    (page(ROW), "Hosting 3,500.00", []),
    (RuntimeError("crashed"), "Hosting 3,500.00", ["second read by second failed"]),
])
def test_the_page_says_what_was_added(tmp_path, second, text, warning):
    img = Image.new("RGB", (1000, 1000), "white")
    ImageDraw.Draw(img).text((100, 100), "x", fill="black")
    img.save(tmp_path / "a.png")
    fallback = Fake(second)
    fallback.name = "second"
    result = pipeline.process_file(tmp_path / "a.png", "image/png", "tha+eng", Fake(page(ROW), fallback)).pages[0]
    assert (result["text"], result["warnings"], result["engine"]) == (text, warning, "first")


def test_a_small_host_gives_the_second_engine_a_smaller_page(tmp_path):
    Image.new("RGB", (2000, 2000), "white").save(tmp_path / "a.png")
    seen, fallback = [], Fake(page(line(("2", 95, (500, 108, 515, 134)))))
    fallback.recognize = lambda image, language: seen.append((image.size, language)) or copy.deepcopy(fallback.result)
    first = Fake(page(ROW), fallback)
    first.max_pixels = 1700 * 1700
    result = pipeline.process_file(tmp_path / "a.png", "image/png", "auto", first).pages[0]
    assert seen == [((1700, 1700), "tha+eng")] and result["text"] == "Hosting 2 3,500.00"


def test_second_read_needs_openthai():
    with pytest.raises(ValidationError, match="OCR_SECOND_READ"):
        Settings(engine="tesseract", second_read=True)

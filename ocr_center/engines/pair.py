"""Let a second engine fill in what the first one left out.

OpenThai finds text by its shape and can miss a short number standing alone, such as the
quantity 1 in a table row. Tesseract makes more mistakes overall, but often sees those. So the
first engine's text stays as it is, and only a number or an English word in an empty place of one
of its lines is added. Thai words are not: Tesseract boxes them in fragments.
"""

import re

from . import Line, PageOCR, Word

# A single Thai digit is left out: Tesseract reads round icons as ๐.
WANTED = re.compile(r"[-+–−]?[$฿]?([0-9]+|[0-9]{1,3}(,[0-9]{3})+)(\.[0-9]+)?%?$|[๐-๙]{2,}$|[A-Za-z]{3,}[0-9]*$")
MIN_CONFIDENCE = 80.0  # of the second engine, 0-100


def _row_of(word: Word, lines: list[Line]) -> Line | None:
    """The line this word stands in, if the first engine read nothing at that place."""
    x0, y0, x1, y1 = word.bbox
    middle, best, distance = (y0 + y1) / 2, None, 0.0
    for line in lines:
        for w in line.words:
            a0, b0, a1, b1 = w.bbox
            if min(x1, a1) > max(x0, a0) and min(y1, b1) > max(y0, b0):
                return None
        # Compare with the nearest piece: on a tilted photo the far end of a line is higher or lower.
        near = min(line.words, key=lambda w: max(w.bbox[0] - x1, x0 - w.bbox[2]))
        height = near.bbox[3] - near.bbox[1]
        off = abs((near.bbox[1] + near.bbox[3]) / 2 - middle)
        if off < 0.35 * height and 0.3 * height < y1 - y0 < 1.2 * height and (best is None or off < distance):
            best, distance = line, off
    return best


def fill_gaps(page: PageOCR, second: PageOCR) -> list[str]:
    """Add the numbers and words only `second` read to the lines of `page`. Returns what was added."""
    sx, sy = page.width / second.width, page.height / second.height
    lines = [ln for b in page.blocks if b.kind == "text" for ln in b.lines if ln.words]
    charts = [b.bbox for b in page.blocks if b.kind == "chart"]
    added = []
    for word in (w for ln in second.lines for w in ln.words):
        if word.confidence < MIN_CONFIDENCE or not WANTED.match(word.text):
            continue
        x0, y0, x1, y1 = word.bbox
        word = Word(word.text, word.confidence, (round(x0 * sx), round(y0 * sy), round(x1 * sx), round(y1 * sy)))
        x, y = (word.bbox[0] + word.bbox[2]) / 2, (word.bbox[1] + word.bbox[3]) / 2
        if any(c[0] <= x <= c[2] and c[1] <= y <= c[3] for c in charts):
            continue
        line = _row_of(word, lines)
        if line is None:
            continue
        line.words = sorted([*line.words, word], key=lambda w: w.bbox[0] + w.bbox[2])
        line.text = " ".join(w.text for w in line.words)
        boxes = [line.bbox, word.bbox]
        line.bbox = min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)
        added.append(word.text)
    return added

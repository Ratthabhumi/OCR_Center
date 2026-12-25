"""OpenThai OCR Text adapter (optional). Thai + English line OCR on the CPU, without an LLM.

The model and its runtime are not part of this project. scripts/fetch_openthai.py downloads
a pinned, hash-checked copy; OCR_OPENTHAI_DIR points at it. See docs/benchmark.md.
"""

import importlib.util
import logging
import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from . import Block, Line, OCREngine, PageOCR, Word

log = logging.getLogger(__name__)

# The same model on ONNX Runtime without its memory arena, reading fewer lines at a time.
# OpenVINO keeps growing with each new page size and does not fit in 512 MB.
LOW_MEMORY = {"runtime": {"backend": "onnxruntime", "ort_low_memory": True}, "rec": {"batch": 4}}
LOW_MEMORY_PIXELS = 6_000_000  # the runtime makes several full-size copies of the page


Box = tuple[float, float, float, float]


@dataclass
class Part:
    """A piece of a line as the detector found it."""
    text: str
    confidence: float
    box: Box
    latex: str = ""


def bounds(corners) -> Box:
    return min(x for x, _ in corners), min(y for _, y in corners), max(x for x, _ in corners), max(y for _, y in corners)


def union(boxes: list) -> tuple:
    return min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)


def inside(box: Box, area: Box) -> bool:
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    return area[0] <= x <= area[2] and area[1] <= y <= area[3]


def cover(bgr: np.ndarray, box: Box) -> None:
    """Paint over a formula with the colour around it."""
    x0, y0, x1, y1 = box
    around = np.concatenate([bgr[y0:y1, max(0, x0 - 4):x0 + 1].reshape(-1, 3), bgr[y0:y1, x1 - 1:x1 + 4].reshape(-1, 3),
                             bgr[max(0, y0 - 2):y0 + 1, x0:x1].reshape(-1, 3), bgr[y1 - 1:y1 + 2, x0:x1].reshape(-1, 3)])
    bgr[y0:y1, x0:x1] = np.median(around, axis=0)


def place(rows: list[list[Part]], formula: Part) -> None:
    """Put a formula into the text line it stands in, or on a line of its own."""
    x0, y0, x1, y1 = formula.box
    middle, best, distance = (y0 + y1) / 2, None, 0.0
    for row in rows:
        # Compare with the nearest piece: on a photo taken at an angle the far end of a line is much higher or lower.
        near = min(row, key=lambda p: max(p.box[0] - x1, x0 - p.box[2], 0))
        height = near.box[3] - near.box[1]
        off = abs((near.box[1] + near.box[3]) / 2 - middle)
        if off < 0.5 * height and (best is None or off < distance):
            best, distance = row, off
    if best is None:
        at = next((i for i, row in enumerate(rows) if union([p.box for p in row])[1] > middle), len(rows))
        rows.insert(at, [formula])
        return
    # The hidden formula can lie inside one piece of text. Split that piece where the formula was.
    for i, p in enumerate(best):
        if p.box[0] < x0 - 2 and p.box[2] > x1 + 2 and not p.latex:
            share = (x0 - p.box[0]) / (p.box[2] - p.box[0] - (x1 - x0))
            spaces = [0, *(m.start() for m in re.finditer(" ", p.text)), len(p.text)]
            cut = min(spaces, key=lambda k: abs(k - share * len(p.text)))
            halves = [Part(p.text[:cut].strip(), p.confidence, (p.box[0], p.box[1], x0, p.box[3])),
                      Part(p.text[cut:].strip(), p.confidence, (x1, p.box[1], p.box[2], p.box[3]))]
            best[i:i + 1] = [h for h in halves if h.text]
            break
    best.append(formula)
    best.sort(key=lambda p: p.box[0] + p.box[2])


AXIS_NUMBER = re.compile(r"[-+–−]?[$฿]?\d[\d,.]*[%kKMB]?$")


def chart_rows(parts: list[tuple[int, Part]]) -> list[list[Part]]:
    """Words row by row, then the numbers up the side, then the numbers along the bottom.
    Read straight across, the two axes and the legend would be mixed."""
    numbers = sorted((p for _, p in parts if AXIS_NUMBER.match(p.text.replace(" ", ""))), key=lambda p: p.box[0])
    side: list[Part] = []
    bottom: list[Part] = []
    for p in numbers:  # the largest groups that share a column or a row
        column = [q for q in numbers if min(p.box[2], q.box[2]) - max(p.box[0], q.box[0]) > 0]
        row = [p]
        for q in numbers:  # from left to right, each about as high as the one before: a photo can be tilted
            last = row[-1].box
            if q.box[0] > last[2] and abs(q.box[1] + q.box[3] - last[1] - last[3]) < last[3] - last[1] + 0.2 * (q.box[0] - last[2]):
                row.append(q)
        side, bottom = max(side, column, key=len), max(bottom, row, key=len)
    bottom = bottom if len(bottom) >= 3 else []
    side = [p for p in side if all(p is not q for q in bottom)]  # the number in the corner belongs to the bottom axis
    side = side if len(side) >= 3 else []
    rows: dict[int, list[Part]] = {}
    for n, p in parts:
        if all(p is not q for q in [*side, *bottom]):
            rows.setdefault(n, []).append(p)
    return [*rows.values(), *([sorted(side, key=lambda p: p.box[1])] if side else []), *([sorted(bottom, key=lambda p: p.box[0])] if bottom else [])]


class OpenThaiEngine:
    name = "openthai"
    reads_original = True  # does its own scaling, colour and layout handling, for both languages at once

    def __init__(self, model_dir: str, fallback: OCREngine, threads: int = 4, low_memory: bool = False, formulas_dir: str | None = None,
                 second_read: bool = False):
        root = Path(model_dir)
        spec = importlib.util.spec_from_file_location(
            "openthai_runtime", root / "runtime" / "__init__.py", submodule_search_locations=[str(root / "runtime")])
        if not spec or not (root / "rec.onnx").is_file():
            raise RuntimeError(f"no OpenThai model in {root}; in Docker, build with WITH_OPENTHAI=1 (docs/install.md), otherwise run scripts/fetch_openthai.py")
        sys.modules["openthai_runtime"] = module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self._ocr = importlib.import_module("openthai_runtime.line_engine").LineOCR(
            str(root), threads=threads, **(LOW_MEMORY if low_memory else {}))
        self._formulas = None
        if formulas_dir:
            from .formulas import FormulaReader

            self._formulas = FormulaReader(formulas_dir, threads)
        self._lock = threading.Lock()
        self.fallback = fallback
        self.second_read = second_read  # the pipeline lets the fallback fill gaps, see pair.py
        self._max_pixels = LOW_MEMORY_PIXELS if low_memory else None

    def version(self) -> str:
        return "2.2-20261127" + ("+formulas" if self._formulas else "")

    def available_languages(self) -> list[str]:
        return self.fallback.available_languages()

    def recognize(self, image: Image.Image, language: str) -> PageOCR:
        width, height, scale = image.width, image.height, 1.0
        if self._max_pixels and width * height > self._max_pixels:
            scale = (self._max_pixels / (width * height)) ** 0.5
            image = (image if image.mode == "RGB" else image.convert("RGB")).resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.BILINEAR, reducing_gap=2.0)
        bgr = np.array(np.asarray(image if image.mode == "RGB" else image.convert("RGB"))[:, :, ::-1], order="C")  # a copy: formulas are painted over
        with self._lock:
            formulas, charts = self._formulas.find(bgr) if self._formulas else ([], [])
            for f in formulas:  # read already; hidden so that they do not come out a second time as wrong text
                cover(bgr, f.bbox)
            found = self._ocr.read(bgr)["lines"]
            charts = [(box, self._read_chart(bgr, box)) for box in charts]
        rows: dict[int, list[Part]] = {}
        for ln in found:
            part = Part(ln["text"], ln["confidence"] * 100, bounds(ln["box"]))
            if not any(inside(part.box, box) for box, _ in charts):
                rows.setdefault(ln["row"], []).append(part)
        placed = [*rows.values()]
        for f in formulas:
            place(placed, Part(f"${f.latex}$", f.confidence, f.bbox, f.latex))

        def on_page(box: Box) -> tuple[int, int, int, int]:
            x0, y0, x1, y1 = box
            return int(min(max(x0 / scale, 0), width)), int(min(max(y0 / scale, 0), height)), int(min(max(x1 / scale, 0), width)), int(min(max(y1 / scale, 0), height))

        def line(parts: list[Part]) -> Line:
            chars = sum(len(p.text) for p in parts) or 1
            return Line(" ".join(p.text for p in parts), round(sum(p.confidence * len(p.text) for p in parts) / chars, 1),
                        on_page(union([p.box for p in parts])), [p.latex for p in parts if p.latex],
                        [Word(p.text, p.confidence, on_page(p.box)) for p in parts])

        lines = [line(parts) for parts in placed]
        blocks = [Block(union([ln.bbox for ln in lines]), lines)] if lines else []
        for _, parts in charts:
            if parts:
                chart = [line(p) for p in parts]
                blocks.append(Block(union([ln.bbox for ln in chart]), chart, "chart"))
        return PageOCR(width, height, blocks)

    def _read_chart(self, bgr: np.ndarray, box: Box) -> list[list["Part"]]:
        """The words and axis numbers printed on a chart, read from an enlarged copy of it."""
        x0, y0, x1, y1 = (int(v) for v in box)
        zoom = 2 if max(x1 - x0, y1 - y0) <= 1200 else 1
        image = cv2.resize(bgr[y0:y1, x0:x1], None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
        parts = []
        for ln in self._ocr.read(np.ascontiguousarray(image))["lines"]:
            a = bounds(ln["box"])
            parts.append((ln["row"], Part(ln["text"], ln["confidence"] * 100, (a[0] / zoom + x0, a[1] / zoom + y0, a[2] / zoom + x0, a[3] / zoom + y0))))
        return chart_rows(parts)

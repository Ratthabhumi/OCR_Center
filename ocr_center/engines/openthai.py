"""OpenThai OCR Text adapter (optional). Thai + English line OCR on the CPU, without an LLM.

The model and its runtime are not part of this project. scripts/fetch_openthai.py downloads
a pinned, hash-checked copy; OCR_OPENTHAI_DIR points at it. See docs/benchmark.md.
"""

import importlib.util
import logging
import sys
import threading
from pathlib import Path

import numpy as np
from PIL import Image

from . import Block, Line, OCREngine, PageOCR

log = logging.getLogger(__name__)

# The same model on ONNX Runtime without its memory arena, reading fewer lines at a time.
# OpenVINO keeps growing with each new page size and does not fit in 512 MB.
LOW_MEMORY = {"runtime": {"backend": "onnxruntime", "ort_low_memory": True}, "rec": {"batch": 4}}
LOW_MEMORY_PIXELS = 6_000_000  # the runtime makes several full-size copies of the page


class OpenThaiEngine:
    name = "openthai"
    reads_original = True  # does its own scaling, colour and layout handling, for both languages at once

    def __init__(self, model_dir: str, fallback: OCREngine, threads: int = 4, low_memory: bool = False):
        root = Path(model_dir)
        spec = importlib.util.spec_from_file_location(
            "openthai_runtime", root / "runtime" / "__init__.py", submodule_search_locations=[str(root / "runtime")])
        if not spec or not (root / "rec.onnx").is_file():
            raise RuntimeError(f"no OpenThai model in {root}; in Docker, build with WITH_OPENTHAI=1 (docs/install.md), otherwise run scripts/fetch_openthai.py")
        sys.modules["openthai_runtime"] = module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self._ocr = importlib.import_module("openthai_runtime.line_engine").LineOCR(
            str(root), threads=threads, **(LOW_MEMORY if low_memory else {}))
        self._lock = threading.Lock()
        self.fallback = fallback
        self._max_pixels = LOW_MEMORY_PIXELS if low_memory else None

    def version(self) -> str:
        return "2.2-20261127"

    def available_languages(self) -> list[str]:
        return self.fallback.available_languages()

    def recognize(self, image: Image.Image, language: str) -> PageOCR:
        width, height, scale = image.width, image.height, 1.0
        if self._max_pixels and width * height > self._max_pixels:
            scale = (self._max_pixels / (width * height)) ** 0.5
            image = (image if image.mode == "RGB" else image.convert("RGB")).resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.BILINEAR, reducing_gap=2.0)
        bgr = np.ascontiguousarray(np.asarray(image if image.mode == "RGB" else image.convert("RGB"))[:, :, ::-1])
        with self._lock:
            found = self._ocr.read(bgr)["lines"]
        rows: dict[int, list[dict]] = {}
        for ln in found:
            rows.setdefault(ln["row"], []).append(ln)
        lines = []
        for parts in rows.values():
            xs = [min(max(x / scale, 0), width) for p in parts for x, _ in p["box"]]
            ys = [min(max(y / scale, 0), height) for p in parts for _, y in p["box"]]
            chars = sum(len(p["text"]) for p in parts) or 1
            confidence = round(100 * sum(p["confidence"] * len(p["text"]) for p in parts) / chars, 1)
            lines.append(Line(" ".join(p["text"] for p in parts), confidence, (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))))
        if not lines:
            return PageOCR(width, height, [])
        boxes = [ln.bbox for ln in lines]
        bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        return PageOCR(width, height, [Block(bbox, lines)])

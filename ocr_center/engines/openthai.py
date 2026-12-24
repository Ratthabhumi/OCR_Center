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


class OpenThaiEngine:
    name = "openthai"
    reads_original = True  # does its own scaling, colour and layout handling, for both languages at once

    def __init__(self, model_dir: str, fallback: OCREngine, threads: int = 4):
        root = Path(model_dir)
        spec = importlib.util.spec_from_file_location(
            "openthai_runtime", root / "runtime" / "__init__.py", submodule_search_locations=[str(root / "runtime")])
        if not spec or not (root / "rec.onnx").is_file():
            raise RuntimeError(f"no OpenThai model in {root}; in Docker, build with WITH_OPENTHAI=1 (docs/install.md), otherwise run scripts/fetch_openthai.py")
        sys.modules["openthai_runtime"] = module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self._ocr = importlib.import_module("openthai_runtime.line_engine").LineOCR(str(root), threads=threads)
        self._lock = threading.Lock()
        self.fallback = fallback

    def version(self) -> str:
        return "2.2-20261127"

    def available_languages(self) -> list[str]:
        return self.fallback.available_languages()

    def recognize(self, image: Image.Image, language: str) -> PageOCR:
        bgr = np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])
        with self._lock:
            found = self._ocr.read(bgr)["lines"]
        rows: dict[int, list[dict]] = {}
        for ln in found:
            rows.setdefault(ln["row"], []).append(ln)
        lines = []
        for parts in rows.values():
            xs = [min(max(x, 0), image.width) for p in parts for x, _ in p["box"]]
            ys = [min(max(y, 0), image.height) for p in parts for _, y in p["box"]]
            chars = sum(len(p["text"]) for p in parts) or 1
            confidence = round(100 * sum(p["confidence"] * len(p["text"]) for p in parts) / chars, 1)
            lines.append(Line(" ".join(p["text"] for p in parts), confidence, (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys)))))
        if not lines:
            return PageOCR(image.width, image.height, [])
        boxes = [ln.bbox for ln in lines]
        bbox = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        return PageOCR(image.width, image.height, [Block(bbox, lines)])

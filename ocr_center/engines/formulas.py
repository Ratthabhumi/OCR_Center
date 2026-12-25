"""Finds formulas and charts on a page, and reads the formulas as LaTeX (optional, used by the OpenThai engine).

Two models, neither part of this project: PP-DocLayoutV3 finds the regions, Pix2Text MFR 1.5 reads a
formula. scripts/fetch_formulas.py downloads pinned, hash-checked copies; OCR_FORMULAS_DIR points at them.
Charts are only located: no values are read from their curves or bars.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

Box = tuple[int, int, int, int]

# PP-DocLayoutV3 class numbers, from its inference.yml
CHART, DISPLAY_FORMULA, INLINE_FORMULA = 3, 5, 15
PICTURES = {8, 9, 13, 14, 16, 20}  # footer, footer image, header image, image, page number, seal: they do not show where the text is
MIN_REGION = 0.15  # low, because a wrong region is caught by is_formula() and MIN_READING
MIN_CHART = 0.5
MIN_READING = 0.5  # below this mean token probability the ordinary OCR text is kept
ZOOM_BELOW = 0.7  # look again at the written part when it covers less of the page than this
MAX_TOKENS = 384


@dataclass
class Formula:
    bbox: Box
    latex: str
    confidence: float  # 0-100


def _area(b: Box) -> int:
    return max(0, b[2] - b[0]) * max(0, b[3] - b[1])


def overlap(a: Box, b: Box) -> float:
    """Shared area as a part of the smaller box."""
    shared = _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    return shared / max(1, min(_area(a), _area(b)))


def tidy(latex: str) -> str:
    r"""The model writes 'd _ { 1 }'. Only the space that ends a command such as \sigma x is needed."""
    out = ""
    for token in re.findall(r"\\[A-Za-z]+|\\.|\S", latex):
        if re.search(r"\\[A-Za-z]+$", out) and token[0].isalpha():
            out += " "
        out += token
    return out


def is_formula(latex: str) -> bool:
    """Complete LaTeX with something ordinary OCR cannot write: a script, a symbol or a fraction.
    Plain words and signs such as 'Vega < 0' are left to the OCR engine."""
    if not re.search(r"[\^_]|\\(?!mathrm|mathbf|mathit|mathsf|text|operatorname|begin|end|left|right|quad|qquad|big)[A-Za-z]+", latex):
        return False
    bare = re.sub(r"\\.", "", latex)
    depth = 0
    for ch in bare:
        depth += (ch == "{") - (ch == "}")
        if depth < 0:
            return False
    return depth == 0 and latex.count(r"\begin") == latex.count(r"\end")


def whole_symbols(bgr: np.ndarray, box: Box) -> Box:
    """Widen a box whose side cuts through a word: 'max(S - K)' is sometimes found from the x on."""
    x0, y0, x1, y1 = box
    reach, gap = 2 * (y1 - y0), max(3, round(0.15 * (y1 - y0)))
    left, right = max(0, x0 - reach), min(bgr.shape[1], x1 + reach)
    grey = cv2.cvtColor(bgr[y0:y1, left:right], cv2.COLOR_BGR2GRAY)
    _, ink = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if ink.mean() > 127:
        ink = 255 - ink
    columns = (ink > 0).sum(axis=0) > 0

    def walk(start: int, step: int) -> int:
        edge, empty, i = start, 0, start
        while 0 <= i < len(columns) and empty < gap:
            empty = 0 if columns[i] else empty + 1
            if columns[i]:
                edge = i
            i += step
        return edge if empty >= gap else start  # ran into the limit: this is a frame or a picture, not a word

    return left + min(x0 - left, walk(x0 - left, -1)), y0, left + max(x1 - left, walk(x1 - left - 1, 1) + 1), y1


class FormulaReader:
    def __init__(self, model_dir: str, threads: int = 4):
        root = Path(model_dir)
        if not (root / "layout.onnx").is_file():
            raise RuntimeError(f"no formula models in {root}; in Docker, build with WITH_FORMULAS=1 (docs/install.md), otherwise run scripts/fetch_formulas.py")
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.enable_cpu_mem_arena = False  # keep no memory between pages
        self._layout, self._encoder, self._decoder = (
            ort.InferenceSession(str(root / f"{name}.onnx"), options, providers=["CPUExecutionProvider"]) for name in ("layout", "encoder", "decoder"))
        tokens = json.loads((root / "tokenizer.json").read_text(encoding="utf-8"))
        self._special = {t["id"] for t in tokens["added_tokens"]}
        self._vocab = {i: t for t, i in tokens["model"]["vocab"].items()}
        # Byte-level BPE writes each byte as one printable character; this is the way back.
        plain = [*range(33, 127), *range(161, 173), *range(174, 256)]
        self._bytes = {chr(b): b for b in plain} | {chr(256 + n): b for n, b in enumerate(b for b in range(256) if b not in plain)}

    def find(self, bgr: np.ndarray) -> tuple[list[Formula], list[Box]]:
        """Formulas that could be read, and the boxes of charts."""
        height, width = bgr.shape[:2]
        regions = self._regions(bgr)
        written = [b for kind, _, b in regions if kind not in PICTURES]
        if written:
            x0, y0 = min(b[0] for b in written), min(b[1] for b in written)
            x1, y1 = max(b[2] for b in written), max(b[3] for b in written)
            mx, my = (x1 - x0) // 25, (y1 - y0) // 25
            x0, y0, x1, y1 = max(0, x0 - mx), max(0, y0 - my), min(width, x1 + mx), min(height, y1 + my)
            # The model sees a page at 800 x 800. A slide in a photo of a room is small there, so look at it alone.
            if (x1 - x0) * (y1 - y0) < ZOOM_BELOW * width * height:
                near = self._regions(bgr[y0:y1, x0:x1])
                regions = [(k, s, (b[0] + x0, b[1] + y0, b[2] + x0, b[3] + y0)) for k, s, b in near] + regions
        charts: list[Box] = []
        for kind, score, box in regions:
            if kind == CHART and score >= MIN_CHART and not any(overlap(box, c) > 0.5 for c in charts):
                charts.append(box)
        found: list[Formula] = []
        candidates = [(s, b) for k, s, b in regions if k in (DISPLAY_FORMULA, INLINE_FORMULA)]
        for _, box in sorted(candidates, key=lambda c: -c[0]):
            if any(overlap(box, f.bbox) > 0.3 for f in found) or any(overlap(box, c) > 0.5 for c in charts):
                continue
            x0, y0, x1, y1 = box = whole_symbols(bgr, box)
            latex, sure = self._read(bgr[max(0, y0 - 3):y1 + 3, max(0, x0 - 4):x1 + 4])
            if sure >= MIN_READING and is_formula(latex):
                found.append(Formula(box, latex, round(100 * sure, 1)))
        return found, charts

    def _regions(self, bgr: np.ndarray) -> list[tuple[int, float, Box]]:
        height, width = bgr.shape[:2]
        x = cv2.resize(bgr, (800, 800), interpolation=cv2.INTER_CUBIC)[:, :, ::-1].astype(np.float32) / 255
        rows = self._layout.run(None, {
            "image": x.transpose(2, 0, 1)[None], "im_shape": np.array([[800, 800]], np.float32),
            "scale_factor": np.array([[800 / height, 800 / width]], np.float32)})[0]
        out = []
        for r in rows:
            box = (max(0, int(r[2])), max(0, int(r[3])), min(width, int(r[4])), min(height, int(r[5])))
            if r[1] >= MIN_REGION and box[2] - box[0] > 4 and box[3] - box[1] > 4:
                out.append((int(r[0]), float(r[1]), box))
        return out

    def _read(self, bgr: np.ndarray) -> tuple[str, float]:
        """LaTeX and the mean probability of its tokens. ('', 0) when the model does not come to an end."""
        x = cv2.resize(bgr, (384, 384), interpolation=cv2.INTER_CUBIC)[:, :, ::-1].astype(np.float32) / 127.5 - 1
        seen = self._encoder.run(None, {"pixel_values": x.transpose(2, 0, 1)[None]})[0]
        ids, sure = [1], []
        while len(ids) < MAX_TOKENS:
            logits = self._decoder.run(None, {"input_ids": np.array([ids], np.int64), "encoder_hidden_states": seen})[0][0, -1]
            best = int(logits.argmax())
            sure.append(1 / float(np.exp(logits - logits[best]).sum()))
            if best == 2:
                text = bytes(self._bytes.get(ch, 63) for i in ids if i not in self._special for ch in self._vocab.get(i, ""))
                return tidy(text.decode("utf-8", "replace")), sum(sure) / len(sure)
            ids.append(best)
        return "", 0.0

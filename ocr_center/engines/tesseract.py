"""Tesseract 5 adapter (Thai + English), run as a subprocess.

Using the CLI rather than a Python binding keeps the dependency surface to the
system `tesseract` binary and its traineddata.
"""

import csv
import functools
import re
import subprocess
import tempfile
import unicodedata
from collections import OrderedDict
from pathlib import Path

from PIL import Image

from . import Block, Line, PageOCR, Word

# Tesseract's Thai model often emits SARA AM (U+0E33) decomposed as NIKHAHIT +
# SARA AA, sometimes with a tone mark in between ("จํานวน" instead of "จำนวน").
_SARA_AM = re.compile("\u0e4d([\u0e48-\u0e4b]?)\u0e32")


def normalize_thai(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return _SARA_AM.sub(lambda m: m.group(1) + "\u0e33", text)


class TesseractEngine:
    name = "tesseract"

    def __init__(self, tessdata_dir: str | None = None, timeout_s: int = 180, psm: int = 3):
        self.tessdata_dir = tessdata_dir
        self.timeout_s = timeout_s
        self.psm = psm

    @functools.cache
    def version(self) -> str:
        out = subprocess.run(["tesseract", "--version"], capture_output=True, text=True, check=True)
        return (out.stdout or out.stderr).splitlines()[0].replace("tesseract ", "").strip()

    def available_languages(self) -> list[str]:
        cmd = ["tesseract", "--list-langs"] + self._tessdata_args()
        out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
        return [ln.strip() for ln in out.splitlines()[1:] if ln.strip()]

    def _tessdata_args(self) -> list[str]:
        return ["--tessdata-dir", self.tessdata_dir] if self.tessdata_dir else []

    def recognize(self, image: Image.Image, language: str) -> PageOCR:
        with tempfile.TemporaryDirectory(prefix="ocr-") as tmp:
            src = Path(tmp) / "page.png"
            image.save(src)
            cmd = [
                "tesseract", str(src), str(Path(tmp) / "out"),
                "-l", language, "--psm", str(self.psm),
                *self._tessdata_args(), "txt", "tsv",
            ]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout_s)
            except subprocess.TimeoutExpired:
                raise RuntimeError(f"OCR of one page took longer than {self.timeout_s} seconds") from None
            if proc.returncode != 0:
                raise RuntimeError(f"tesseract failed: {proc.stderr.strip()[-500:]}")
            tsv = (Path(tmp) / "out.tsv").read_text(encoding="utf-8")
            txt = (Path(tmp) / "out.txt").read_text(encoding="utf-8")
        return _parse_tsv(tsv, txt, image.width, image.height)


def _compact(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _parse_tsv(tsv: str, txt: str, width: int, height: int) -> PageOCR:
    """Build lines/blocks from TSV (boxes, confidence) but take each line's text
    from Tesseract's plain-text output: TSV splits Thai into glyph clusters and
    loses the real word spacing, the text renderer keeps it."""
    txt_lines = [ln for ln in txt.split("\n") if ln.strip()]
    # Group words into lines and lines into paragraphs (Tesseract block+par).
    paras: "OrderedDict[tuple, OrderedDict[tuple, list[dict]]]" = OrderedDict()
    for row in csv.DictReader(tsv.splitlines(), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row.get("level") != "5":
            continue
        text = (row.get("text") or "").strip()
        if not text:
            continue
        pkey = (row["page_num"], row["block_num"], row["par_num"])
        lkey = pkey + (row["line_num"],)
        paras.setdefault(pkey, OrderedDict()).setdefault(lkey, []).append(row)

    all_lines = [words for lines in paras.values() for words in lines.values()]
    aligned = len(txt_lines) == len(all_lines) and all(
        _compact(t) == _compact("".join(w["text"] for w in words)) for t, words in zip(txt_lines, all_lines)
    )
    line_text = iter(txt_lines)

    blocks: list[Block] = []
    for lines in paras.values():
        block_lines: list[Line] = []
        for words in lines.values():
            x0 = min(int(w["left"]) for w in words)
            y0 = min(int(w["top"]) for w in words)
            x1 = max(int(w["left"]) + int(w["width"]) for w in words)
            y1 = max(int(w["top"]) + int(w["height"]) for w in words)
            confs = [float(w["conf"]) for w in words if float(w["conf"]) >= 0]
            raw = next(line_text).strip() if aligned else _join_words(words)
            text = normalize_thai(raw)
            conf = round(sum(confs) / len(confs), 1) if confs else None
            boxes = [Word(w["text"].strip(), float(w["conf"]), (int(w["left"]), int(w["top"]), int(w["left"]) + int(w["width"]), int(w["top"]) + int(w["height"])))
                     for w in words]
            block_lines.append(Line(text=text, confidence=conf, bbox=(x0, y0, x1, y1), words=boxes))
        bbox = (
            min(ln.bbox[0] for ln in block_lines),
            min(ln.bbox[1] for ln in block_lines),
            max(ln.bbox[2] for ln in block_lines),
            max(ln.bbox[3] for ln in block_lines),
        )
        blocks.append(Block(bbox=bbox, lines=block_lines))
    return PageOCR(width=width, height=height, blocks=blocks)


def _join_words(words: list[dict]) -> str:
    """Fallback when text and TSV disagree: glue Thai glyph clusters, space the rest."""
    out = words[0]["text"]
    for prev, w in zip(words, words[1:]):
        gap = int(w["left"]) - (int(prev["left"]) + int(prev["width"]))
        thai = _THAI.search(prev["text"][-1:]) or _THAI.search(w["text"][:1])
        out += ("" if thai and gap < 10 else " ") + w["text"]
    return out


_THAI = re.compile("[\u0e00-\u0e7f]")

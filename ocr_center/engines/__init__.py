"""OCR engine adapters.

The rest of the product only depends on `OCREngine` and the `PageOCR` shape, so a
different engine (PaddleOCR, a cloud API, ...) can be added as another module
here without touching storage, API or MCP code.
"""

from dataclasses import dataclass, field
from typing import Protocol

from PIL import Image


@dataclass
class Word:
    """A piece of a line with its own box: a word for Tesseract, whatever the detector found for OpenThai."""
    text: str
    confidence: float
    bbox: tuple[int, int, int, int]


@dataclass
class Line:
    text: str
    confidence: float | None  # 0-100, None when the engine gives none
    bbox: tuple[int, int, int, int]  # x0, y0, x1, y1 in page pixels
    formulas: list[str] = field(default_factory=list)  # LaTeX in this line; in `text` each stands between $ signs
    words: list[Word] = field(default_factory=list)  # not stored; lets a second engine see what this one left out


@dataclass
class Block:
    bbox: tuple[int, int, int, int]
    lines: list[Line] = field(default_factory=list)
    kind: str = "text"  # or "chart": the labels and axis numbers printed on a chart, not its data


@dataclass
class PageOCR:
    width: int
    height: int
    blocks: list[Block]

    @property
    def lines(self) -> list[Line]:
        return [ln for b in self.blocks for ln in b.lines]

    @property
    def mean_confidence(self) -> float | None:
        confs = [ln.confidence for ln in self.lines if ln.confidence is not None]
        return round(sum(confs) / len(confs), 1) if confs else None


class OCREngine(Protocol):
    name: str

    def version(self) -> str: ...
    def recognize(self, image: Image.Image, language: str) -> PageOCR: ...


def get_engine(name: str = "tesseract", **kwargs) -> OCREngine:
    if name == "tesseract":
        from .tesseract import TesseractEngine

        return TesseractEngine(**kwargs)
    if name == "openthai":
        from .openthai import OpenThaiEngine

        return OpenThaiEngine(**kwargs)
    raise ValueError(f"unknown OCR engine: {name}")

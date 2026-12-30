"""Searchable PDF: the original pages plus an invisible text layer.

The layer is written from the stored result and the saved corrections, so searching the PDF finds
the same text as the web page, whichever engine read the document. Nothing is recognised again.

  * Pages that only show an image keep their content; the text is added on top.
  * A PDF page whose own text is right (used as is, not corrected) is not touched.
  * A PDF page whose own text is wrong (broken Thai layer) or was corrected becomes a picture of
    itself, because leaving the old text in would make both versions searchable.
"""

import io
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import img2pdf
import pikepdf
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from pikepdf import Array, Dictionary, Name
from PIL import Image, ImageOps, ImageSequence

from .pipeline import PDF_MIME, PDFIUM_LOCK, open_pdf

RASTER_DPI = 200  # for pages that have to become a picture
MAX_PAGE_PT = 14_000  # PDF readers stop at 14,400
CHAR_WIDTH = 500  # every glyph is half an em wide, then stretched to fill its line

Box = tuple[float, float, float, float]  # x0, y0, x1, y1 as shares of the displayed page, from its top left


class ExportError(Exception):
    pass


@dataclass
class PageText:
    text: str  # what the PDF should contain, corrections applied
    keep_layer: bool  # the page's own text layer is that text
    lines: list[tuple[str, Box]] | None  # OCR lines and positions; None when the text came from the PDF


def page_texts(result: dict, final: dict[int, str], corrected: set[int]) -> list[PageText]:
    out = []
    for p in result["pages"]:
        n, lines = p["page"], None
        if p["source"] == "ocr":
            w, h = p["width"] or 1, p["height"] or 1
            lines = [(ln["text"], (ln["bbox"][0] / w, ln["bbox"][1] / h, ln["bbox"][2] / w, ln["bbox"][3] / h))
                     for b in p["blocks"] for ln in b["lines"]]
        # "Checked" without a change also saves the text; that is no reason to replace a page.
        same = n not in corrected or _words(final[n]) == _words(p["text"])
        out.append(PageText(final[n], p["source"] != "ocr" and same, lines))
    return out


def _words(text: str) -> list[str]:
    return text.split()


def place_lines(text: str, known: list[tuple[str, Box]]) -> list[tuple[str, Box]]:
    """Give every line of `text` a position. Unchanged and edited lines take the place of their OCR
    line. An added line has no place of its own, so it shares the box of the line before it."""
    now = [t.strip() for t in text.split("\n") if t.strip()]
    links: list[int | None] = [None] * len(now)
    for _, i0, i1, j0, j1 in SequenceMatcher(None, [t.strip() for t, _ in known], now, autojunk=False).get_opcodes():
        if i1 - i0 == j1 - j0:
            links[j0:j1] = range(i0, i1)
    groups: list[tuple[Box, list[str]]] = []
    waiting: list[str] = []
    for line, link in zip(now, links):
        if link is not None:
            groups.append((known[link][1], [*waiting, line]))
            waiting = []
        elif groups:
            groups[-1][1].append(line)
        else:
            waiting.append(line)
    if waiting:  # no line could be matched: spread them down the page
        groups.append(((0.05, 0.05, 0.95, min(0.95, 0.05 + 0.03 * len(waiting))), waiting))
    out = []
    for (x0, y0, x1, y1), lines in groups:
        step = (y1 - y0) / len(lines)
        out += [(line, (x0, y0 + k * step, x1, y0 + (k + 1) * step)) for k, line in enumerate(lines)]
    return out


def build(src: Path, mime: str, pages: list[PageText], dst: Path) -> None:
    pdf = _open(src, mime, len(pages))
    with pdf:
        if len(pdf.pages) != len(pages):
            raise ExportError("the file does not have the pages of its OCR result")
        font = _TextFont()
        original = None
        try:
            if mime == PDF_MIME:
                original, _ = open_pdf(src)
            layers = []
            for i, (page, want) in enumerate(zip(pdf.pages, pages)):
                if want.keep_layer:
                    continue
                geometry = _Geometry(page)
                known = want.lines or []
                if original is not None:
                    with PDFIUM_LOCK:
                        view = original[i]
                        try:
                            own_text = _own_lines(view, geometry)
                            picture = _picture(view) if own_text else None
                        finally:
                            view.close()
                    if picture:
                        _replace_content(pdf, page, geometry, picture)
                    if want.lines is None:
                        known = own_text
                layers.append((page, _text_operators(place_lines(want.text, known), geometry, font)))
        finally:
            if original is not None:
                with PDFIUM_LOCK:
                    original.close()
        if font.cids:
            shared = pdf.make_indirect(font.build(pdf))
            for page, ops in layers:
                name = page.add_resource(shared, Name.Font)
                page.contents_add(pdf.make_stream(b"q\n"), prepend=True)
                page.contents_add(pdf.make_stream(b"\nQ\n" + ops.replace(b"/TEXT", bytes(name))))
        pdf.save(dst)


def _open(src: Path, mime: str, count: int) -> pikepdf.Pdf:
    try:
        if mime == PDF_MIME:
            pdf = pikepdf.open(src)
            if pdf.is_encrypted:
                raise ExportError("the PDF is protected")
            return pdf
        try:
            pdf = pikepdf.open(io.BytesIO(img2pdf.convert(src.read_bytes(), layout_fun=_layout)))
            if len(pdf.pages) == count:
                return pdf
            pdf.close()
        except Exception:  # transparency, mirrored photos and rare formats: convert the pixels first
            pass
        frames = []
        with Image.open(src) as im:
            for frame in ImageSequence.Iterator(im):
                buf = io.BytesIO()
                rgba = ImageOps.exif_transpose(frame).convert("RGBA")
                Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB").save(buf, "PNG")
                frames.append(buf.getvalue())
        return pikepdf.open(io.BytesIO(img2pdf.convert(frames, layout_fun=_layout)))
    except (pikepdf.PdfError, img2pdf.ImageOpenError, OSError) as e:
        raise ExportError(str(e)) from e


def _layout(width_px: int, height_px: int, dpi: tuple[float, float]) -> tuple[float, float, float, float]:
    w, h = (px * 72 / (d if 50 <= d <= 2400 else 96) for px, d in zip((width_px, height_px), dpi))
    shrink = min(1, MAX_PAGE_PT / max(w, h))
    size = max(w * shrink, 3), max(h * shrink, 3)
    return *size, *size


class _Geometry:
    """Between the page's own coordinates and what a reader sees (crop box and rotation applied)."""

    def __init__(self, page: pikepdf.Page):
        media, crop = ([float(v) for v in box] for box in (page.mediabox, page.cropbox))
        media, crop = (_ordered(b) for b in (media, crop))
        x0, y0, x1, y1 = max(media[0], crop[0]), max(media[1], crop[1]), min(media[2], crop[2]), min(media[3], crop[3])
        if x1 <= x0 or y1 <= y0:
            x0, y0, x1, y1 = media
        self.rotate = int(_inherited(page.obj, "/Rotate") or 0) % 360
        w, h = x1 - x0, y1 - y0
        self.width, self.height = (h, w) if self.rotate in (90, 270) else (w, h)
        # Matrix from "points on the displayed page, origin bottom left" to page coordinates.
        self.matrix = {90: (0, 1, -1, 0, x1, y0), 180: (-1, 0, 0, -1, x1, y1), 270: (0, -1, 1, 0, x0, y1)}.get(
            self.rotate, (1, 0, 0, 1, x0, y0))

    def share(self, left: float, bottom: float, right: float, top: float) -> Box:
        """A box in page coordinates as a Box."""
        a, b, c, d, e, f = self.matrix
        # The linear part is a rotation, so its inverse is its transpose.
        pts = [(a * (x - e) + b * (y - f), c * (x - e) + d * (y - f)) for x, y in ((left, bottom), (right, top))]
        xs, ys = sorted(p[0] / self.width for p in pts), sorted(1 - p[1] / self.height for p in pts)
        return xs[0], ys[0], xs[1], ys[1]


def _ordered(b: list[float]) -> list[float]:
    return [min(b[0], b[2]), min(b[1], b[3]), max(b[0], b[2]), max(b[1], b[3])]


def _inherited(node, key: str):
    for _ in range(50):
        if node is None or key in node:
            break
        node = node.get("/Parent")
    return None if node is None else node.get(key)


def _own_lines(page, geometry: _Geometry) -> list[tuple[str, Box]]:
    """The text lines a PDF page already has, with positions. Needs PDFIUM_LOCK."""
    tp = page.get_textpage()
    try:
        lines, chars, boxes = [], [], []

        def end():
            text = "".join(chars).strip()
            if text and boxes:
                lines.append((text, geometry.share(min(b[0] for b in boxes), min(b[1] for b in boxes),
                                                   max(b[2] for b in boxes), max(b[3] for b in boxes))))
            chars.clear()
            boxes.clear()

        for i in range(tp.count_chars()):
            ch = tp.get_text_range(i, 1)
            if ch in ("\r", "\n", "\r\n"):
                end()
                continue
            chars.append(ch)
            left, bottom, right, top = tp.get_charbox(i)
            if ch.strip() and right > left and top > bottom:
                boxes.append((left, bottom, right, top))
        end()
        return lines
    finally:
        tp.close()


def _picture(page) -> tuple[bytes, int, int]:
    w, h = page.get_size()
    scale = min(RASTER_DPI / 72, (40_000_000 / (w * h)) ** 0.5)
    bitmap = page.render(scale=scale, draw_annots=False)  # annotations stay on the page as they are
    img = bitmap.to_pil().convert("RGB")
    bitmap.close()
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue(), img.width, img.height


def _replace_content(pdf: pikepdf.Pdf, page: pikepdf.Page, g: _Geometry, picture: tuple[bytes, int, int]) -> None:
    data, w, h = picture
    image = pdf.make_stream(data, Type=Name.XObject, Subtype=Name.Image, Width=w, Height=h, ColorSpace=Name.DeviceRGB,
                            BitsPerComponent=8, Filter=Name.DCTDecode)
    page.obj.Resources = Dictionary(XObject=Dictionary(Page=image))
    page.obj.Contents = pdf.make_stream(
        f"q {_nums(*g.matrix)} cm {_nums(g.width, 0, 0, g.height, 0, 0)} cm /Page Do Q".encode())


def _nums(*values: float) -> str:
    return " ".join(f"{v:.4f}".rstrip("0").rstrip(".") for v in values)


def _text_operators(lines: list[tuple[str, Box]], g: _Geometry, font: "_TextFont") -> bytes:
    out = [f"q {_nums(*g.matrix)} cm BT 3 Tr"]
    for text, (x0, y0, x1, y1) in lines:
        height = max((y1 - y0) * g.height, 1)
        width = max((x1 - x0) * g.width, 1)
        natural = len(text) * CHAR_WIDTH / 1000 * height
        out.append(f"/TEXT {_nums(height)} Tf {_nums(100 * width / natural)} Tz "
                   f"1 0 0 1 {_nums(x0 * g.width, (1 - y1) * g.height + 0.2 * height)} Tm <{font.encode(text)}> Tj")
    return "\n".join([*out, "ET Q\n"]).encode()


class _TextFont:
    """A font with one glyph, a box. Each character used gets a code, and ToUnicode says which it is."""

    def __init__(self):
        self.cids: dict[str, int] = {}

    def encode(self, text: str) -> str:
        return "".join(f"{self.cids.setdefault(ch, len(self.cids) + 1):04X}" for ch in text)

    def build(self, pdf: pikepdf.Pdf) -> Dictionary:
        fb = FontBuilder(1000, isTTF=True)
        fb.setupGlyphOrder([".notdef", "blank"])
        fb.setupCharacterMap({0x20: "blank"})
        # A full box, never painted (text mode 3). Readers use its outline to place and select the text;
        # PDFium drops characters without one on rotated pages.
        pen = TTGlyphPen(None)
        pen.moveTo((0, -200))
        for corner in ((0, 800), (CHAR_WIDTH, 800), (CHAR_WIDTH, -200)):
            pen.lineTo(corner)
        pen.closePath()
        fb.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "blank": pen.glyph()})
        fb.setupHorizontalMetrics({".notdef": (CHAR_WIDTH, 0), "blank": (CHAR_WIDTH, 0)})
        fb.setupHorizontalHeader(ascent=800, descent=-200)
        fb.setupNameTable({"familyName": "OCRCenterText", "styleName": "Regular", "psName": "OCRCenterText"})
        fb.setupOS2()
        fb.setupPost()
        buf = io.BytesIO()
        fb.save(buf)
        codes = [f"<{cid:04X}> <{ch.encode('utf-16-be').hex().upper()}>" for ch, cid in self.cids.items()]
        blocks = [codes[i:i + 100] for i in range(0, len(codes), 100)]
        cmap = "\n".join([
            "/CIDInit /ProcSet findresource begin 12 dict begin begincmap",
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
            "/CMapName /Adobe-Identity-UCS def /CMapType 2 def",
            "1 begincodespacerange <0000> <FFFF> endcodespacerange",
            *(f"{len(b)} beginbfchar\n" + "\n".join(b) + "\nendbfchar" for b in blocks),
            "endcmap CMapName currentdict /CMap defineresource pop end end"])
        name = Name("/OCRCenterText")
        descriptor = Dictionary(
            Type=Name.FontDescriptor, FontName=name, Flags=4, FontBBox=Array([0, -200, CHAR_WIDTH, 800]), ItalicAngle=0,
            Ascent=800, Descent=-200, CapHeight=800, StemV=80, FontFile2=pdf.make_stream(buf.getvalue()))
        descendant = Dictionary(
            Type=Name.Font, Subtype=Name.CIDFontType2, BaseFont=name, DW=CHAR_WIDTH, FontDescriptor=pdf.make_indirect(descriptor),
            CIDSystemInfo=Dictionary(Registry=pikepdf.String("Adobe"), Ordering=pikepdf.String("Identity"), Supplement=0),
            CIDToGIDMap=pdf.make_stream(b"\x00\x01" * (len(self.cids) + 1)))
        return Dictionary(Type=Name.Font, Subtype=Name.Type0, BaseFont=name, Encoding=Name("/Identity-H"),
                          DescendantFonts=Array([pdf.make_indirect(descendant)]), ToUnicode=pdf.make_stream(cmap.encode()))

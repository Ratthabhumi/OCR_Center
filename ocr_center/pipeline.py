"""Turn an uploaded file into text, Markdown and a structured JSON result.

Pages are handled one at a time (render -> OCR -> discard) so memory stays flat
for long PDFs. PDF pages that carry a usable text layer skip OCR entirely.
"""

import io
import logging
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageSequence, ImageStat

from .engines import Block, Line, OCREngine, PageOCR
from .engines.pair import fill_gaps

log = logging.getLogger(__name__)

# PDFium is not thread-safe. The OCR worker and page previews share this process, so every
# call into it happens under this lock. It is never held during OCR.
PDFIUM_LOCK = threading.Lock()

PDF_MIME = "application/pdf"
IMAGE_MIMES = {"image/png", "image/jpeg", "image/tiff", "image/webp", "image/bmp"}
LOW_CONFIDENCE = 60.0
NOISE_THRESHOLD = 3.5  # mean |img - median3(img)|; scanned speckle noise scores >5
MIN_OCR_WIDTH = 1600  # upscale small images (phone screenshots, low-dpi scans)
MAX_UPSCALED_PIXELS = 60_000_000  # ...but not very tall ones: x2 or x3 would need gigabytes
AUTO_INVERT = False  # tested on the RawData screenshots: no gain (line CER 0.149 vs 0.147), so off by default
DARK_MEAN = 110  # mean grey level below which a page is treated as dark-mode


class ProcessingError(Exception):
    """A document cannot be processed (corrupt, unsupported, too many pages)."""


@dataclass
class ProcessResult:
    text: str
    markdown: str
    pages: list[dict]
    warnings: list[str] = field(default_factory=list)

    @property
    def page_count(self) -> int:
        return len(self.pages)


def sniff_mime(head: bytes) -> str | None:
    if head.startswith(b"%PDF-"):
        return PDF_MIME
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "image/tiff"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"BM"):
        return "image/bmp"
    return None


def preprocess(img: Image.Image) -> tuple[Image.Image, list[str]]:
    steps: list[str] = []
    img = ImageOps.exif_transpose(img).convert("L")
    if AUTO_INVERT and ImageStat.Stat(img).mean[0] < DARK_MEAN:
        img = ImageOps.invert(img)
        steps.append("invert_dark")
    factor = 2 if img.width * 2 >= MIN_OCR_WIDTH else 3
    if img.width < MIN_OCR_WIDTH and img.width * img.height * factor**2 <= MAX_UPSCALED_PIXELS:
        img = img.resize((img.width * factor, img.height * factor), Image.LANCZOS)
        steps.append(f"upscale_x{factor}")
    elif img.width >= MIN_OCR_WIDTH:
        med = img.filter(ImageFilter.MedianFilter(3))
        noise = ImageStat.Stat(ImageChops.difference(img, med)).mean[0]
        if noise > NOISE_THRESHOLD:
            img = med
            steps.append("denoise_median3")
    return img, steps


# --- PDF text-layer quality ---------------------------------------------------
# Many Thai PDFs carry a broken text layer (legacy fonts, PUA glyphs, marks
# re-ordered by the producer). Using it blindly gives garbage, so we check it.
_THAI_MARK = "\u0e31\u0e34-\u0e3a\u0e47-\u0e4e"
_ORPHAN_MARK = re.compile(f"(^|[^\u0e01-\u0e2e\u0e30-\u0e3a\u0e40-\u0e4e{_THAI_MARK}])[{_THAI_MARK}]", re.M)
_PUA = re.compile("[\ue000-\uf8ff\ufffd]")


def text_layer_is_usable(text: str) -> tuple[bool, str]:
    stripped = re.sub(r"\s+", "", text)
    if len(stripped) < 20:
        return False, "no text layer"
    bad = len(_ORPHAN_MARK.findall(text)) + len(_PUA.findall(text))
    thai = len(re.findall("[\u0e00-\u0e7f]", text))
    if bad and bad / max(thai, 1) > 0.002:
        return False, f"text layer looks corrupted ({bad} misplaced Thai marks / private-use glyphs)"
    return True, ""


def _iter_pdf_pages(path: Path, dpi: int, max_pages: int, max_pixels: int) -> Iterator[tuple[int, str | None, str, Image.Image | None]]:
    pdf, n = open_pdf(path)
    try:
        if n == 0:
            raise ProcessingError("PDF has no pages")
        if n > max_pages:
            raise ProcessingError(f"PDF has {n} pages; the limit is {max_pages}")
        for i in range(n):
            with PDFIUM_LOCK:
                item = _read_pdf_page(pdf, i, dpi, max_pixels)
            yield item
    finally:
        with PDFIUM_LOCK:
            pdf.close()


def open_pdf(path: Path) -> tuple[pdfium.PdfDocument, int]:
    with PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as e:
            raise ProcessingError(f"cannot open PDF: {e}") from e
        return pdf, len(pdf)


def _read_pdf_page(pdf: pdfium.PdfDocument, i: int, dpi: int, max_pixels: int) -> tuple[int, str | None, str, Image.Image | None]:
    page = pdf[i]
    try:
        tp = page.get_textpage()
        text = tp.get_text_bounded().replace("\r\n", "\n")
        tp.close()
        ok, why = text_layer_is_usable(text)
        if ok:
            return i + 1, text, "", None
        w, h = page.get_size()
        scale = dpi / 72
        if w * h * scale * scale > max_pixels:
            scale = (max_pixels / (w * h)) ** 0.5
        bitmap = page.render(scale=scale, grayscale=True)
        img = bitmap.to_pil()
        bitmap.close()
        return i + 1, None, "" if why == "no text layer" else why, img
    finally:
        page.close()


def preview_page(path: Path, mime: str, page_no: int, max_side: int, max_pixels: int | None = None) -> bytes | None:
    """One page of the original as JPEG, at most `max_side` pixels on its longer side.
    None when there is no such page. Orientation matches what OCR saw, so line boxes fit."""
    if mime == PDF_MIME:
        if not PDFIUM_LOCK.acquire(timeout=20):
            raise TimeoutError("PDF renderer is busy")
        try:
            try:
                pdf = pdfium.PdfDocument(str(path))
            except pdfium.PdfiumError as e:
                raise ProcessingError(f"cannot open PDF: {e}") from e
            try:
                if not 1 <= page_no <= len(pdf):
                    return None
                page = pdf[page_no - 1]
                try:
                    bitmap = page.render(scale=max_side / max(page.get_size()))
                    img = bitmap.to_pil().convert("RGB")
                    bitmap.close()
                finally:
                    page.close()
            except pdfium.PdfiumError as e:
                raise ProcessingError(f"cannot show this page: {e}") from e
            finally:
                pdf.close()
        finally:
            PDFIUM_LOCK.release()
    else:
        try:
            with Image.open(path) as im:
                if not 1 <= page_no <= getattr(im, "n_frames", 1):
                    return None
                im.seek(page_no - 1)
                _check_pixels(im, max_pixels)
                im.draft("RGB", (max_side, max_side))  # JPEG only: decode at a reduced size
                img = ImageOps.exif_transpose(im).convert("RGB")
        except (OSError, Image.DecompressionBombError) as e:
            raise ProcessingError(f"cannot open image: {e}") from e
        img.thumbnail((max_side, max_side), Image.LANCZOS)
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def _check_pixels(im: Image.Image, max_pixels: int | None) -> None:
    if max_pixels and im.width * im.height > max_pixels:
        raise ProcessingError(f"image is {im.width}x{im.height}; the limit is {max_pixels // 1_000_000} megapixels")


def _iter_image_pages(path: Path, max_pages: int, max_pixels: int | None) -> Iterator[tuple[int, str | None, str, Image.Image | None]]:
    try:
        im = Image.open(path)
        _check_pixels(im, max_pixels)  # before decoding: a small file can hold a huge image
        im.load()
    except (OSError, Image.DecompressionBombError) as e:
        raise ProcessingError(f"cannot open image: {e}") from e
    if getattr(im, "n_frames", 1) == 1:  # no copy: a second 16-megapixel bitmap is 48 MB
        yield 1, None, "", im
        return
    for i, frame in enumerate(ImageSequence.Iterator(im)):
        if i >= max_pages:
            raise ProcessingError(f"image has more than {max_pages} frames")
        _check_pixels(frame, max_pixels)
        yield i + 1, None, "", frame.copy()


def _text_layer_page(text: str) -> PageOCR:
    lines = [Line(text=t.strip(), confidence=None, bbox=(0, 0, 0, 0)) for t in text.split("\n") if t.strip()]
    # Paragraphs: split on blank lines in the original text.
    blocks, cur = [], []
    for raw in text.split("\n"):
        if raw.strip():
            cur.append(Line(text=raw.strip(), confidence=None, bbox=(0, 0, 0, 0)))
        elif cur:
            blocks.append(Block(bbox=(0, 0, 0, 0), lines=cur))
            cur = []
    if cur:
        blocks.append(Block(bbox=(0, 0, 0, 0), lines=cur))
    return PageOCR(width=0, height=0, blocks=blocks or [Block(bbox=(0, 0, 0, 0), lines=lines)])


_THAI_CH = re.compile("[\u0e00-\u0e7f]")
_LATIN_CH = re.compile("[A-Za-z]")
THAI_SHARE_MIN = 0.05  # below this share of Thai letters a page is treated as English
RETRY_BELOW = 50.0  # retry with a second pass when the first has no text or mean confidence below this


def recognize_page(img: Image.Image, language: str, engine: OCREngine) -> tuple[PageOCR, str, str]:
    """OCR one preprocessed page. language 'auto' compares candidates instead of
    trusting OSD: tha+eng first; if almost no Thai letters came out, try eng alone
    (tha+eng injects Thai garbage into English pages) and keep the more confident one."""
    if language != "auto":
        return engine.recognize(img, language), language, "fixed by request"
    ocr = engine.recognize(img, "tha+eng")
    text = " ".join(ln.text for ln in ocr.lines)
    thai, latin = len(_THAI_CH.findall(text)), len(_LATIN_CH.findall(text))
    share = thai / max(thai + latin, 1)
    if share >= THAI_SHARE_MIN:
        return ocr, "tha+eng", f"thai letter share {share:.2f} >= {THAI_SHARE_MIN}"
    alt = engine.recognize(img, "eng")
    c1, c2 = ocr.mean_confidence or 0, alt.mean_confidence or 0
    if c2 >= c1 - 2:
        return alt, "eng", f"thai letter share {share:.2f}; eng confidence {c2} vs tha+eng {c1}"
    return ocr, "tha+eng", f"thai letter share {share:.2f}; tha+eng confidence {c1} higher than eng {c2}"


def process_file(path: Path, mime: str, language: str, engine: OCREngine, *, dpi: int = 300, max_pages: int = 300,
                 max_page_pixels: int = 60_000_000, refuse_large_images: bool = False, budget_s: float | None = None) -> ProcessResult:
    if mime == PDF_MIME:
        pages_iter = _iter_pdf_pages(path, dpi, max_pages, max_page_pixels)
    elif mime in IMAGE_MIMES:
        pages_iter = _iter_image_pages(path, max_pages, max_page_pixels if refuse_large_images else None)
    else:
        raise ProcessingError(f"unsupported type {mime}")

    pages: list[dict] = []
    warnings: list[str] = []
    started = time.monotonic()
    for page_no, layer_text, note, img in pages_iter:
        if budget_s and time.monotonic() - started > budget_s:
            raise ProcessingError(f"OCR took longer than {budget_s} seconds")
        page_warnings: list[str] = []
        if layer_text is not None:
            ocr = _text_layer_page(layer_text)
            source, steps = "pdf-text-layer", []
            used_lang, why_lang = "text-layer", "PDF text layer"
        else:
            if note:
                page_warnings.append(f"{note}; used OCR instead")
            source, ocr, page_engine = "ocr", None, engine
            if getattr(engine, "reads_original", False):
                ImageOps.exif_transpose(img, in_place=True)
                steps = []
                used_lang, why_lang = "tha+eng", "the engine reads both languages"
                try:
                    ocr = engine.recognize(img, language)
                except Exception:
                    log.exception("%s failed on page %s", engine.name, page_no)
                if ocr is None or not any(ln.text.strip() for ln in ocr.lines):
                    page_warnings.append(f"{engine.name} {'failed' if ocr is None else 'found no text'}; used {engine.fallback.name}")
                    ocr, page_engine = None, engine.fallback
                elif getattr(engine, "second_read", False):
                    try:
                        # One pass in both languages: trying English alone as well would double the time.
                        limit = getattr(engine, "max_pixels", None)
                        if limit and img.width * img.height > limit:  # a small host: Tesseract gets a smaller page too
                            small = (limit / (img.width * img.height)) ** 0.5
                            img = img.convert("L").resize((round(img.width * small), round(img.height * small)), Image.LANCZOS)
                        second = engine.fallback.recognize(preprocess(img)[0], "tha+eng" if language == "auto" else language)
                        added = fill_gaps(ocr, second)
                        if added:
                            page_warnings.append(f"{engine.name} left out {len(added)}; added from {engine.fallback.name}: {', '.join(added)}")
                    except Exception:  # the page has been read; only the check is missing
                        log.exception("second read failed on page %s", page_no)
                        page_warnings.append(f"second read by {engine.fallback.name} failed")
            if ocr is None:
                img, steps = preprocess(img)
                ocr, used_lang, why_lang = recognize_page(img, language, page_engine)
            own_scaling = getattr(page_engine, "reads_original", False)
            if not own_scaling and (not ocr.lines or (ocr.mean_confidence or 0) < RETRY_BELOW) and img.width < 3000 and img.width * img.height * 4 <= MAX_UPSCALED_PIXELS:
                big = img.resize((img.width * 2, img.height * 2), Image.LANCZOS)
                retry, rl, rw = recognize_page(big, used_lang, page_engine)
                big.close()
                if len(retry.lines) > len(ocr.lines) or (retry.mean_confidence or 0) > (ocr.mean_confidence or 0) + 5:
                    ocr, steps = retry, steps + ["retry_upscale_x2"]
                    page_warnings.append("first pass empty or low confidence; kept 2x upscale retry")
            img.close()
        conf = ocr.mean_confidence
        if source == "ocr" and not ocr.lines:
            page_warnings.append("no text found")
        elif conf is not None and conf < LOW_CONFIDENCE:
            page_warnings.append(f"low OCR confidence ({conf})")
        warnings += [f"page {page_no}: {w}" for w in page_warnings]
        pages.append(_page_dict(page_no, source, steps, ocr, page_warnings, used_lang, why_lang))
        # What really read this page: the fallback when it had to step in, nothing for a text layer.
        pages[-1]["engine"] = page_engine.name if source == "ocr" else None
        pages[-1]["engine_version"] = page_engine.version() if source == "ocr" else None
        log.info("page %s done (%s, conf=%s)", page_no, source, conf)

    text = "\n\n".join(p["text"] for p in pages).strip()
    markdown = _markdown(pages)
    return ProcessResult(text=text, markdown=markdown, pages=pages, warnings=warnings)


def _page_dict(page_no: int, source: str, steps: list[str], ocr: PageOCR, warnings: list[str], lang: str = "", why: str = "") -> dict:
    blocks = [
        {
            "type": b.kind,
            "bbox": list(b.bbox) if source == "ocr" else None,
            "lines": [
                {"text": ln.text.replace("\x00", ""), "confidence": ln.confidence, "bbox": list(ln.bbox) if source == "ocr" else None,
                 **({"formulas": ln.formulas} if ln.formulas else {})}
                for ln in b.lines
            ],
        }
        for b in ocr.blocks
    ]
    text = "\n\n".join("\n".join(ln["text"] for ln in b["lines"]) for b in blocks)
    return {
        "page": page_no,
        "source": source,
        "preprocessing": steps,
        "language": lang,
        "language_rationale": why,
        "width": ocr.width or None,
        "height": ocr.height or None,
        "mean_confidence": ocr.mean_confidence,
        "text": text,
        "blocks": blocks,
        "warnings": warnings,
    }


def _markdown(pages: list[dict]) -> str:
    out = []
    multi = len(pages) > 1
    for p in pages:
        if multi:
            out.append(f"## Page {p['page']}\n")
        for b in p["blocks"]:
            # Hard line breaks keep the document's line structure when rendered.
            out.append("  \n".join(_md_escape(ln["text"]) for ln in b["lines"]) + "\n")
    return "\n".join(out).strip() + "\n"


def _md_escape(s: str) -> str:
    return re.sub(r"^([#>*+-]|\d+\.)(\s)", r"\\\1\2", s)

"""Generate the test documents in samples/ (needs fonts-thai-tlwg).

These are synthetic: a Thai/English invoice rendered clean, as a noisy rotated
"scan", at low resolution, as a 2-page image-only PDF, and as a digital PDF whose
text layer is broken (a common real-world Thai PDF problem), plus an English
letter and a corrupt PDF. Ground truth is written next to them.
"""

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "samples")
TLWG = [Path("/usr/share/fonts/truetype/tlwg"), Path("/usr/share/fonts/opentype/tlwg")]

INVOICE = [
    "ใบแจ้งหนี้ / INVOICE",
    "บริษัท สยามดิจิทัล โซลูชั่น จำกัด",
    "เลขประจำตัวผู้เสียภาษี 0105561234567",
    "เลขที่ใบแจ้งหนี้: INV-2026-00123  วันที่: 15 ธันวาคม 2569",
    "ลูกค้า: คุณสมชาย ใจดี",
    "ที่อยู่: 99/1 ถนนสุขุมวิท แขวงคลองเตย เขตคลองเตย กรุงเทพมหานคร 10110",
    "รายการ                          จำนวน     ราคา",
    "ค่าบริการพัฒนาซอฟต์แวร์             1      45,000.00",
    "Cloud hosting (monthly)            2       3,500.00",
    "ภาษีมูลค่าเพิ่ม 7%                           3,640.00",
    "ยอดรวมทั้งสิ้น (Total)                     55,640.00",
    "กรุณาชำระเงินภายใน 30 วัน Payment due within 30 days.",
]
LETTER = [
    "Northwind Logistics Ltd.",
    "Delivery Confirmation No. DC-88412",
    "Date: 3 November 2026",
    "Consignee: Acme Retail Pte. Ltd., 12 Marina Boulevard, Singapore 018982",
    "Item: Industrial label printer, model LP-4200, quantity 6",
    "Received in good condition. Signed by the warehouse supervisor.",
]


def font(name: str) -> Path:
    for d in TLWG:
        for ext in (".ttf", ".otf"):
            if (d / f"{name}{ext}").exists():
                return d / f"{name}{ext}"
    raise SystemExit(f"font {name} not found: install fonts-thai-tlwg")


def render(lines, fname, size, width=2480):
    f = ImageFont.truetype(str(font(fname)), size)
    img = Image.new("L", (width, 140 + len(lines) * size * 2), 255)
    d = ImageDraw.Draw(img)
    y = 100
    for line in lines:
        d.text((120, y), line, font=f, fill=0)
        y += int(size * 1.9)
    return img


def main() -> None:
    random.seed(7)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "invoice_th_en.txt").write_text("\n".join(INVOICE) + "\n", encoding="utf-8")
    (OUT / "letter_en.txt").write_text("\n".join(LETTER) + "\n", encoding="utf-8")

    clean = render(INVOICE, "Laksaman", 40)
    clean.save(OUT / "invoice_clean.png")

    scan = render(INVOICE, "Garuda", 30).rotate(1.2, expand=True, fillcolor=255).filter(ImageFilter.GaussianBlur(1.0))
    px = scan.load()
    for _ in range(scan.size[0] * scan.size[1] // 60):
        px[random.randrange(scan.size[0]), random.randrange(scan.size[1])] = random.choice([0, 120, 200])
    scan.convert("RGB").save(OUT / "invoice_scan.jpg", quality=60)

    low = render(INVOICE, "Loma", 34)
    low.resize((1240, low.height // 2)).convert("RGB").save(OUT / "invoice_lowres.jpg", quality=75)

    clean.convert("RGB").save(OUT / "invoice_scanned_2p.pdf", save_all=True,
                              append_images=[Image.open(OUT / "invoice_scan.jpg")], resolution=300)

    from fpdf import FPDF  # dev dependency

    pdf = FPDF()
    pdf.add_page()
    pdf.add_font("Garuda", fname=str(font("Garuda")))
    pdf.set_font("Garuda", size=12)
    pdf.set_text_shaping(True)
    for line in INVOICE:
        pdf.cell(0, 9, line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(OUT / "invoice_digital_broken_textlayer.pdf"))

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    for line in LETTER:
        pdf.cell(0, 9, line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(OUT / "letter_en_digital.pdf"))

    render(LETTER, "Loma", 36).rotate(-0.8, expand=True, fillcolor=255).convert("RGB").save(OUT / "letter_en.jpg", quality=85)
    (OUT / "corrupt.pdf").write_bytes(b"%PDF-1.7\n1 0 obj << /Type /Catalog >>\nthis is not a real pdf\n")
    print(f"samples written to {OUT}/")


if __name__ == "__main__":
    main()
